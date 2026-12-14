"""Barcode of a product bought outside the list (T32, PIANO.md §4.11): pure functions.

- ``normalize_barcode``: the code read by the phone, checked (digits only, EAN/UPC/GTIN
  lengths) before anything asks Open Food Facts about it.
- ``read_off_product``: the answer of Open Food Facts (``/api/v2/product/<code>.json``)
  → name and package ("1 kg" → 1000 g), or ``None`` for a product OFF does not know.
- ``recognize``: the product on the catalog, with the ingredient parser, **only** when
  the catalog name is at the start of the product name. Product names put the product
  first ("Tonno all'olio d'oliva", "Sugo al basilico", "Succo di arancia"): the parser,
  made for recipe lines, would find the olive oil, the basil or the orange there, and a
  can of tuna added as 80 g of olive oil would make the pantry estimate **more** oil
  than there is (PIANO.md §4.8, "nel dubbio meno"). Not recognized → the product is
  added with its own name, and "Cambia" picks a catalog entry.
- ``prefill``: the package as the quantity of "Aggiungi", only if it converts to the
  unit of the recognized product (otherwise the user types it).

No I/O: the OFF client and the cache are in ``app.services.barcode``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass

from app.domain.catalog import Catalog, Ingredient, normalize
from app.domain.ingredient_parser import parse_line
from app.domain.shopping import convert

#: Lengths of the codes on food packages: EAN-8, UPC-A (12), EAN-13, GTIN-14.
BARCODE_LENGTHS: frozenset[int] = frozenset({8, 12, 13, 14})
#: Longest product name kept (same limit as the free text of "Aggiungi").
MAX_NAME_LENGTH = 80
#: Largest package taken as a quantity (100 kg / 100 l / 100000 pieces, as "Aggiungi").
MAX_PACKAGE_AMOUNT = 100_000.0

#: Units of the package text of OFF → (unit of the pantry, factor).
_PACKAGE_UNITS: Mapping[str, tuple[str, float]] = {
    "kg": ("g", 1000.0),
    "g": ("g", 1.0),
    "gr": ("g", 1.0),
    "grammi": ("g", 1.0),
    "mg": ("g", 0.001),
    "l": ("ml", 1000.0),
    "lt": ("ml", 1000.0),
    "litro": ("ml", 1000.0),
    "litri": ("ml", 1000.0),
    "dl": ("ml", 100.0),
    "cl": ("ml", 10.0),
    "ml": ("ml", 1.0),
    "pz": ("piece", 1.0),
    "pezzi": ("piece", 1.0),
    "pcs": ("piece", 1.0),
    "pieces": ("piece", 1.0),
    "uova": ("piece", 1.0),
    "eggs": ("piece", 1.0),
}
_NUMBER = r"(\d+(?:[.,]\d+)?)"
_UNIT_WORDS = "|".join(sorted(_PACKAGE_UNITS, key=len, reverse=True))
#: "6 x 125 g": an optional count, "x" (or the multiplication sign, or "*"), the size.
_PACKAGE_RE = re.compile(rf"(?:(\d+)\s*[x\u00d7*]\s*)?{_NUMBER}\s*({_UNIT_WORDS})\b", re.IGNORECASE)
#: Name fields of OFF, in order of preference (Italian first: the owner's products).
_NAME_FIELDS = (
    "product_name_it",
    "product_name",
    "generic_name_it",
    "generic_name",
    "product_name_en",
)


@dataclass(frozen=True, slots=True)
class Package:
    """The size of a package in a pantry unit: ``g``, ``ml`` or ``piece``."""

    amount: float
    unit: str


@dataclass(frozen=True, slots=True)
class OffProduct:
    """What Mestolo keeps of an Open Food Facts product."""

    name: str
    package: Package | None


def normalize_barcode(text: str) -> str | None:
    """The code without spaces, or ``None`` if it is not a food barcode (digits, 8 to 14)."""
    code = "".join(text.split())
    if not code.isascii() or not code.isdigit() or len(code) not in BARCODE_LENGTHS:
        return None
    return code


def clean_name(text: str) -> str:
    """A product name on one line, at most ``MAX_NAME_LENGTH`` characters ("" if empty)."""
    return " ".join(text.split())[:MAX_NAME_LENGTH].strip()


def _number(text: str) -> float | None:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None


def _package(amount: float, unit: str) -> Package | None:
    if not 0 < amount <= MAX_PACKAGE_AMOUNT:
        return None
    return Package(round(amount, 1), unit)


def parse_package(
    quantity: object, product_quantity: object = None, product_quantity_unit: object = None
) -> Package | None:
    """The package of an OFF product, from its fields.

    ``product_quantity`` (a number, in ``product_quantity_unit``: ``g`` or ``ml``) wins;
    otherwise the text ``quantity`` ("1 kg", "6 x 125 g", "75 cl", "6 uova"). Anything
    else (no number, unknown unit, absurd size) → ``None``: no quantity is better than
    a wrong one.
    """
    unit_text = str(product_quantity_unit or "").strip().lower()
    if product_quantity is not None and unit_text in _PACKAGE_UNITS:
        value = _number(str(product_quantity))
        if value is not None:
            unit, factor = _PACKAGE_UNITS[unit_text]
            return _package(value * factor, unit)
    if not isinstance(quantity, str):
        return None
    match = _PACKAGE_RE.search(quantity)
    if match is None:
        return None
    count = int(match.group(1)) if match.group(1) else 1
    value = _number(match.group(2))
    if value is None or count < 1:
        return None
    unit, factor = _PACKAGE_UNITS[match.group(3).lower()]
    return _package(count * value * factor, unit)


def read_off_product(data: Mapping[str, object]) -> OffProduct | None:
    """The product of an OFF answer, or ``None`` if OFF does not know it (or has no name)."""
    product = data.get("product")
    if not isinstance(product, Mapping):
        return None
    if data.get("status") not in (1, "1", "success", "success_with_warnings", None):
        return None
    name = ""
    for field in _NAME_FIELDS:
        value = product.get(field)
        if isinstance(value, str) and clean_name(value):
            name = clean_name(value)
            break
    if not name:
        return None
    package = parse_package(
        product.get("quantity"),
        product.get("product_quantity"),
        product.get("product_quantity_unit"),
    )
    return OffProduct(name=name, package=package)


def _words(text: str) -> list[str]:
    return normalize(text).split()


def _starts_with_term(name_words: list[str], ingredient: Ingredient) -> bool:
    for term in ingredient.terms():
        term_words = _words(term)
        if term_words and name_words[: len(term_words)] == term_words:
            return True
    return False


def recognize(name: str, catalog: Catalog) -> Ingredient | None:
    """The catalog entry of a product name, or ``None`` (see the module docstring).

    1. The parser (as for a recipe line); its answer counts only if one of the names of
       the entry is at the start of the product name.
    2. Otherwise the longest name of the catalog at the start of the product name
       ("Tonno all'olio d'oliva" → tonno).
    """
    name_words = _words(name)
    if not name_words:
        return None
    parsed = parse_line(name, catalog).line.ingredient_id
    if parsed is not None:
        ingredient = catalog.get(parsed)
        if ingredient is not None and _starts_with_term(name_words, ingredient):
            return ingredient
    for size in range(len(name_words), 0, -1):
        found = catalog.terms.get(" ".join(name_words[:size]))
        if found is not None:
            return catalog.get(found)
    return None


def prefill(package: Package | None, ingredient: Ingredient | None) -> Package | None:
    """The quantity proposed by "Aggiungi": the package, if the product can take it.

    A product of the catalog takes it only if it converts to its unit (``g`` → pieces
    with the weight of a piece, ``ml`` → ``g`` with the density…): the pantry converts
    it when it is saved. A product known by its text takes any unit (it becomes its own).
    """
    if package is None:
        return None
    if ingredient is None:
        return package
    if convert(ingredient, package.amount, package.unit, ingredient.default_unit) is None:
        return None
    return package
