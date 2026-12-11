"""Helpers of the recipe tests: create recipes through the API, add plan meals and ratings.

The plan API arrives with T20 and the ratings with T50: until then the tests write
``meal_slot`` and ``rating`` rows directly, as those tasks will.
"""

import datetime as dt
from typing import Any

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db import get_engine
from app.models.plan import MealSlot
from app.models.recipes import Rating

TODAY = dt.date(2026, 12, 14)
Q = f"today={TODAY.isoformat()}"


def recipe_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "Pasta e zucchine",
        "category": "first_course",
        "servings": 2,
        "tags": ["veloce"],
        "prep_min": 10,
        "cook_min": 15,
        "ingredients_text": "2 zucchine\n200 g di pasta\nsale q.b.",
        "steps_text": "Tagliate le zucchine.\nCuocete la pasta.",
    }
    body.update(overrides)
    return body


def create_recipe(client: TestClient, **overrides: Any) -> dict[str, Any]:
    response = client.post(f"/api/recipes?{Q}", json=recipe_body(**overrides))
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def add_slot(
    recipe_id: int | None,
    days: int,
    *,
    meal: str = "dinner",
    kind: str = "recipe",
    skipped: bool = False,
    cooked: bool = False,
    draft_recipe_id: int | None = None,
    draft_rejected: list[int] | None = None,
) -> int:
    """A plan meal ``days`` after ``TODAY``; returns its id."""
    slot = MealSlot(
        date=TODAY + dt.timedelta(days=days),
        meal=meal,
        kind=kind,
        recipe_id=recipe_id,
        people=2,
        servings=2,
        skipped=skipped,
        cooked_at=dt.datetime(2026, 12, 14, 20, 0, tzinfo=dt.UTC) if cooked else None,
        draft_recipe_id=draft_recipe_id,
        draft_reasons=[{"code": "to_try"}] if draft_recipe_id else [],
        draft_rejected=draft_rejected or [],
    )
    with Session(get_engine()) as session:
        session.add(slot)
        session.commit()
        assert slot.id is not None
        return slot.id


def add_rating(recipe_id: int, verdict: str, stars: int | None = None) -> None:
    with Session(get_engine()) as session:
        session.add(Rating(recipe_id=recipe_id, date=TODAY, verdict=verdict, stars=stars))
        session.commit()


def get_slot(slot_id: int) -> MealSlot:
    with Session(get_engine()) as session:
        slot = session.get(MealSlot, slot_id)
        assert slot is not None
        return slot
