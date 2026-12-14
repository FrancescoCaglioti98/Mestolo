"""Barcode API (T32, ``docs/API.md`` "Codice a barre") with a fake Open Food Facts.

The fake client answers from the hand-written OFF fixtures (``tests/fixtures/pages/
off/``): a known product, an unknown one, a network error. Never the network.
"""

import datetime as dt
import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.api.barcode import off_client_dependency
from app.db import get_engine
from app.main import create_app
from app.models.pantry import PantryEvent, Product
from app.services.barcode import OffUnavailable

OFF = Path(__file__).parent / "fixtures" / "pages" / "off" / "api" / "v2" / "product"
TODAY = dt.date(2028, 2, 7)
PENNE = "2000320000016"  # OFF knows it: "Penne rigate", 500 g → catalog "penne"
UNKNOWN = "2000320000023"  # no fixture: OFF answers 404
BROKEN = "2000320000030"  # OFF answers an HTML error page
CRACKERS = "2000320000047"  # OFF knows it, the catalog does not: "Crackers salati"
NOT_FOUND = "2000320000054"  # OFF answers 200 with status 0


class FakeOff:
    """OFF from the fixture files; ``down`` = no network. Records the codes asked."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.down = False

    def fetch(self, barcode: str) -> Mapping[str, object] | None:
        self.asked.append(barcode)
        if self.down:
            raise OffUnavailable("URLError")
        path = OFF / f"{barcode}.json"
        if not path.is_file():
            return None
        try:
            data: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            raise OffUnavailable("not JSON") from None
        return data


@pytest.fixture
def off() -> FakeOff:
    return FakeOff()


@pytest.fixture
def api(off: FakeOff) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[off_client_dependency] = lambda: off
    with TestClient(app) as client:
        yield client


def lookup(api: TestClient, code: str, status: int = 200) -> Any:
    response = api.get(f"/api/barcodes/{code}")
    assert response.status_code == status, response.text
    return response.json()


def add(api: TestClient, code: str, body: dict[str, Any], status: int = 201) -> Any:
    response = api.post(f"/api/barcodes/{code}/pantry?today={TODAY}", json=body)
    assert response.status_code == status, response.text
    return response.json()


def cached(code: str) -> Product | None:
    with Session(get_engine()) as session:
        return session.get(Product, code)


def events(key: str) -> list[PantryEvent]:
    with Session(get_engine()) as session:
        return list(session.exec(select(PantryEvent).where(PantryEvent.item_key == key)))


def test_known_product_is_recognized_with_its_package_and_cached(
    api: TestClient, off: FakeOff
) -> None:
    data = lookup(api, PENNE)
    assert data["status"] == "found"
    assert data["name"] == "Penne rigate"
    assert data["ingredient"]["id"] == "penne"
    assert data["quantity"] == {"amount": 500.0, "unit": "g"}
    row = cached(PENNE)
    assert row is not None and row.ingredient_id == "penne" and row.package_amount == 500.0
    assert lookup(api, PENNE) == data
    assert off.asked == [PENNE]  # the second lookup reads the cache


def test_known_product_outside_the_catalog_keeps_its_name(api: TestClient) -> None:
    data = lookup(api, CRACKERS)
    assert data["status"] == "found"
    assert (data["name"], data["ingredient"]) == ("Crackers salati", None)
    assert data["quantity"] == {"amount": 150.0, "unit": "g"}


@pytest.mark.parametrize("code", [UNKNOWN, NOT_FOUND])
def test_unknown_product_is_not_cached(api: TestClient, off: FakeOff, code: str) -> None:
    data = lookup(api, code)
    assert data == {
        "barcode": code,
        "status": "unknown",
        "name": None,
        "ingredient": None,
        "quantity": None,
    }
    assert cached(code) is None
    lookup(api, code)
    assert off.asked == [code, code]  # OFF may learn it later


@pytest.mark.parametrize("down", [True, False], ids=["no-network", "broken-answer"])
def test_network_error_is_a_code_and_changes_nothing(
    api: TestClient, off: FakeOff, down: bool
) -> None:
    off.down = down
    data = lookup(api, BROKEN, status=502)
    assert data == {"detail": {"code": "off_unavailable", "params": {}}}
    assert cached(BROKEN) is None
    # The manual add still works, with the code kept.
    item = add(api, BROKEN, {"label": "Grissini torinesi"})
    assert item["name_it"] == "grissini torinesi"
    off.down = False
    assert lookup(api, BROKEN)["name"] == "Grissini torinesi"


@pytest.mark.parametrize("code", ["123", "abcdefghijklm", "2000320000016x"])
def test_invalid_code(api: TestClient, off: FakeOff, code: str) -> None:
    data = lookup(api, code, status=400)
    assert data["detail"]["code"] == "invalid_barcode"
    add(api, code, {"ingredient_id": "penne"}, status=400)
    assert off.asked == []
    assert events("penne") == []


def test_add_a_recognized_product_is_a_purchase_with_the_package(api: TestClient) -> None:
    found = lookup(api, PENNE)
    item = add(
        api,
        PENNE,
        {"ingredient_id": found["ingredient"]["id"], "quantity": found["quantity"]},
    )
    assert (item["item_key"], item["amount"], item["status"]) == ("penne", 500.0, "ok")
    [event] = events("penne")
    assert (event.type, event.amount, event.source) == ("purchase", 500.0, "barcode")


def test_add_converts_the_package_to_the_product_unit(api: TestClient) -> None:
    body = {"ingredient_id": "burger_buns", "quantity": {"amount": 240, "unit": "g"}}
    item = add(api, CRACKERS, body)
    assert (item["unit"], item["amount"]) == ("piece", 4.0)  # 60 g a bun
    # The user's choice is remembered for the code (the OFF name stays).
    row = cached(CRACKERS)
    assert row is not None and row.ingredient_id == "burger_buns"


def test_unknown_product_named_by_hand_keeps_the_code(api: TestClient, off: FakeOff) -> None:
    assert lookup(api, UNKNOWN)["status"] == "unknown"
    item = add(
        api,
        UNKNOWN,
        {"label": "Biscotti della nonna", "quantity": {"amount": 400, "unit": "g"}},
    )
    assert (item["item_key"], item["amount"]) == ("biscotti della nonna", 400.0)
    data = lookup(api, UNKNOWN)
    assert data["status"] == "found"
    assert data["name"] == "Biscotti della nonna"
    assert data["quantity"] == {"amount": 400.0, "unit": "g"}
    assert off.asked == [UNKNOWN]  # the second scan does not ask OFF again


def test_a_failed_add_keeps_nothing(api: TestClient) -> None:
    body = {"ingredient_id": "penne", "quantity": {"amount": 2, "unit": "ml"}}
    data = add(api, UNKNOWN, body, status=400)
    assert data["detail"]["code"] == "quantity_not_convertible"
    assert cached(UNKNOWN) is None
    assert events("penne") == []
    add(api, UNKNOWN, {"ingredient_id": "nope"}, status=404)
    assert cached(UNKNOWN) is None
