"""Cooking mode API (T52, PIANO.md §4.10): ``/api/cooking``.

Thin router over ``app.services.cooking`` (rules in ``app.domain.cooking`` and
``app.domain.cards``). Every route needs the client's ``?today=YYYY-MM-DD``. The final
card of a meal of the plan is ``/api/cards/{slot_id}`` (T50); the final card of a
cooking outside the plan is addressed by its session here, with the same shape and the
same answers. Contract in ``docs/API.md`` ("Modalità cottura (T52)").
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.cards import (
    CardRecipeOut,
    DetailsIn,
    DetailsOut,
    FreshOut,
    Key,
    MealCardOut,
    VerdictIn,
)
from app.api.recipes import Today
from app.db import SessionDep
from app.domain.limits import MAX_SERVINGS
from app.models.plan import MealSlot
from app.services import cards as cards_service
from app.services import cooking as service
from app.services.cards import CardError
from app.services.cooking import CookingError, SessionCardView
from app.services.recipes import photo_url

router = APIRouter(tags=["cooking"])

SessionIdPath = Annotated[int, Path(ge=1, description="id of the cooking outside the plan")]
RecipeIdQuery = Annotated[int, Query(ge=1)]


# --- schemas ---------------------------------------------------------------------------


class PlanMealOut(BaseModel):
    id: int
    date: dt.date
    meal: str
    servings: int


class PlanMealResult(BaseModel):
    slot: PlanMealOut | None

    @classmethod
    def of(cls, slot: MealSlot | None) -> PlanMealResult:
        if slot is None:
            return cls(slot=None)
        assert slot.id is not None
        return cls(
            slot=PlanMealOut(id=slot.id, date=slot.date, meal=slot.meal, servings=slot.servings)
        )


class FinishIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipe_id: int = Field(ge=1)
    servings: int = Field(ge=1, le=MAX_SERVINGS)
    slot_id: int | None = Field(default=None, ge=1)


class CookingCardOut(BaseModel):
    """``MealCard`` of ``docs/API.md`` with the id of the card: ``slot_id`` for a meal of
    the plan, ``session_id`` for a cooking outside the plan (then ``meal`` is ``null``)."""

    slot_id: int | None
    session_id: int | None
    date: dt.date
    meal: str | None
    recipe: CardRecipeOut
    open: bool
    expires_on: dt.date
    verdict: str | None
    details: DetailsOut
    fresh: list[FreshOut]

    @classmethod
    def of_slot(cls, card: MealCardOut) -> CookingCardOut:
        return cls(session_id=None, **card.model_dump())

    @classmethod
    def of_session(cls, view: SessionCardView) -> CookingCardOut:
        recipe, rating, row = view.recipe, view.rating, view.row
        assert recipe.id is not None and row.id is not None
        deleted = recipe.deleted_at is not None
        details = DetailsOut()
        if rating is not None:
            details = DetailsOut(
                stars=rating.stars,
                effort=rating.effort,
                notes=rating.notes,
                make_again=rating.make_again,
            )
        return cls(
            slot_id=None,
            session_id=row.id,
            date=row.date,
            meal=None,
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


# --- routes ----------------------------------------------------------------------------


def _http(error: CookingError | CardError) -> HTTPException:
    return HTTPException(
        status_code=error.status, detail={"code": error.code, "params": error.params}
    )


@router.get("/cooking/plan-meal")
def get_plan_meal(session: SessionDep, today: Today, recipe_id: RecipeIdQuery) -> PlanMealResult:
    """The meal of today's plan a "Cucina ora" of the recipe belongs to (or ``null``)."""
    return PlanMealResult.of(service.plan_meal(session, today, recipe_id))


@router.post("/cooking/finish")
def post_finish(body: FinishIn, session: SessionDep, today: Today) -> CookingCardOut:
    """The end of the cooking: the meal is cooked; the answer is its final card."""
    try:
        done = service.finish(session, today, body.recipe_id, body.servings, body.slot_id)
        if done.slot is not None:
            assert done.slot.id is not None
            view = cards_service.read_card(session, today, done.slot.id)
            return CookingCardOut.of_slot(MealCardOut.of(view))
        assert done.cooking is not None and done.cooking.id is not None
        return CookingCardOut.of_session(service.read_card(session, today, done.cooking.id))
    except (CookingError, CardError) as error:
        session.rollback()
        raise _http(error) from None


@router.get("/cooking/sessions/{session_id}/card")
def get_card(session_id: SessionIdPath, session: SessionDep, today: Today) -> CookingCardOut:
    try:
        return CookingCardOut.of_session(service.read_card(session, today, session_id))
    except CardError as error:
        raise _http(error) from None


@router.put("/cooking/sessions/{session_id}/card/verdict")
def put_verdict(
    session_id: SessionIdPath, body: VerdictIn, session: SessionDep, today: Today
) -> CookingCardOut:
    try:
        view = service.set_verdict(session, today, session_id, body.verdict)
        return CookingCardOut.of_session(view)
    except CardError as error:
        session.rollback()
        raise _http(error) from None


@router.patch("/cooking/sessions/{session_id}/card/details")
def patch_details(
    session_id: SessionIdPath, body: DetailsIn, session: SessionDep, today: Today
) -> CookingCardOut:
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    try:
        return CookingCardOut.of_session(service.set_details(session, today, session_id, changes))
    except CardError as error:
        session.rollback()
        raise _http(error) from None


@router.post("/cooking/sessions/{session_id}/card/fresh/finished")
def post_fresh_finished(
    session_id: SessionIdPath, session: SessionDep, today: Today, key: Key
) -> CookingCardOut:
    try:
        return CookingCardOut.of_session(service.finish_fresh(session, today, session_id, key))
    except CardError as error:
        session.rollback()
        raise _http(error) from None


@router.delete("/cooking/sessions/{session_id}/card/fresh/finished")
def delete_fresh_finished(
    session_id: SessionIdPath, session: SessionDep, today: Today, key: Key
) -> CookingCardOut:
    try:
        return CookingCardOut.of_session(service.undo_fresh(session, today, session_id, key))
    except CardError as error:
        session.rollback()
        raise _http(error) from None


@router.post("/cooking/sessions/{session_id}/card/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def post_dismiss(session_id: SessionIdPath, session: SessionDep, today: Today) -> Response:
    try:
        service.dismiss(session, today, session_id)
    except CardError as error:
        raise _http(error) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
