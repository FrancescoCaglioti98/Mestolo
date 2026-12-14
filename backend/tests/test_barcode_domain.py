"""Barcode, pure part (T32, ``app.domain.barcode``): codes, OFF answers, recognition.

The OFF answers are the hand-written fixtures of ``tests/fixtures/pages/off/`` (the
same files the E2E fixture server serves), never downloaded.
"""

import json
from pathlib import Path

import pytest

from app.domain.barcode import (
    OffProduct,
    Package,
    normalize_barcode,
    parse_package,
    prefill,
    read_off_product,
    recognize,
)
from app.services.catalog import get_catalog

OFF = Path(__file__).parent / "fixtures" / "pages" / "off" / "api" / "v2" / "product"


def off_answer(code: str) -> dict[str, object]:
    data: dict[str, object] = json.loads((OFF / f"{code}.json").read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2000320000016", "2000320000016"),
        (" 8001 2345 ", "80012345"),
        ("012345678905", "012345678905"),
        ("12345678901234", "12345678901234"),
        ("1234567", None),  # too short
        ("123456789", None),  # not an EAN/UPC length
        ("https://example.com", None),  # a QR code, not a product
        ("20003200000\uff116", None),  # full-width digit
        ("", None),
    ],
)
def test_normalize_barcode(text: str, expected: str | None) -> None:
    assert normalize_barcode(text) == expected


@pytest.mark.parametrize(
    ("quantity", "expected"),
    [
        ("1 kg", Package(1000.0, "g")),
        ("500g", Package(500.0, "g")),
        ("6 x 125 g", Package(750.0, "g")),
        ("4 \u00d7 100 g", Package(400.0, "g")),
        ("75 cl", Package(750.0, "ml")),
        ("1,5 l", Package(1500.0, "ml")),
        ("6 uova", Package(6.0, "piece")),
        ("circa una confezione", None),
        ("1000 kg", None),  # absurd: no quantity rather than a wrong one
        (None, None),
    ],
)
def test_parse_package_from_text(quantity: str | None, expected: Package | None) -> None:
    assert parse_package(quantity) == expected


def test_parse_package_prefers_the_numeric_fields() -> None:
    assert parse_package("1 confezione", "400", "g") == Package(400.0, "g")
    assert parse_package("1 l", "x", "ml") == Package(1000.0, "ml")  # bad number → text


def test_read_off_product_known() -> None:
    assert read_off_product(off_answer("2000320000016")) == OffProduct(
        "Penne rigate", Package(500.0, "g")
    )
    assert read_off_product(off_answer("2000320000047")) == OffProduct(
        "Crackers salati", Package(150.0, "g")
    )


def test_read_off_product_unknown_or_without_name() -> None:
    assert read_off_product(off_answer("2000320000054")) is None  # status 0
    assert read_off_product({"status": 1, "product": {"product_name": "  "}}) is None
    assert read_off_product({"status": 1, "product": "nope"}) is None


def test_read_off_product_prefers_the_italian_name_and_cuts_long_ones() -> None:
    data = {"status": 1, "product": {"product_name": "Penne", "product_name_it": "x " * 60}}
    product = read_off_product(data)
    assert product is not None
    assert product.name == ("x " * 40).strip()
    assert product.package is None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Penne rigate", "penne"),
        ("Spaghetti n.5", "spaghetti"),
        ("Latte UHT parzialmente scremato", "milk"),
        ("Latte di mandorla", "almond_milk"),
        ("Mozzarella di bufala campana DOP", "buffalo_mozzarella"),
        ("Tonno all'olio d'oliva", "canned_tuna"),
    ],
)
def test_recognize_the_product_named_first(name: str, expected: str) -> None:
    found = recognize(name, get_catalog())
    assert found is not None
    assert found.id == expected


@pytest.mark.parametrize(
    "name",
    ["Sugo al basilico", "Patatine al rosmarino", "Succo di arancia", "Crackers salati", ""],
)
def test_an_ingredient_named_later_is_not_the_product(name: str) -> None:
    """The parser finds basil in "Sugo al basilico": as basil it would raise its estimate."""
    assert recognize(name, get_catalog()) is None


def test_prefill_only_in_a_unit_the_product_converts() -> None:
    catalog = get_catalog()
    penne, buns = catalog.get("penne"), catalog.get("burger_buns")
    assert penne is not None and buns is not None
    assert prefill(Package(500.0, "g"), penne) == Package(500.0, "g")
    # Grams → pieces with the weight of a piece: the pantry converts when it saves.
    assert prefill(Package(240.0, "g"), buns) == Package(240.0, "g")
    assert prefill(Package(6.0, "piece"), penne) is None  # 6 pieces of pasta: unknown
    assert prefill(Package(6.0, "piece"), None) == Package(6.0, "piece")  # text product
    assert prefill(None, penne) is None
