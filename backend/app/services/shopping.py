"""Shopping list on the database (T41, PIANO.md §4.6, §4.7, D1).

Thin layer: it reads the plan, the pantry states, the manual items, the cart of the day
and the aisles, calls the pure ``app.domain.shopping.build_list`` (T40) and writes what
the user does. **No rule of the list lives here**: what enters the list, in which
section and with which quantity is the domain's. The API is ``app.api.shopping``; the
contract is in ``docs/API.md`` ("Lista della spesa (T41)").

- The list is never stored: every read builds it again, so it follows the plan, the
  recipes and the pantry by itself (no "genera/rigenera").
- A tick is a pantry ``purchase`` event (``services.pantry.record_event``) plus a row of
  ``shopping_cart`` for the day; "annulla" removes both. An answer of "Controlla prima di
  uscire" is a pantry ``have``/``to_buy`` event. Nothing here ever writes "finished".
- "Today" is always the client's day.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from sqlmodel import Session, col, select

from app.domain import shopping as domain
from app.domain.catalog import Catalog, Ingredient
from app.domain.ingredient_parser import parse_line
from app.domain.shopping import ListItem, ManualItem, PurchaseUnit, ShoppingList
from app.models.pantry import PantryEvent, PantryProduct
from app.models.shopping import Aisle, AisleOverride, ShoppingCart, ShoppingManualItem
from app.services import pantry as pantry_service
from app.services.catalog import get_catalog
from app.services.pantry import PantryError, local_day
from app.services.recipe_lines import load_aliases

#: Answers of "Controlla prima di uscire" (PIANO.md §4.7): pantry events with ``check``.
CheckAnswer = Literal["have", "to_buy"]
#: Where a purchase comes from: a tick of the list or "Ho fatto la spesa" (D1).
PurchaseSource = Literal["list", "bulk"]


class ShoppingError(Exception):
    """An error of the list for the API: HTTP status, code and params."""

    def __init__(self, code: str, params: Mapping[str, object], *, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.params = dict(params)
        self.status = status


@dataclass(frozen=True, slots=True)
class TypedQuantity:
    """A bought quantity typed by the user: pieces, weight or packs (``pack_size`` =
    pieces in one pack, optional)."""

    amount: float
    unit: PurchaseUnit
    pack_size: float | None = None


@dataclass(frozen=True, slots=True)
class Purchase:
    """One item of "Ho fatto la spesa": its key and, optionally, the quantity bought."""

    key: str
    quantity: TypedQuantity | None = None


@dataclass(frozen=True, slots=True)
class ListReading:
    """The list of ``today`` and what the page needs to show the cart."""

    shopping: ShoppingList
    cart_rows: dict[str, ShoppingCart] = field(default_factory=dict)
    events: dict[int, PantryEvent] = field(default_factory=dict)
    products: dict[str, PantryProduct] = field(default_factory=dict)

    def item(self, key: str) -> ListItem | None:
        """The item ``key`` in any section, or ``None``."""
        for item in (*self.shopping.check, *self.shopping.to_buy, *self.shopping.cart):
            if item.key == key:
                return item
        return None

    def to_buy(self, key: str) -> ListItem | None:
        """The item ``key`` if it can be bought now: to buy, or in "Controlla"."""
        for item in self.shopping.items_to_buy:
            if item.key == key:
                return item
        return None


# --- reading ---------------------------------------------------------------------------


def _manual_rows(session: Session, today: dt.date) -> list[ShoppingManualItem]:
    """Open manual items, and those closed on ``today`` (they are in the cart)."""
    rows = session.exec(select(ShoppingManualItem).order_by(col(ShoppingManualItem.id)))
    return [row for row in rows if row.done_at is None or local_day(row.done_at) == today]


def _manual_item(row: ShoppingManualItem) -> ManualItem:
    assert row.id is not None
    return ManualItem(id=row.id, label=row.label, ingredient_id=row.ingredient_id, aisle=row.aisle)


def aisle_order(session: Session) -> list[str]:
    """The aisles in the user's order."""
    rows = session.exec(select(Aisle).order_by(col(Aisle.position), col(Aisle.key)))
    return [row.key for row in rows]


def _cart_rows(session: Session, today: dt.date) -> dict[str, ShoppingCart]:
    rows = session.exec(
        select(ShoppingCart).where(ShoppingCart.date == today).order_by(col(ShoppingCart.id))
    )
    return {row.item_key: row for row in rows}


