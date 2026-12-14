"""Pure rules of the tick (T41, ``app.domain.shopping`` §6): what enters the pantry, the
units offered to change a bought quantity, how the cart shows it."""

import datetime as dt

from app.domain.shopping import (
    BULK_PURCHASE_ENABLED,
    ItemUse,
    ListItem,
    QuantityKind,
    enters_pantry,
    pack_pieces,
    purchase_units_offered,
    purchased_quantity,
)
from app.services.catalog import get_catalog

USE = ItemUse(1, dt.date(2026, 12, 16), "dinner", "Frittata", (), True)


def item(key: str, ingredient_id: str | None, uses: tuple[ItemUse, ...] = ()) -> ListItem:
    return ListItem(key, key, ingredient_id, "other", "buy", uses=uses)


def test_bulk_purchase_is_on_d1() -> None:
    assert BULK_PURCHASE_ENABLED is True


def test_catalog_products_and_unrecognized_recipe_lines_enter_the_pantry() -> None:
    assert enters_pantry(item("zucchini", "zucchini"))
    assert enters_pantry(item("erbette di campo", None, (USE,)))  # D10 needs its state
    assert not enters_pantry(item("detersivo", None))  # free text no meal uses
    assert not enters_pantry(item("water", "water"))  # NEVER_SHOPPED


def test_units_offered_follow_the_catalog() -> None:
    catalog = get_catalog()
    assert purchase_units_offered(catalog.get("zucchini"), "g") == ("g", "piece")
    assert purchase_units_offered(catalog.get("egg"), "piece") == ("piece", "pack")
    assert purchase_units_offered(catalog.get("rice"), "g") == ("g", "pack")
    assert purchase_units_offered(catalog.get("basil"), "g") == ("g",)
    assert purchase_units_offered(None, "piece") == ("piece",)


def test_pieces_in_a_pack() -> None:
    egg = get_catalog().get("egg")
    assert pack_pieces(egg, None) == 6.0
    assert pack_pieces(egg, 10) == 10
    assert pack_pieces(get_catalog().get("rice"), None) is None
    assert pack_pieces(None, None) is None


def test_the_cart_shows_the_purchase_as_proposed_when_it_is_a_whole_form() -> None:
    catalog = get_catalog()
    zucchini = purchased_quantity(catalog.get("zucchini"), 600.0, "g")
    assert zucchini is not None
    assert (zucchini.kind, zucchini.display.amount) == (QuantityKind.COUNT, 4)
    rice = purchased_quantity(catalog.get("rice"), 1000.0, "g")
    assert rice is not None and (rice.kind, rice.display.unit) == (QuantityKind.AMOUNT, "kg")
    odd = purchased_quantity(catalog.get("zucchini"), 550.0, "g")  # not 4 whole zucchine
    assert odd is not None and (odd.kind, odd.display.amount) == (QuantityKind.ABOUT, 550)
    text = purchased_quantity(None, 3.0, "piece")
    assert text is not None and text.display.amount == 3
    assert purchased_quantity(catalog.get("rice"), None, "g") is None
