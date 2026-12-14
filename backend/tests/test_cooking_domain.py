"""Cooking mode: pure rules of the end of a cooking (T52, ``app.domain.cooking``)."""

import datetime as dt

import pytest

from app.domain.cooking import (
    COOKED_PORTIONS_RULE,
    PlanMeal,
    finish_problem,
    plan_meal_for,
    slot_servings_after_cooking,
)

TODAY = dt.date(2028, 4, 3)


def meal(slot_id: int, **changes: object) -> PlanMeal:
    values: dict[str, object] = {
        "slot_id": slot_id,
        "on": TODAY,
        "meal": "dinner",
        "kind": "recipe",
        "recipe_id": 7,
        "skipped": False,
        "cooked": False,
    }
    values.update(changes)
    return PlanMeal(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("rule", "planned", "cooked", "expected"),
    [
        ("cooked", 2, 4, 4),
        ("cooked", 4, 2, 2),
        ("keep", 2, 4, 2),
        ("if_more", 2, 4, 4),
        ("if_more", 4, 2, 4),
    ],
)
def test_servings_of_the_meal_after_cooking(
    rule: str, planned: int, cooked: int, expected: int
) -> None:
    assert slot_servings_after_cooking(planned, cooked, rule) == expected  # type: ignore[arg-type]


def test_d13_default_is_the_servings_cooked() -> None:
    """D13 (b): the pantry counts what was cooked."""
    assert COOKED_PORTIONS_RULE == "cooked"
    assert slot_servings_after_cooking(2, 5) == 5


def test_plan_meal_is_the_first_meal_of_today_not_cooked_yet() -> None:
    lunch, dinner = meal(1, meal="lunch"), meal(2, meal="dinner")
    assert plan_meal_for([dinner, lunch], 7, TODAY) == lunch
    assert plan_meal_for([dinner, meal(1, meal="lunch", cooked=True)], 7, TODAY) == dinner
    assert plan_meal_for([meal(1, meal="lunch", skipped=True), dinner], 7, TODAY) == dinner


@pytest.mark.parametrize(
    "other",
    [
        {"on": TODAY + dt.timedelta(days=1)},
        {"on": TODAY - dt.timedelta(days=1)},
        {"recipe_id": 8},
        {"kind": "leftover"},
        {"skipped": True},
        {"cooked": True},
    ],
)
def test_no_plan_meal_means_cooking_outside_the_plan(other: dict[str, object]) -> None:
    assert plan_meal_for([meal(1, **other)], 7, TODAY) is None


def test_finish_problems() -> None:
    assert finish_problem(meal(1), 7, TODAY) is None
    assert finish_problem(meal(1, on=TODAY - dt.timedelta(days=1)), 7, TODAY) is None
    assert finish_problem(meal(1, skipped=True), 7, TODAY) is None
    assert finish_problem(meal(1, recipe_id=8), 7, TODAY) == "cooking_slot_changed"
    assert finish_problem(meal(1, kind="empty", recipe_id=None), 7, TODAY) == (
        "cooking_slot_changed"
    )
    assert finish_problem(meal(1, on=TODAY + dt.timedelta(days=1)), 7, TODAY) == (
        "cooking_slot_in_future"
    )
