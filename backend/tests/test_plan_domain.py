"""Weekly plan rules (``app.domain.plan``, PIANO.md §4.5): weeks, "saltato", copy, guests."""

import datetime as dt
from dataclasses import replace

import pytest

from app.domain import plan
from app.domain.plan import EMPTY, FREE, LEFTOVER, RECIPE, CopiedMeal, MealKey, PlanSlot
from app.domain.recipes import MealRecord, is_done

MON = dt.date(2026, 12, 14)
PREV = MON - dt.timedelta(weeks=1)


def test_week_start_is_the_monday() -> None:
    assert plan.week_start(dt.date(2026, 12, 20)) == MON  # Sunday
    assert plan.week_start(MON) == MON
    assert plan.is_week_start(MON) and not plan.is_week_start(MON + dt.timedelta(days=1))


def test_a_week_has_14_meals_lunch_before_dinner() -> None:
    keys = plan.week_keys(MON)
    assert len(keys) == 14
    assert keys[:3] == [
        MealKey(MON, "lunch"),
        MealKey(MON, "dinner"),
        MealKey(MON + dt.timedelta(days=1), "lunch"),
    ]
    assert keys[-1] == MealKey(MON + dt.timedelta(days=6), "dinner")


def test_upcoming_are_the_next_14_meals_from_today() -> None:
    today = dt.date(2026, 12, 17)  # a Thursday: crosses into the next week
    keys = plan.upcoming_keys(today)
    assert len(keys) == plan.UPCOMING_MEALS == 14
    assert keys[0] == MealKey(today, "lunch")
    assert keys[-1] == MealKey(today + dt.timedelta(days=6), "dinner")


def test_past_weeks_are_the_8_before_the_current_one() -> None:
    weeks = plan.past_weeks(dt.date(2026, 12, 17))
    assert weeks[0] == PREV
    assert weeks[-1] == MON - dt.timedelta(weeks=8)
    assert len(weeks) == plan.PAST_WEEKS == 8


@pytest.mark.parametrize(
    ("days_ago", "allowed"), [(-1, False), (0, True), (3, True), (7, True), (8, False)]
)
def test_skipped_only_for_meals_of_today_and_the_7_days_before(
    days_ago: int, allowed: bool
) -> None:
    on = MON - dt.timedelta(days=days_ago)
    assert plan.can_skip(RECIPE, on, MON) is allowed


@pytest.mark.parametrize("kind", [EMPTY, LEFTOVER, FREE, "out"])
def test_only_a_meal_with_a_recipe_can_be_skipped(kind: str) -> None:
    assert not plan.can_skip(kind, MON, MON)


def test_a_past_meal_is_done_a_skipped_one_is_not() -> None:
    """The plan uses the same rule as the statistics (``is_done``, PIANO.md §3)."""
    yesterday = MON - dt.timedelta(days=1)
    assert is_done(MealRecord(on=yesterday, kind=RECIPE, skipped=False, cooked=False), MON)
    assert not is_done(MealRecord(on=yesterday, kind=RECIPE, skipped=True, cooked=False), MON)
    assert not is_done(MealRecord(on=MON, kind=RECIPE, skipped=False, cooked=False), MON)
    assert not is_done(MealRecord(on=yesterday, kind=LEFTOVER, skipped=False, cooked=False), MON)


def test_guest_names_are_cleaned_without_duplicates() -> None:
    names = plan.clean_guest_names(["  Anna ", "Marco  Rossi", "anna", "", "Nicolò", "NICOLO"])
    assert names == ("Anna", "Marco Rossi", "Nicolò")


def test_guest_name_suggestions_most_used_first() -> None:
    meals = [["Marco"], ["Anna", "Marco"], ["anna", "Zoe"], ["Bea"]]
    assert plan.guest_name_suggestions(meals) == ("anna", "Marco", "Bea", "Zoe")


# --- "Ripeti una settimana passata" ------------------------------------------------------


def week(monday: dt.date, first_id: int) -> list[PlanSlot]:
    return [
        PlanSlot(id=first_id + n, on=key.on, meal=key.meal, kind=EMPTY, people=1, servings=1)
        for n, key in enumerate(plan.week_keys(monday))
    ]


def put(slots: list[PlanSlot], index: int, **changes: object) -> None:
    slots[index] = replace(slots[index], **changes)  # type: ignore[arg-type]


def test_copy_fills_only_the_empty_slots_same_day_and_meal() -> None:
    source, target = week(PREV, 100), week(MON, 200)
    put(source, 0, kind=RECIPE, recipe_id=1, people=4, servings=6)  # Mon lunch
    put(source, 3, kind=RECIPE, recipe_id=2, people=2, servings=2)  # Tue dinner
    put(source, 5, kind=FREE)  # Wed dinner: not a meal with a recipe
    put(target, 3, kind=RECIPE, recipe_id=9)  # Tue dinner already planned
    copies = plan.repeat_week(
        source, target, source_week=PREV, target_week=MON, today=MON, is_assignable=lambda _: True
    )
    assert copies == [
        CopiedMeal(target_slot_id=200, kind=RECIPE, recipe_id=1, people=4, servings=6)
    ]


def test_copy_skips_past_slots_and_recipes_that_cannot_be_planned() -> None:
    source, target = week(PREV, 100), week(MON, 200)
    put(source, 0, kind=RECIPE, recipe_id=1)  # Mon lunch: before today
    put(source, 4, kind=RECIPE, recipe_id=2)  # Wed lunch: deleted recipe
    put(source, 6, kind=RECIPE, recipe_id=3, skipped=True)  # Thu lunch: skipped, copied
    copies = plan.repeat_week(
        source,
        target,
        source_week=PREV,
        target_week=MON,
        today=MON + dt.timedelta(days=1),
        is_assignable=lambda recipe_id: recipe_id != 2,
    )
    assert [(c.target_slot_id, c.recipe_id) for c in copies] == [(206, 3)]


def test_copy_takes_leftovers_only_with_their_origin() -> None:
    source, target = week(PREV, 100), week(MON, 200)
    put(source, 0, kind=RECIPE, recipe_id=1, people=2, servings=4)
    put(source, 1, kind=LEFTOVER, recipe_id=1, leftover_of=100, people=2)  # copied with origin
    put(source, 2, kind=RECIPE, recipe_id=5, people=1, servings=2)  # origin not copied: taken
    put(source, 3, kind=LEFTOVER, recipe_id=5, leftover_of=102)
    put(source, 4, kind=LEFTOVER, recipe_id=7, leftover_of=90)  # origin in the week before
    put(target, 2, kind=FREE)
    copies = plan.repeat_week(
        source, target, source_week=PREV, target_week=MON, today=MON, is_assignable=lambda _: True
    )
    assert copies == [
        CopiedMeal(target_slot_id=200, kind=RECIPE, recipe_id=1, people=2, servings=4),
        CopiedMeal(
            target_slot_id=201, kind=LEFTOVER, recipe_id=1, people=2, servings=1, leftover_of=200
        ),
    ]


def test_copy_skips_a_leftover_whose_origin_changed_recipe() -> None:
    source, target = week(PREV, 100), week(MON, 200)
    put(source, 0, kind=RECIPE, recipe_id=1, people=1, servings=3)
    put(source, 1, kind=LEFTOVER, recipe_id=4, leftover_of=100)
    copies = plan.repeat_week(
        source, target, source_week=PREV, target_week=MON, today=MON, is_assignable=lambda _: True
    )
    assert [c.kind for c in copies] == [RECIPE]
