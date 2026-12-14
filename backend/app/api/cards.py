"""Meal cards and ratings API (T50, PIANO.md §4.9): ``/api/cards``.

Thin router over ``app.services.cards`` (rules in ``app.domain.cards``). Every route
needs the client's ``?today=YYYY-MM-DD``; a card is addressed by the id of its plan slot.
Contract in ``docs/API.md`` ("Card dei pasti e valutazioni").
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from app.api.recipes import Today
from app.db import SessionDep
from app.services import cards as service
from app.services.cards import CardError, CardView
from app.services.recipes import photo_url

router = APIRouter(tags=["cards"])

#: Longest note of a rating.
MAX_NOTES_LENGTH = 1000

SlotIdPath = Annotated[int, Path(ge=1, description="id of the plan slot of the meal")]
Key = Annotated[str, Query(min_length=1, max_length=200, description="item_key of the product")]


# --- schemas ---------------------------------------------------------------------------


class CardRecipeOut(BaseModel):
    id: int
    title: str
    photo_url: str | None
    deleted: bool


class DetailsOut(BaseModel):
    stars: int | None = None
    effort: str | None = None
    notes: str | None = None
    make_again: bool | None = None


class FreshOut(BaseModel):
    item_key: str
    name_it: str
    name_en: str
    finished: bool


class MealCardOut(BaseModel):
    slot_id: int
    date: dt.date
    meal: str
    recipe: CardRecipeOut
    open: bool
    expires_on: dt.date
    verdict: str | None
    details: DetailsOut
    fresh: list[FreshOut]

    @classmethod
    def of(cls, view: CardView) -> MealCardOut:
        recipe, rating = view.recipe, view.rating
        deleted = recipe.deleted_at is not None
        assert recipe.id is not None and view.slot.id is not None
        details = DetailsOut()
        if rating is not None:
            details = DetailsOut(
                stars=rating.stars,
                effort=rating.effort,
                notes=rating.notes,
                make_again=rating.make_again,
            )
        return cls(
            slot_id=view.slot.id,
            date=view.slot.date,
            meal=view.slot.meal,
            recipe=CardRecipeOut(
                id=recipe.id,
                title=recipe.title,
                photo_url=None if deleted else photo_url(recipe),
                deleted=deleted,
            ),
            open=view.open,
            expires_on=view.expires_on,
            verdict=None if rating is None else rating.verdict,
            details=details,
            fresh=[
                FreshOut(
                    item_key=chip.item_key,
                    name_it=chip.name_it,
                    name_en=chip.name_en,
                    finished=chip.finished,
                )
                for chip in view.fresh
            ],
        )


class CardsOut(BaseModel):
    cards: list[MealCardOut]


class VerdictIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["liked", "disliked"]


class DetailsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stars: int | None = Field(default=None, ge=1, le=5)
    effort: Literal["easy", "right", "too_complex"] | None = None
    notes: str | None = None
    make_again: StrictBool | None = None

    @field_validator("notes")
    @classmethod
    def _notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) > MAX_NOTES_LENGTH:
            raise ValueError(f"the notes can have at most {MAX_NOTES_LENGTH} characters")
        return cleaned or None

    @model_validator(mode="after")
    def _not_empty(self) -> DetailsIn:
        if not self.model_fields_set:
            raise ValueError("the body must change at least one key")
        return self


# --- routes ----------------------------------------------------------------------------


def _http(error: CardError) -> HTTPException:
    return HTTPException(
        status_code=error.status, detail={"code": error.code, "params": error.params}
    )


@router.get("/cards")
def get_cards(session: SessionDep, today: Today) -> CardsOut:
    """The open cards of the meals just done, the most recent first."""
    return CardsOut(cards=[MealCardOut.of(view) for view in service.open_cards(session, today)])


@router.get("/cards/{slot_id}")
def get_card(slot_id: SlotIdPath, session: SessionDep, today: Today) -> MealCardOut:
    try:
        return MealCardOut.of(service.read_card(session, today, slot_id))
    except CardError as error:
        raise _http(error) from None


@router.put("/cards/{slot_id}/verdict")
def put_verdict(
    slot_id: SlotIdPath, body: VerdictIn, session: SessionDep, today: Today
) -> MealCardOut:
    """👍 / 👎 in one tap."""
    try:
        return MealCardOut.of(service.set_verdict(session, today, slot_id, body.verdict))
    except CardError as error:
        session.rollback()
        raise _http(error) from None


@router.patch("/cards/{slot_id}/details")
def patch_details(
    slot_id: SlotIdPath, body: DetailsIn, session: SessionDep, today: Today
) -> MealCardOut:
    """The optional details of the rating."""
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    try:
        return MealCardOut.of(service.set_details(session, today, slot_id, changes))
    except CardError as error:
        session.rollback()
        raise _http(error) from None


@router.post("/cards/{slot_id}/fresh/finished")
def post_fresh_finished(
    slot_id: SlotIdPath, session: SessionDep, today: Today, key: Key
) -> MealCardOut:
    """A fresh chip tapped: the product is finished."""
    try:
        return MealCardOut.of(service.finish_fresh(session, today, slot_id, key))
    except CardError as error:
        session.rollback()
        raise _http(error) from None


@router.delete("/cards/{slot_id}/fresh/finished")
def delete_fresh_finished(
    slot_id: SlotIdPath, session: SessionDep, today: Today, key: Key
) -> MealCardOut:
    """The tap on a fresh chip undone."""
    try:
        return MealCardOut.of(service.undo_fresh(session, today, slot_id, key))
    except CardError as error:
        session.rollback()
        raise _http(error) from None


@router.post("/cards/{slot_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def post_dismiss(slot_id: SlotIdPath, session: SessionDep, today: Today) -> Response:
    """The ✕ of the card: closed, no question asked."""
    try:
        service.dismiss(session, today, slot_id)
    except CardError as error:
        raise _http(error) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