def read_list(session: Session, today: dt.date) -> ListReading:
    """Build the list of ``today`` from the database (``build_list`` of T40)."""
    catalog = get_catalog()
    start, end = domain.plan_window(today)
    manual_rows = _manual_rows(session, today)
    reopened = {_manual_item(row).key for row in manual_rows if row.done_at is None}
    # An item ticked today and then added again by hand is to buy again, not in the cart.
    cart_rows = {key: row for key, row in _cart_rows(session, today).items() if key not in reopened}
    overrides = {row.item_key: row.aisle for row in session.exec(select(AisleOverride))}
    shopping = domain.build_list(
        pantry_service.planned_meals(session, start, end),
        pantry_service.pantry_states(session, today),
        [_manual_item(row) for row in manual_rows],
        today,
        catalog=catalog,
        aisle_order=aisle_order(session),
        aisle_overrides=overrides,
        cart=frozenset(cart_rows),
    )
    event_ids = [row.pantry_event_id for row in cart_rows.values() if row.pantry_event_id]
    events = {
        event.id: event
        for event in session.exec(select(PantryEvent).where(col(PantryEvent.id).in_(event_ids)))
        if event.id is not None
    }
    keys = [item.key for item in shopping.cart]
    products = {
        row.item_key: row
        for row in session.exec(select(PantryProduct).where(col(PantryProduct.item_key).in_(keys)))
    }
    return ListReading(shopping, cart_rows, events, products)


def offered_units(catalog: Catalog, item: ListItem, product: PantryProduct | None) -> list[str]:
    """The units offered to change the bought quantity of ``item``."""
    ingredient = catalog.get(item.ingredient_id) if item.ingredient_id else None
    if product is not None:
        unit = product.unit
    elif ingredient is not None:
        unit = ingredient.default_unit
    else:
        unit = "piece"
    return list(domain.purchase_units_offered(ingredient, unit))


# --- quantities ------------------------------------------------------------------------


def _not_convertible(unit: str, product_unit: str) -> ShoppingError:
    return ShoppingError("quantity_not_convertible", {"unit": unit, "product_unit": product_unit})


def product_amount(
    row: PantryProduct, ingredient: Ingredient | None, quantity: TypedQuantity
) -> float:
    """A typed quantity in the unit of the product (packs of N pieces included)."""
    catalog = get_catalog()
    amount, unit = quantity.amount, quantity.unit
    if unit == "pack":
        pieces = domain.pack_pieces(ingredient, quantity.pack_size)
        if pieces is not None:
            amount, unit = amount * pieces, "piece"
    try:
        return pantry_service.product_amount(row, catalog, amount, unit)
    except PantryError:
        raise _not_convertible(quantity.unit, row.unit) from None


def _check_amount(
    session: Session, catalog: Catalog, item: ListItem, quantity: TypedQuantity
) -> None:
    """Reject a typed quantity that cannot be converted, before anything is written."""
    ingredient = catalog.get(item.ingredient_id) if item.ingredient_id else None
    row = pantry_service.get_product(session, item.key)
    if row is None:
        unit = ingredient.default_unit if ingredient is not None else "piece"
        row = PantryProduct(item_key=item.key, kind="fresh", unit=unit, margin=1.0)
    product_amount(row, ingredient, quantity)


# --- writing ---------------------------------------------------------------------------


def _event_id(session: Session, key: str) -> int | None:
    """The id of the newest event of ``key`` (the purchase just written)."""
    statement = (
        select(PantryEvent.id)
        .where(PantryEvent.item_key == key)
        .order_by(col(PantryEvent.id).desc())
        .limit(1)
    )
    return session.exec(statement).first()


def _close_manual_items(session: Session, today: dt.date, item: ListItem) -> None:
    for manual_id in item.manual_ids:
        row = session.get(ShoppingManualItem, manual_id)
        if row is not None and row.done_at is None:
            row.done_at = pantry_service.event_time(today)
            session.add(row)


def _buy(
    session: Session,
    today: dt.date,
    item: ListItem,
    quantity: TypedQuantity | None,
    source: PurchaseSource,
) -> None:
    """One item bought: purchase in the pantry, manual items closed, row of the cart."""
    catalog = get_catalog()
    event_id: int | None = None
    if domain.enters_pantry(item):
        ingredient = catalog.get(item.ingredient_id) if item.ingredient_id else None
        row = pantry_service.ensure_product(session, catalog, item.key)
        amount: float | None = None
        if quantity is not None:
            amount = product_amount(row, ingredient, quantity)
        elif item.prefill is not None:
            amount = item.prefill.amount
        pantry_service.record_event(
            session, today, item.key, "purchase", amount=amount, source=source
        )
        event_id = _event_id(session, item.key)
    _close_manual_items(session, today, item)
    session.add(ShoppingCart(item_key=item.key, date=today, pantry_event_id=event_id))
    session.commit()


def _buyable(reading: ListReading, key: str) -> ListItem:
    item = reading.to_buy(key)
    if item is not None:
        return item
    if key in reading.cart_rows:
        raise ShoppingError("item_already_in_cart", {"key": key}, status=409)
    raise ShoppingError("item_not_in_list", {"key": key}, status=409)


def tick(
    session: Session,
    today: dt.date,
    key: str,
    quantity: TypedQuantity | None = None,
    *,
    source: PurchaseSource = "list",
) -> None:
    """Tick an item off: it was bought (PIANO.md §4.6, "Spunta")."""
    item = _buyable(read_list(session, today), key)
    if quantity is not None:
        _check_amount(session, get_catalog(), item, quantity)
    _buy(session, today, item, quantity, source)


