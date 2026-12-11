"""Leftovers as pure functions (``app.domain.leftovers``, PIANO.md §4.5, LEZIONI.md §6.4)."""

import datetime as dt
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain import leftovers as lo
from app.domain.plan import EMPTY, FREE, LEFTOVER, OUT, RECIPE, MealKey, PlanSlot

MON = dt.date(2026, 12, 14)
TUE = MON + dt.timedelta(days=1)
WED = MON + dt.timedelta(days=2)
THU = MON + dt.timedelta(days=3)


ORIGIN = PlanSlot(id=1, on=MON, meal="lunch", kind=RECIPE, recipe_id=7, people=2, servings=5)


def origin(**changes: Any) -> PlanSlot:
    """The meal giving the leftovers: Monday lunch, recipe 7, 2 people, 5 servings."""
    return replace(ORIGIN, **changes)


def slot(slot_id: int, on: dt.date, meal: str, kind: str = EMPTY, **changes: Any) -> PlanSlot:
    return replace(PlanSlot(id=slot_id, on=on, meal=meal, kind=kind), **changes)


def leftover(slot_id: int, on: dt.date, meal: str, people: int = 1, **changes: Any) -> PlanSlot:
    base = slot(slot_id, on, meal, LEFTOVER, recipe_id=7, leftover_of=1, people=people)
    return replace(base, **changes)


# --- spare servings ---------------------------------------------------------------------


def test_spare_servings_are_servings_minus_people_minus_leftovers_already_linked() -> None:
    meal = origin()  # 5 servings, 2 people → 3 spare
    assert lo.spare_servings(meal, [meal]) == 3
    linked = [meal, leftover(2, MON, "dinner", people=2)]
    assert lo.spare_servings(meal, linked) == 1
    # A leftover of another meal does not count.
    other = leftover(3, TUE, "lunch", people=1, leftover_of=99)
    assert lo.spare_servings(meal, [*linked, other]) == 1


def test_spare_servings_never_go_below_zero() -> None:
    meal = origin(servings=2, people=4)
    assert lo.spare_servings(meal, [meal]) == 0


# --- days -------------------------------------------------------------------------------


def test_dinner_of_the_same_day_is_zero_days() -> None:
    meal = origin(meal="lunch")
    assert lo.check_target(meal, slot(2, MON, "dinner"), leftover_days=0, slots=[meal]) is None
    error = lo.check_target(meal, slot(3, TUE, "lunch"), leftover_days=0, slots=[meal])
    assert error == lo.LeftoverError(lo.TARGET_OUT_OF_RANGE, {"until": MON})


def test_leftovers_last_leftover_days_after_the_meal() -> None:
    meal = origin(meal="dinner")
    assert lo.until(MON, 2) == WED
    assert lo.check_target(meal, slot(2, WED, "dinner"), leftover_days=2, slots=[]) is None
    error = lo.check_target(meal, slot(3, THU, "lunch"), leftover_days=2, slots=[])
    assert error is not None and error.code == lo.TARGET_OUT_OF_RANGE


@pytest.mark.parametrize(("on", "meal"), [(MON, "lunch"), (MON - dt.timedelta(days=1), "dinner")])
def test_leftovers_only_go_after_their_meal(on: dt.date, meal: str) -> None:
    error = lo.check_target(origin(meal="lunch"), slot(5, on, meal), leftover_days=2, slots=[])
    assert error is not None and error.code == lo.TARGET_OUT_OF_RANGE


# --- what can give leftovers ------------------------------------------------------------


def test_no_leftovers_of_leftovers() -> None:
    chain = leftover(1, MON, "lunch", people=1, servings=5)
    error = lo.check_target(chain, slot(2, MON, "dinner"), leftover_days=2, slots=[])
    assert error == lo.LeftoverError(lo.NO_LEFTOVERS_OF_LEFTOVERS)
    assert lo.first_target(chain, leftover_days=2, slots=[], today=MON, default_people=1) is None


@pytest.mark.parametrize("kind", [EMPTY, FREE, OUT])
def test_leftovers_only_come_from_a_meal_with_a_recipe(kind: str) -> None:
    meal = origin(kind=kind, recipe_id=None)
    error = lo.check_target(meal, slot(2, MON, "dinner"), leftover_days=2, slots=[])
    assert error == lo.LeftoverError(lo.LEFTOVERS_NEED_RECIPE, {"kind": kind})


def test_a_skipped_meal_gives_no_leftovers() -> None:
    meal = origin(skipped=True)
    error = lo.check_target(meal, slot(2, MON, "dinner"), leftover_days=2, slots=[])
    assert error == lo.LeftoverError(lo.ORIGIN_SKIPPED)


def test_the_target_must_be_empty() -> None:
    target = slot(2, MON, "dinner", RECIPE, recipe_id=9)
    error = lo.check_target(origin(), target, leftover_days=2, slots=[])
    assert error == lo.LeftoverError(lo.TARGET_NOT_EMPTY)


