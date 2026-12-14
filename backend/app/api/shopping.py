"""Shopping list API (T41, PIANO.md §4.6, §4.7, D1): ``/api/shopping``.

Thin router over ``app.services.shopping`` (the list itself is
``app.domain.shopping.build_list``, T40). Every route that depends on the day needs the
client's ``?today=YYYY-MM-DD``; every mutation answers with the updated list. Contract
in ``docs/API.md`` ("Lista della spesa (T41)").
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.recipes import Today
from app.db import SessionDep
from app.domain import shopping as domain
from app.domain.scaling import DisplayQuantity
from app.domain.shopping import IndicativeQuantity, ItemUse, ListItem, Prefill
from app.services import shopping as service
from app.services.catalog import get_catalog
from app.services.shopping import ListReading, ShoppingError, TypedQuantity

router = APIRouter(tags=["shopping"])

#: Longest manual item (same limit as a product typed in the pantry).
MAX_LABEL_LENGTH = 80
#: Largest typed quantity (100 kg, 100 l or 100000 pieces): a typo, not a purchase.
MAX_AMOUNT = 100_000
#: Most items "Ho fatto la spesa" accepts at once (a list is never this long).
MAX_BULK_ITEMS = 500

ItemKey = Annotated[str, Field(min_length=1, max_length=200)]


# --- schemas ---------------------------------------------------------------------------


class DisplayOut(BaseModel):
    amount: float
    unit: str
    whole: int
    fraction: str | None
    exact: float | None

    @classmethod
    def of(cls, display: DisplayQuantity) -> DisplayOut:
        return cls(
            amount=display.amount,
            unit=display.unit,
            whole=display.whole,
            fraction=display.fraction,
            exact=display.exact,
        )


class IndicativeOut(BaseModel):
    kind: str
    display: DisplayOut
    package_size: float | None

    @classmethod
    def of(cls, quantity: IndicativeQuantity) -> IndicativeOut:
        return cls(
            kind=str(quantity.kind),
            display=DisplayOut.of(quantity.display),
            package_size=quantity.package_size,
        )


class PrefillOut(BaseModel):
    shown: IndicativeOut
    amount: float | None
    unit: str

    @classmethod
    def of(cls, prefill: Prefill) -> PrefillOut:
        return cls(shown=IndicativeOut.of(prefill.shown), amount=prefill.amount, unit=prefill.unit)


class UseOut(BaseModel):
    slot_id: int
    date: dt.date
    meal: str
    recipe_title: str
    amounts: list[DisplayOut]
    to_taste: bool

    @classmethod
    def of(cls, use: ItemUse) -> UseOut:
        return cls(
            slot_id=use.slot_id,
            date=use.on,
            meal=use.meal,
            recipe_title=use.recipe_title,
            amounts=[DisplayOut.of(a) for a in use.amounts],
            to_taste=use.to_taste,
        )


class PurchaseOut(BaseModel):
    cart_id: int
    amount: float | None
    unit: str | None
    shown: IndicativeOut | None
    tracked: bool


class ShoppingItemOut(BaseModel):
    key: str
    label: str
    name_en: str | None
    ingredient_id: str | None
    aisle: str
    section: str
    quantity: list[IndicativeOut]
    needed: list[IndicativeOut]
    prefill: PrefillOut | None
    uses: list[UseOut]
    manual_ids: list[int]
    need_amount: float | None
    units: list[str]
    purchase: PurchaseOut | None


class AisleGroupOut(BaseModel):
    aisle: str
    items: list[ShoppingItemOut]


class ShoppingListOut(BaseModel):
    check: list[ShoppingItemOut]
    aisles: list[AisleGroupOut]
    cart: list[ShoppingItemOut]
    bulk_purchase: bool


class QuantityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: float = Field(gt=0, le=MAX_AMOUNT)
    unit: Literal["g", "ml", "piece", "pack"]
    pack_size: float | None = Field(default=None, gt=0, le=MAX_AMOUNT)

    @model_validator(mode="after")
    def _pack_size(self) -> QuantityIn:
        if self.pack_size is not None and self.unit != "pack":
            raise ValueError("pack_size only with unit 'pack'")
        return self

    def to_quantity(self) -> TypedQuantity:
        return TypedQuantity(self.amount, self.unit, self.pack_size)


def _quantity(value: QuantityIn | None) -> TypedQuantity | None:
    return None if value is None else value.to_quantity()


class TickIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: ItemKey
    quantity: QuantityIn | None = None


class BulkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[TickIn] = Field(min_length=1, max_length=MAX_BULK_ITEMS)

    @model_validator(mode="after")
    def _unique(self) -> BulkIn:
        keys = [item.key for item in self.items]
        if len(set(keys)) != len(keys):
            raise ValueError("every key at most once")
        return self


class PurchasePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: QuantityIn | None


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: ItemKey
    answer: Literal["have", "to_buy"]


class ManualIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned or len(cleaned) > MAX_LABEL_LENGTH:
            raise ValueError(f"the label must have 1 to {MAX_LABEL_LENGTH} characters")
        return cleaned


class MoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: ItemKey
    aisle: str = Field(min_length=1, max_length=50)


class AislesOut(BaseModel):
    aisles: list[str]


class AisleOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order: list[str] = Field(max_length=100)


# --- serialization ---------------------------------------------------------------------


def _purchase(reading: ListReading, item: ListItem) -> PurchaseOut | None:
    row = reading.cart_rows.get(item.key)
    if row is None or row.id is None:
        return None
    event = reading.events.get(row.pantry_event_id) if row.pantry_event_id else None
    if event is None:
        return PurchaseOut(cart_id=row.id, amount=None, unit=None, shown=None, tracked=False)
    product = reading.products.get(item.key)
    unit = None if product is None else product.unit
    ingredient = get_catalog().get(item.key)
    shown = None
    if unit is not None:
        found = domain.purchased_quantity(ingredient, event.amount, unit)
        shown = None if found is None else IndicativeOut.of(found)
    return PurchaseOut(cart_id=row.id, amount=event.amount, unit=unit, shown=shown, tracked=True)


def _item(reading: ListReading, item: ListItem) -> ShoppingItemOut:
    catalog = get_catalog()
    ingredient = catalog.get(item.ingredient_id) if item.ingredient_id else None
    return ShoppingItemOut(
        key=item.key,
        label=item.label,
        name_en=None if ingredient is None else ingredient.name_en,
        ingredient_id=item.ingredient_id,
        aisle=item.aisle,
        section=item.section,
        quantity=[IndicativeOut.of(q) for q in item.quantity],
        needed=[IndicativeOut.of(q) for q in item.needed],
        prefill=None if item.prefill is None else PrefillOut.of(item.prefill),
        uses=[UseOut.of(use) for use in item.uses],
        manual_ids=list(item.manual_ids),
        need_amount=item.need_amount,
        units=service.offered_units(catalog, item, reading.products.get(item.key)),
        purchase=_purchase(reading, item) if item.section == "cart" else None,
    )


def _list(reading: ListReading) -> ShoppingListOut:
    shopping = reading.shopping
    return ShoppingListOut(
        check=[_item(reading, item) for item in shopping.check],
        aisles=[
            AisleGroupOut(aisle=group.aisle, items=[_item(reading, i) for i in group.items])
            for group in shopping.aisles
        ],
        cart=[_item(reading, item) for item in shopping.cart],
        bulk_purchase=domain.BULK_PURCHASE_ENABLED,
    )


def _read(session: SessionDep, today: dt.date) -> ShoppingListOut:
    return _list(service.read_list(session, today))


def _http(error: ShoppingError) -> HTTPException:
    return HTTPException(
        status_code=error.status, detail={"code": error.code, "params": error.params}
    )


# --- routes ----------------------------------------------------------------------------


@router.get("/shopping")
def get_list(session: SessionDep, today: Today) -> ShoppingListOut:
    """The list of the client's day, derived at every read."""
    return _read(session, today)


