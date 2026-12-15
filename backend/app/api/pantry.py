"""Pantry API (T31, PIANO.md §4.8): ``/api/pantry``.

Thin router over ``app.services.pantry`` (the estimate is ``app.domain.pantry`` and
``app.domain.pantry_uses``). Every route needs the client's ``?today=YYYY-MM-DD``; a
product is addressed by its ``item_key`` in the ``key`` query parameter. Contract in
``docs/API.md`` ("Dispensa").
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from app.api.recipes import Today
from app.db import SessionDep
from app.domain.pantry import shown_estimate
from app.services import pantry as service
from app.services.catalog import get_catalog
from app.services.pantry import PantryError, ProductView, Quantity

router = APIRouter(tags=["pantry"])

#: Longest free-text product name of "Aggiungi".
MAX_LABEL_LENGTH = 80
#: Largest typed quantity (100 kg, 100 l or 100000 pieces): a typo, not a pantry.
MAX_AMOUNT = 100_000

Key = Annotated[str, Query(min_length=1, max_length=200, description="item_key of the product")]
EventTypeIn = Literal[
    "purchase",
    "have",
    "enough",
    "to_buy",
    "finished",
    "fresh_finished",
    "running_low",
    "manual_set",
    "fresh_uncertain",
]
SourceIn = Literal["manual", "list", "bulk", "barcode", "card", "check", "question"]


# --- schemas ---------------------------------------------------------------------------


class DisplayOut(BaseModel):
    amount: float
    unit: str
    whole: int
    fraction: str | None
    exact: float | None
    #: The estimate is less than ``amount`` (the first step): "meno di ½".
    below: bool


class PackageOut(BaseModel):
    amount: float
    unit: str


class PantryItemOut(BaseModel):
    item_key: str
    ingredient_id: str | None
    name_it: str
    name_en: str
    tab: str
    kind: str
    is_stock: bool
    unit: str
    amount: float | None
    shown: DisplayOut | None
    level: float | None
    confidence: str
    status: str
    stock_state: str
    answer: str | None
    reasons: list[str]
    expires_on: dt.date | None
    expiring_soon: bool
    last_purchase_on: dt.date | None
    usual_package: PackageOut | None

    @classmethod
    def of(cls, view: ProductView) -> PantryItemOut:
        row, state, ingredient = view.row, view.state, view.ingredient
        shown = None
        if state.amount is not None:
            display = shown_estimate(state.amount, row.unit)
            shown = DisplayOut(
                amount=display.amount,
                unit=display.unit,
                whole=display.whole,
                fraction=display.fraction,
                exact=display.exact,
                below=display.below,
            )
        package = None
        if ingredient is not None and ingredient.usual_package is not None:
            package = PackageOut(
                amount=ingredient.usual_package.amount, unit=ingredient.usual_package.unit
            )
        return cls(
            item_key=row.item_key,
            ingredient_id=None if ingredient is None else ingredient.id,
            name_it=row.item_key if ingredient is None else ingredient.name_it,
            name_en=row.item_key if ingredient is None else ingredient.name_en,
            tab=view.tab,
            kind=row.kind,
            is_stock=row.is_stock,
            unit=row.unit,
            amount=state.amount,
            shown=shown,
            level=view.level,
            confidence=state.confidence,
            status=state.status,
            stock_state=state.stock_state,
            answer=state.answer,
            reasons=[str(reason) for reason in state.reasons],
            expires_on=row.expires_on,
            expiring_soon=view.expiring_soon,
            last_purchase_on=state.last_purchase_on,
            usual_package=package,
        )


class ProposalItemOut(BaseModel):
    ingredient_id: str
    name_it: str
    name_en: str


class ProposalOut(BaseModel):
    open: bool
    items: list[ProposalItemOut]


class PantryOut(BaseModel):
    fresh: list[PantryItemOut]
    stock: list[PantryItemOut]
    long_life: list[PantryItemOut]
    stock_proposal: ProposalOut


class QuantityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: float = Field(gt=0, le=MAX_AMOUNT)
    unit: Literal["g", "ml", "piece", "pack"]

    def to_quantity(self) -> Quantity:
        return Quantity(self.amount, self.unit)


class AddIn(BaseModel):
    """Body of ``POST /api/pantry/products``: one of ``ingredient_id`` and ``label``."""

    model_config = ConfigDict(extra="forbid")

    ingredient_id: str | None = Field(default=None, min_length=1, max_length=100)
    label: str | None = None
    quantity: QuantityIn | None = None
    expires_on: dt.date | None = None
    source: Literal["manual", "barcode"] = "manual"

    @field_validator("label")
    @classmethod
    def _label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned or len(cleaned) > MAX_LABEL_LENGTH:
            raise ValueError(f"the label must have 1 to {MAX_LABEL_LENGTH} characters")
        return cleaned

    @model_validator(mode="after")
    def _one_of(self) -> AddIn:
        if (self.ingredient_id is None) == (self.label is None):
            raise ValueError("give exactly one of ingredient_id and label")
        return self


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: EventTypeIn
    quantity: QuantityIn | None = None
    source: SourceIn = "manual"

    @model_validator(mode="after")
    def _quantity(self) -> EventIn:
        if self.type == "manual_set" and self.quantity is None:
            raise ValueError("manual_set needs a quantity")
        if self.type not in ("manual_set", "purchase") and self.quantity is not None:
            raise ValueError(f"{self.type} takes no quantity")
        return self


class ProductPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_stock: StrictBool | None = None
    kind: Literal["fresh", "long_life"] | None = None
    expires_on: dt.date | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> ProductPatch:
        if not self.model_fields_set:
            raise ValueError("the body must change at least one key")
        for key in ("is_stock", "kind"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ingredient_id: str = Field(min_length=1, max_length=100)


# --- helpers ---------------------------------------------------------------------------


def _http(error: PantryError) -> HTTPException:
    return HTTPException(
        status_code=error.status, detail={"code": error.code, "params": error.params}
    )


def _item(session: SessionDep, today: dt.date, key: str) -> PantryItemOut:
    return PantryItemOut.of(service.read_product(session, today, key))


# --- routes ----------------------------------------------------------------------------


@router.get("/pantry")
def get_pantry(session: SessionDep, today: Today) -> PantryOut:
    """The three tabs of the page and the stock proposal."""
    views = service.sort_views(service.read_pantry(session, today))
    tabs: dict[str, list[PantryItemOut]] = {"fresh": [], "stock": [], "long_life": []}
    for view in views:
        tabs[view.tab].append(PantryItemOut.of(view))
    items = service.proposal_items(session, get_catalog())
    return PantryOut(
        fresh=tabs["fresh"],
        stock=tabs["stock"],
        long_life=tabs["long_life"],
        stock_proposal=ProposalOut(
            open=bool(items) and not service.proposal_closed(session),
            items=[
                ProposalItemOut(ingredient_id=i.id, name_it=i.name_it, name_en=i.name_en)
                for i in items
            ],
        ),
    )


@router.get("/pantry/product")
def get_product(session: SessionDep, today: Today, key: Key) -> PantryItemOut:
    try:
        return _item(session, today, key)
    except PantryError as error:
        raise _http(error) from None


@router.post("/pantry/products", status_code=status.HTTP_201_CREATED)
def post_product(body: AddIn, session: SessionDep, today: Today) -> PantryItemOut:
    """ "Aggiungi": a product bought or found at home, with optional quantity and expiry."""
    try:
        row = service.add_product(
            session,
            today,
            ingredient_id=body.ingredient_id,
            label=body.label,
            quantity=None if body.quantity is None else body.quantity.to_quantity(),
            expires_on=body.expires_on,
            source=body.source,
        )
    except PantryError as error:
        session.rollback()
        raise _http(error) from None
    return _item(session, today, row.item_key)


@router.post("/pantry/product/events", status_code=status.HTTP_201_CREATED)
def post_event(body: EventIn, session: SessionDep, today: Today, key: Key) -> PantryItemOut:
    """One answer or fact about a product ("Finito", "Ce l'ho", "Sta finendo", ...)."""
    try:
        quantity = None if body.quantity is None else body.quantity.to_quantity()
        amount = service.event_amount(session, key, quantity)
        service.record_event(session, today, key, body.type, amount=amount, source=body.source)
    except PantryError as error:
        session.rollback()
        raise _http(error) from None
    return _item(session, today, key)


@router.patch("/pantry/product")
def patch_product(body: ProductPatch, session: SessionDep, today: Today, key: Key) -> PantryItemOut:
    changes = service.ProductChanges(
        is_stock=body.is_stock,
        kind=body.kind,
        expires_on=body.expires_on,
        set_expiry="expires_on" in body.model_fields_set,
    )
    try:
        service.update_product(session, today, key, changes)
    except PantryError as error:
        raise _http(error) from None
    return _item(session, today, key)


@router.post("/pantry/stock-proposal/confirm", status_code=status.HTTP_201_CREATED)
def post_confirm(body: ConfirmIn, session: SessionDep, today: Today) -> PantryItemOut:
    """A typical stock product confirmed with one tap."""
    try:
        row = service.confirm_stock(session, today, body.ingredient_id)
    except PantryError as error:
        session.rollback()
        raise _http(error) from None
    return _item(session, today, row.item_key)


@router.post("/pantry/stock-proposal/close", status_code=status.HTTP_204_NO_CONTENT)
def post_close(session: SessionDep, today: Today) -> Response:
    """ "Fatto": the stock proposal does not come back."""
    del today  # required like on every pantry route, unused
    service.close_proposal(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