def bulk_purchase(session: Session, today: dt.date, purchases: Sequence[Purchase]) -> None:
    """ "Ho fatto la spesa" (D1): every selected item bought, with the rules of the tick.

    Everything is checked before anything is written; the items left out of the sheet do
    not change (none becomes "finished").
    """
    if not domain.BULK_PURCHASE_ENABLED:
        raise ShoppingError("bulk_purchase_disabled", {}, status=404)
    reading = read_list(session, today)
    catalog = get_catalog()
    items = [(_buyable(reading, p.key), p.quantity) for p in purchases]
    for item, quantity in items:
        if quantity is not None:
            _check_amount(session, catalog, item, quantity)
    for item, quantity in items:
        _buy(session, today, item, quantity, "bulk")


def _cart_row(session: Session, today: dt.date, cart_id: int) -> ShoppingCart:
    row = session.get(ShoppingCart, cart_id)
    if row is None or row.date != today:
        raise ShoppingError("cart_item_not_found", {"id": cart_id}, status=404)
    return row


def update_purchase(
    session: Session, today: dt.date, cart_id: int, quantity: TypedQuantity | None
) -> None:
    """Change the quantity of a purchase of today (``None``: without a quantity)."""
    row = _cart_row(session, today, cart_id)
    event = session.get(PantryEvent, row.pantry_event_id) if row.pantry_event_id else None
    if event is None:
        raise ShoppingError("purchase_not_tracked", {"id": cart_id}, status=409)
    amount = None
    if quantity is not None:
        product = pantry_service.get_product(session, row.item_key)
        if product is None:
            raise ShoppingError("purchase_not_tracked", {"id": cart_id}, status=409)
        amount = product_amount(product, get_catalog().get(row.item_key), quantity)
    event.amount = amount
    session.add(event)
    session.commit()


def undo_tick(session: Session, today: dt.date, cart_id: int) -> None:
    """ "Annulla": the purchase of the tick is removed, the manual items reopen."""
    row = _cart_row(session, today, cart_id)
    if row.pantry_event_id is not None:
        event = session.get(PantryEvent, row.pantry_event_id)
        if event is not None:
            pantry_service.undo_event(session, event)
    for manual in session.exec(
        select(ShoppingManualItem).where(col(ShoppingManualItem.done_at).is_not(None))
    ):
        assert manual.done_at is not None
        if local_day(manual.done_at) == today and _manual_item(manual).key == row.item_key:
            manual.done_at = None
            session.add(manual)
    session.delete(row)
    session.commit()


def answer_check(session: Session, today: dt.date, key: str, answer: CheckAnswer) -> None:
    """ "Ce l'ho" / "Da comprare" in "Controlla prima di uscire" (PIANO.md §4.7)."""
    reading = read_list(session, today)
    if all(item.key != key for item in reading.shopping.check):
        raise ShoppingError("item_not_in_check", {"key": key}, status=409)
    pantry_service.record_event(session, today, key, answer, source="check")


def add_manual(session: Session, label: str) -> ShoppingManualItem:
    """A manual item: the parser recognizes the ingredient (and its aisle) when it can."""
    catalog = get_catalog()
    parsed = parse_line(label, catalog, aliases=load_aliases(session)).line
    ingredient = catalog.get(parsed.ingredient_id) if parsed.ingredient_id else None
    aisle = ingredient.aisle if ingredient is not None else domain.FALLBACK_AISLE
    if session.get(Aisle, aisle) is None:
        aisle = domain.FALLBACK_AISLE
    row = ShoppingManualItem(
        label=label, ingredient_id=None if ingredient is None else ingredient.id, aisle=aisle
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def remove_manual(session: Session, manual_id: int) -> None:
    row = session.get(ShoppingManualItem, manual_id)
    if row is None or row.done_at is not None:
        raise ShoppingError("manual_item_not_found", {"id": manual_id}, status=404)
    session.delete(row)
    session.commit()


def _require_aisle(session: Session, aisle: str) -> None:
    if session.get(Aisle, aisle) is None:
        raise ShoppingError("aisle_not_found", {"aisle": aisle}, status=404)


def move_item(session: Session, key: str, aisle: str) -> None:
    """ "Sposta in un altro reparto": remembered for the key (PIANO.md §4.6)."""
    _require_aisle(session, aisle)
    row = session.get(AisleOverride, key)
    if row is None:
        row = AisleOverride(item_key=key, aisle=aisle)
    else:
        row.aisle = aisle
    session.add(row)
    session.commit()


def set_aisle_order(session: Session, order: Iterable[str]) -> list[str]:
    """The aisles in a new order: every existing aisle exactly once."""
    wanted = list(order)
    rows = {row.key: row for row in session.exec(select(Aisle))}
    if len(wanted) != len(rows) or set(wanted) != set(rows):
        raise ShoppingError("aisle_order_invalid", {})
    for position, key in enumerate(wanted):
        rows[key].position = position
        session.add(rows[key])
    session.commit()
    return wanted