def test_spare_servings_must_be_enough_for_the_people_of_the_target() -> None:
    meal = origin(servings=3, people=2)  # 1 spare
    error = lo.check_target(meal, slot(2, MON, "dinner", people=2), leftover_days=2, slots=[meal])
    assert error == lo.LeftoverError(lo.NOT_ENOUGH_LEFT, {"spare": 1, "people": 2})
    assert (
        lo.check_target(meal, slot(2, MON, "dinner", people=1), leftover_days=2, slots=[]) is None
    )


# --- first target ("Metti negli avanzi" in one tap) --------------------------------------


def test_first_target_is_the_first_empty_slot_after_the_meal() -> None:
    meal = origin(meal="lunch")
    slots = [
        meal,
        slot(2, MON, "dinner", RECIPE, recipe_id=3),
        slot(3, TUE, "lunch", FREE),
        slot(4, TUE, "dinner"),
    ]
    found = lo.first_target(meal, leftover_days=2, slots=slots, today=MON, default_people=1)
    assert found == MealKey(TUE, "dinner")


def test_first_target_skips_slots_before_today_and_where_people_do_not_fit() -> None:
    meal = origin(meal="dinner", servings=4, people=2)  # 2 spare
    slots = [meal, slot(2, TUE, "lunch"), slot(3, TUE, "dinner", people=3), slot(4, WED, "lunch")]
    found = lo.first_target(meal, leftover_days=2, slots=slots, today=WED, default_people=1)
    assert found == MealKey(WED, "lunch")
    found = lo.first_target(meal, leftover_days=2, slots=slots[:3], today=TUE, default_people=1)
    assert found == MealKey(TUE, "lunch")


def test_first_target_counts_a_meal_without_a_row_as_empty_with_the_household() -> None:
    sunday = MON + dt.timedelta(days=6)
    meal = origin(on=sunday, meal="dinner", servings=4, people=2)
    next_monday = sunday + dt.timedelta(days=1)
    for household, expected in ((2, MealKey(next_monday, "lunch")), (3, None)):
        found = lo.first_target(
            meal, leftover_days=2, slots=[meal], today=MON, default_people=household
        )
        assert found == expected


def test_first_target_is_none_without_spare_servings_or_free_slots() -> None:
    no_spare = origin(servings=2, people=2)
    found = lo.first_target(
        no_spare, leftover_days=2, slots=[no_spare], today=MON, default_people=1
    )
    assert found is None
    meal = origin()
    taken = [meal, slot(2, MON, "dinner", OUT)]
    assert lo.first_target(meal, leftover_days=0, slots=taken, today=MON, default_people=1) is None


# --- origin changed → flagged, never emptied --------------------------------------------


def issue(link: PlanSlot, source: PlanSlot | None, slots: Sequence[PlanSlot] = ()) -> str | None:
    return lo.leftover_issue(link, source, [link, *slots])


def test_a_leftover_with_its_origin_unchanged_has_no_issue() -> None:
    assert issue(leftover(2, MON, "dinner"), origin()) is None


def test_origin_with_another_recipe_flags_the_leftovers() -> None:
    assert issue(leftover(2, MON, "dinner"), origin(recipe_id=8)) == lo.ORIGIN_CHANGED


@pytest.mark.parametrize("kind", [EMPTY, FREE, OUT])
def test_origin_back_to_empty_free_or_out_flags_the_leftovers(kind: str) -> None:
    changed = origin(kind=kind, recipe_id=None)
    assert issue(leftover(2, MON, "dinner"), changed) == lo.ORIGIN_CHANGED


def test_origin_gone_flags_the_leftovers() -> None:
    assert issue(leftover(2, MON, "dinner", leftover_of=None), None) == lo.ORIGIN_CHANGED


def test_origin_skipped_flags_the_leftovers() -> None:
    assert issue(leftover(2, MON, "dinner"), origin(skipped=True)) == lo.ORIGIN_SKIPPED


def test_origin_with_fewer_servings_flags_only_the_leftovers_that_no_longer_fit() -> None:
    first = leftover(2, MON, "dinner", people=1)
    second = leftover(3, TUE, "lunch", people=1)
    meal = origin(servings=3, people=2)  # 1 spare: only the first fits
    assert issue(first, meal, [second]) is None
    assert issue(second, meal, [first]) == lo.NOT_ENOUGH_LEFT


def test_leftover_issue_is_none_for_other_slots() -> None:
    assert lo.leftover_issue(origin(), None, []) is None


@given(
    servings=st.integers(1, 12),
    people=st.integers(1, 12),
    takers=st.lists(st.integers(1, 4), max_size=4),
)
def test_flagged_leftovers_are_exactly_those_beyond_the_spare_servings(
    servings: int, people: int, takers: list[int]
) -> None:
    meal = origin(servings=servings, people=people)
    days = [MON + dt.timedelta(days=n) for n in range(len(takers))]
    links = [
        leftover(10 + n, d, "dinner", people=p)
        for n, (d, p) in enumerate(zip(days, takers, strict=True))
    ]
    budget = servings - people
    for n, link in enumerate(links):
        fits = sum(takers[: n + 1]) <= budget
        assert (lo.leftover_issue(link, meal, links) is None) == fits
    assert lo.spare_servings(meal, links) == max(budget - sum(takers), 0)
