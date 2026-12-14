"""Barcode on the database and on Open Food Facts (T32, PIANO.md §4.11).

- ``OffClient``: how the server asks OFF about a code. The application uses
  ``HttpOffClient`` (standard library, ``User-Agent: Mestolo/<version>`` without personal
  data, short timeout, answer size limit); the tests inject a fake one (API) or point
  it at a local server (this module). Never the real OFF in the tests.
- ``lookup``: the local cache ``product`` first (a code seen once is never asked again),
  then OFF. A product OFF knows is cached; an unknown one is not (the user names it,
  then ``add_to_pantry`` caches it). A network problem raises ``OffUnavailable``: the
  page says so and offers the manual add, nothing else changes.
- ``add_to_pantry``: "Aggiungi" of the pantry (``services.pantry.add_product`` with
  ``source="barcode"``) and the code kept with the product chosen by the user: the next
  scan proposes the same product ("il codice resta associato").

The rules (valid codes, OFF answer, recognition on the catalog, prefilled quantity) are
pure functions in ``app.domain.barcode``.
"""

from __future__ import annotations

import datetime as dt
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol

from sqlmodel import Session

from app.config import get_settings
from app.domain import barcode as domain
from app.domain.barcode import Package
from app.domain.catalog import Catalog, Ingredient
from app.models.pantry import PantryProduct, Product
from app.services import pantry
from app.services.catalog import get_catalog
from app.services.pantry import Quantity

#: Version in the User-Agent (PIANO.md §4.11: ``Mestolo/<versione>``, no personal data).
APP_VERSION = "0.1.0"
USER_AGENT = f"Mestolo/{APP_VERSION}"
#: Largest OFF answer read (a product with the few fields asked is ~1 KB).
MAX_ANSWER_BYTES = 512 * 1024
#: Fields asked to OFF: only what Mestolo keeps.
OFF_FIELDS = (
    "product_name_it,product_name,generic_name_it,generic_name,product_name_en,"
    "quantity,product_quantity,product_quantity_unit"
)


class OffUnavailable(Exception):
    """Open Food Facts could not be asked (network, timeout, error, unreadable answer)."""


class OffClient(Protocol):
    def fetch(self, barcode: str) -> Mapping[str, object] | None:
        """The OFF answer for ``barcode``; ``None`` if OFF does not know it.

        Raises ``OffUnavailable`` when OFF cannot be asked.
        """
        ...


class HttpOffClient:
    """The real client: ``GET <base>/api/v2/product/<code>.json?fields=…``."""

    def __init__(self, base_url: str, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def url(self, barcode: str) -> str:
        query = urllib.parse.urlencode({"fields": OFF_FIELDS})
        return f"{self.base_url}/api/v2/product/{urllib.parse.quote(barcode)}.json?{query}"

    def fetch(self, barcode: str) -> Mapping[str, object] | None:
        request = urllib.request.Request(
            self.url(barcode), headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read(MAX_ANSWER_BYTES + 1)
        except urllib.error.HTTPError as error:
            if error.code == 404:  # OFF v2: unknown product
                return None
            raise OffUnavailable(f"HTTP {error.code}") from None
        except (OSError, ValueError) as error:  # URLError, timeout, connection reset
            raise OffUnavailable(type(error).__name__) from None
        if len(body) > MAX_ANSWER_BYTES:
            raise OffUnavailable("answer too large")
        try:
            data = json.loads(body)
        except ValueError:
            raise OffUnavailable("not JSON") from None
        if not isinstance(data, dict):
            raise OffUnavailable("not an object")
        return data


def real_off_client() -> OffClient:
    settings = get_settings()
    return HttpOffClient(settings.off_base_url, settings.off_timeout_seconds)


class BarcodeError(Exception):
    """An error for the API: HTTP status, code and params."""

    def __init__(self, code: str, params: Mapping[str, object], *, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.params = dict(params)
        self.status = status


@dataclass(frozen=True, slots=True)
class Lookup:
    barcode: str
    status: Literal["found", "unknown"]
    name: str | None
    ingredient: Ingredient | None
    quantity: Package | None


def valid_barcode(text: str) -> str:
    code = domain.normalize_barcode(text)
    if code is None:
        raise BarcodeError("invalid_barcode", {"barcode": text[:40]})
    return code


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _package(row: Product) -> Package | None:
    if row.package_amount is None or row.package_unit not in ("g", "ml", "piece"):
        return None
    return Package(row.package_amount, row.package_unit)


def _from_cache(row: Product, catalog: Catalog) -> Lookup:
    ingredient = None if row.ingredient_id is None else catalog.get(row.ingredient_id)
    if row.ingredient_id is not None and ingredient is None:
        # The entry left the catalog: recognize the name again.
        ingredient = domain.recognize(row.name, catalog)
    return Lookup(
        barcode=row.barcode,
        status="found",
        name=row.name,
        ingredient=ingredient,
        quantity=domain.prefill(_package(row), ingredient),
    )


def lookup(session: Session, catalog: Catalog, client: OffClient, text: str) -> Lookup:
    """What the code is: from the cache, else from OFF (cached when found)."""
    code = valid_barcode(text)
    cached = session.get(Product, code)
    if cached is not None:
        return _from_cache(cached, catalog)
    data = client.fetch(code)
    product = None if data is None else domain.read_off_product(data)
    if product is None:
        return Lookup(code, "unknown", None, None, None)
    ingredient = domain.recognize(product.name, catalog)
    row = Product(
        barcode=code,
        name=product.name,
        package_amount=None if product.package is None else product.package.amount,
        package_unit=None if product.package is None else product.package.unit,
        ingredient_id=None if ingredient is None else ingredient.id,
        fetched_at=_now(),
    )
    session.add(row)
    session.commit()
    return Lookup(
        code, "found", product.name, ingredient, domain.prefill(product.package, ingredient)
    )


def add_to_pantry(
    session: Session,
    today: dt.date,
    text: str,
    *,
    ingredient_id: str | None,
    label: str | None,
    quantity: Quantity | None,
    expires_on: dt.date | None,
) -> PantryProduct:
    """ "Aggiungi" with the code: purchase event, then the code kept with the product.

    The cache keeps the product the user chose: a catalog entry (the OFF name, if OFF
    gave one, stays) or the typed name (an unknown code gets its name). A quantity in
    ``g``/``ml``/``piece`` typed for an unknown code becomes its package.
    """
    code = valid_barcode(text)
    row = pantry.add_product(
        session,
        today,
        ingredient_id=ingredient_id,
        label=label,
        quantity=quantity,
        expires_on=expires_on,
        source="barcode",
    )
    catalog_entry = pantry.resolve_new_product(get_catalog(), ingredient_id, label)[1]
    cached = session.get(Product, code)
    if cached is None:
        name = domain.clean_name(label or "") or (
            catalog_entry.name_it if catalog_entry is not None else row.item_key
        )
        cached = Product(barcode=code, name=name, fetched_at=_now())
        if quantity is not None and quantity.unit != "pack":
            cached.package_amount, cached.package_unit = quantity.amount, quantity.unit
    elif catalog_entry is None and label is not None:
        cached.name = domain.clean_name(label) or cached.name
    cached.ingredient_id = None if catalog_entry is None else catalog_entry.id
    session.add(cached)
    session.commit()
    session.refresh(row)
    return row