@router.post("/shopping/cart", status_code=status.HTTP_201_CREATED)
def post_tick(body: TickIn, session: SessionDep, today: Today) -> ShoppingListOut:
    """Tick an item off: bought, in the pantry with the prefilled (or typed) quantity."""
    try:
        service.tick(session, today, body.key, _quantity(body.quantity))
    except ShoppingError as error:
        session.rollback()
        raise _http(error) from None
    return _read(session, today)


@router.patch("/shopping/cart/{cart_id}")
def patch_purchase(
    cart_id: int, body: PurchasePatch, session: SessionDep, today: Today
) -> ShoppingListOut:
    """Change the quantity of a purchase of today (or empty it)."""
    try:
        service.update_purchase(session, today, cart_id, _quantity(body.quantity))
    except ShoppingError as error:
        session.rollback()
        raise _http(error) from None
    return _read(session, today)


@router.delete("/shopping/cart/{cart_id}")
def delete_tick(cart_id: int, session: SessionDep, today: Today) -> ShoppingListOut:
    """ "Annulla" a tick of today."""
    try:
        service.undo_tick(session, today, cart_id)
    except ShoppingError as error:
        session.rollback()
        raise _http(error) from None
    return _read(session, today)


@router.post("/shopping/bulk-purchase", status_code=status.HTTP_201_CREATED)
def post_bulk(body: BulkIn, session: SessionDep, today: Today) -> ShoppingListOut:
    """ "Ho fatto la spesa" (D1): the selected items bought, as many ticks."""
    purchases = [service.Purchase(i.key, _quantity(i.quantity)) for i in body.items]
    try:
        service.bulk_purchase(session, today, purchases)
    except ShoppingError as error:
        session.rollback()
        raise _http(error) from None
    return _read(session, today)


@router.post("/shopping/check", status_code=status.HTTP_201_CREATED)
def post_check(body: CheckIn, session: SessionDep, today: Today) -> ShoppingListOut:
    """ "Ce l'ho" / "Da comprare" in "Controlla prima di uscire"."""
    try:
        service.answer_check(session, today, body.key, body.answer)
    except ShoppingError as error:
        session.rollback()
        raise _http(error) from None
    return _read(session, today)


@router.post("/shopping/manual", status_code=status.HTTP_201_CREATED)
def post_manual(body: ManualIn, session: SessionDep, today: Today) -> ShoppingListOut:
    """A manual item, always to buy until it is ticked or removed."""
    service.add_manual(session, body.label)
    return _read(session, today)


@router.delete("/shopping/manual/{manual_id}")
def delete_manual(manual_id: int, session: SessionDep, today: Today) -> ShoppingListOut:
    try:
        service.remove_manual(session, manual_id)
    except ShoppingError as error:
        raise _http(error) from None
    return _read(session, today)


@router.put("/shopping/aisle-overrides")
def put_override(body: MoveIn, session: SessionDep, today: Today) -> ShoppingListOut:
    """ "Sposta in un altro reparto": remembered for the item."""
    try:
        service.move_item(session, body.key, body.aisle)
    except ShoppingError as error:
        raise _http(error) from None
    return _read(session, today)


@router.get("/shopping/aisles")
def get_aisles(session: SessionDep) -> AislesOut:
    return AislesOut(aisles=service.aisle_order(session))


@router.put("/shopping/aisles")
def put_aisles(body: AisleOrderIn, session: SessionDep) -> AislesOut:
    try:
        return AislesOut(aisles=service.set_aisle_order(session, body.order))
    except ShoppingError as error:
        raise _http(error) from None
