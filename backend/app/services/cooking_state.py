"""Cooking outside the plan on the database (T52): ``cooking_session`` rows.

A small reader with no dependency on the other services (like ``card_state``), so the
pantry (uses, ignored final cards), the recipes (statistics) and the cooking service
can all use it. The rules are in ``app.domain.cooking`` and ``app.domain.cards``.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import asdict
from typing import Any

from sqlmodel import Session, col, select

from app.domain.cards import CardMeal
from app.domain.recipes import RECIPE_KIND, MealRecord
from app.domain.shopping import PlannedMeal
from app.domain.types import ParsedLine
from app.models.cooking import CookingSession
from app.models.recipes import Recipe
from app.services.card_state import local_day

#: ``PlannedMeal.meal`` of a cooking outside the plan (it is neither lunch nor dinner).
COOKING_MEAL = "cooking"


def dose_lines(lines: Iterable[ParsedLine]) -> list[dict[str, Any]]:
    """The lines of a dose as stored in ``cooking_session.lines``."""
    return [asdict(line) for line in lines]


def stored_lines(row: CookingSession) -> tuple[ParsedLine, ...]:
    return tuple(ParsedLine(**item) for item in row.lines)


def sessions(
    session: Session, start: dt.date | None = None, end: dt.date | None = None
) -> list[CookingSession]:
    """The cookings outside the plan from ``start`` to ``end`` (both included), in order."""
    statement = select(CookingSession).order_by(col(CookingSession.date), col(CookingSession.id))
    if start is not None:
        statement = statement.where(col(CookingSession.date) >= start)
    if end is not None:
        statement = statement.where(col(CookingSession.date) <= end)
    return list(session.exec(statement).all())


def planned_meal(session: Session, row: CookingSession) -> PlannedMeal:
    """A cooking as a done meal of the pantry's domain, with the dose it used (D11).

    ``slot_id`` is the id of the session (a separate id space from the plan slots).
    """
    assert row.id is not None
    recipe = session.get(Recipe, row.recipe_id)
    return PlannedMeal(
        slot_id=row.id,
        on=row.date,
        meal=COOKING_MEAL,
        kind=RECIPE_KIND,
        recipe_title="" if recipe is None else recipe.title,
        recipe_servings=max(1, row.recipe_servings),
        servings=max(1, row.servings),
        lines=stored_lines(row),
        skipped=False,
        cooked=True,
    )


def card_meal(row: CookingSession) -> CardMeal:
    """The final card of a cooking with the rules of the meal cards (``app.domain.cards``):
    a cooked meal of its day, answered when it has a verdict, closed by its ✕."""
    assert row.id is not None
    return CardMeal(
        slot_id=row.id,
        on=row.date,
        kind=RECIPE_KIND,
        skipped=False,
        cooked=True,
        answered=row.rating_id is not None,
        dismissed_on=None if row.dismissed_at is None else local_day(row.dismissed_at),
    )


def meal_records(session: Session, recipe_id: int | None = None) -> dict[int, list[MealRecord]]:
    """The cookings outside the plan as done meals, grouped by recipe (statistics)."""
    statement = select(CookingSession)
    if recipe_id is not None:
        statement = statement.where(CookingSession.recipe_id == recipe_id)
    grouped: dict[int, list[MealRecord]] = {}
    for row in session.exec(statement):
        grouped.setdefault(row.recipe_id, []).append(
            MealRecord(on=row.date, kind=RECIPE_KIND, skipped=False, cooked=True)
        )
    return grouped
