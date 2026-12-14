"""Home "Oggi" API (T51, PIANO.md §4.9): ``GET /api/home``.

Thin router over ``app.services.home`` (rules in ``app.domain.home``). Read only: the
answers of the home go through the routes that already exist (pantry events, cards).
Contract in ``docs/API.md`` ("Home Oggi").
"""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.recipes import Today
from app.db import SessionDep
from app.services import home as service
from app.services.home import MealView, Names
from app.services.recipes import photo_url

router = APIRouter(tags=["home"])


class HomeRecipeOut(BaseModel):
    id: int
    title: str
    photo_url: str | None
    deleted: bool


class HomeMealOut(BaseModel):
    slot_id: int
    meal: str
    kind: str
    recipe: HomeRecipeOut
    can_cook: bool

    @classmethod
    def of(cls, view: MealView) -> HomeMealOut:
        recipe = view.recipe
        assert recipe.id is not None
        deleted = recipe.deleted_at is not None
        return cls(
            slot_id=view.meal.slot_id,
            meal=view.meal.meal,
            kind=view.meal.kind,
            recipe=HomeRecipeOut(
                id=recipe.id,
                title=recipe.title,
                photo_url=None if deleted else photo_url(recipe),
                deleted=deleted,
            ),
            can_cook=view.meal.can_cook,
        )


class QuestionOut(BaseModel):
    item_key: str
    name_it: str
    name_en: str
    reason: str


class ExpiringOut(BaseModel):
    item_key: str
    name_it: str
    name_en: str
    expires_on: dt.date


class StockOut(BaseModel):
    item_key: str
    name_it: str
    name_en: str
    last_purchase_on: dt.date | None
    in_list: bool


class HomeOut(BaseModel):
    meals: list[HomeMealOut]
    questions: list[QuestionOut]
    expiring: list[ExpiringOut]
    proposal_week: dt.date
    stock: list[StockOut]


def _names(names: Names) -> dict[str, str]:
    return {"name_it": names.name_it, "name_en": names.name_en}


@router.get("/home")
def get_home(session: SessionDep, today: Today) -> HomeOut:
    """What the home shows on the client's ``today`` (the meal cards are ``/api/cards``)."""
    view = service.read_home(session, today)
    return HomeOut(
        meals=[HomeMealOut.of(meal) for meal in view.meals],
        questions=[
            QuestionOut(item_key=q.item_key, reason=str(q.reason), **_names(names))
            for q, names in view.questions
        ],
        expiring=[
            ExpiringOut(item_key=item.item_key, expires_on=item.expires_on, **_names(names))
            for item, names in view.expiring
        ],
        proposal_week=view.proposal_week,
        stock=[
            StockOut(
                item_key=line.item_key,
                last_purchase_on=line.last_purchase_on,
                in_list=line.in_list,
                **_names(names),
            )
            for line, names in view.stock
        ],
    )
