"""Leftovers of the plan (PIANO.md §4.5, LEZIONI.md §6.4, T20).

Pure functions, no I/O. A leftover slot (``kind = leftover``) stores the recipe of its
origin at the time it was linked (``recipe_id``) and the origin slot
(``leftover_of``). Every rule is derived from the slots, nothing else is stored:

- **spare servings** of a meal = servings - people - the people of the leftover slots
  already linked to it (never below 0);
- leftovers come only from an **earlier meal with a recipe** (not skipped), never from
  a leftover (**no chains**), within the recipe's ``leftover_days`` (the dinner of the
  same day is 0 days), and only if the spare servings are enough for the people of the
  target slot;
- "Metti negli avanzi" picks the **first empty slot** after the origin (not before
  today) within the days where they fit (``first_target``), or a chosen one
  (``check_target``);
- when the origin **changes recipe, becomes empty/free/out, is skipped** or no longer
  has enough servings, the linked leftovers are **flagged** (``leftover_issue``), never
  emptied in silence: the user decides.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Final

from app.domain.plan import EMPTY, LEFTOVER, RECIPE, MealKey, PlanSlot, meal_keys, slot_order

#: ``leftover_issue`` codes (the UI translates them).
ORIGIN_CHANGED: Final = "origin_changed"
ORIGIN_SKIPPED: Final = "origin_skipped"
NOT_ENOUGH_LEFT: Final = "not_enough_servings"

#: ``check_target`` error codes (the API returns them with their params).
LEFTOVERS_NEED_RECIPE: Final = "leftovers_need_recipe"
NO_LEFTOVERS_OF_LEFTOVERS: Final = "no_leftovers_of_leftovers"
TARGET_NOT_EMPTY: Final = "target_not_empty"
TARGET_OUT_OF_RANGE: Final = "target_out_of_range"
NO_SLOT_FOR_LEFTOVERS: Final = "no_slot_for_leftovers"


@dataclass(frozen=True, slots=True)
class LeftoverError:
    """Why leftovers cannot go where asked: a code and its params."""

    code: str
    params: Mapping[str, int | str | dt.date] = field(default_factory=dict)


def until(origin_on: dt.date, leftover_days: int) -> dt.date:
    """Last day (included) on which the leftovers of a meal of ``origin_on`` can be eaten."""
    return origin_on + dt.timedelta(days=max(leftover_days, 0))


def linked_leftovers(origin: PlanSlot, slots: Iterable[PlanSlot]) -> list[PlanSlot]:
    """The leftover slots linked to ``origin``, in plan order."""
    linked = (s for s in slots if s.kind == LEFTOVER and s.leftover_of == origin.id)
    return sorted(linked, key=slot_order)


def spare_servings(origin: PlanSlot, slots: Iterable[PlanSlot]) -> int:
    """Servings left over by ``origin`` and not yet given to a leftover slot (≥ 0)."""
    used = sum(s.people for s in linked_leftovers(origin, slots))
    return max(origin.servings - origin.people - used, 0)


def leftover_issue(
    leftover: PlanSlot, origin: PlanSlot | None, slots: Iterable[PlanSlot]
) -> str | None:
    """The problem of a leftover slot whose origin changed, or ``None`` when it is fine.

    ``origin`` is the slot of ``leftover.leftover_of`` (``None`` if it no longer exists);
    ``slots`` must contain every leftover slot linked to the same origin.
    """
    if leftover.kind != LEFTOVER:
        return None
    if (
        origin is None
        or origin.kind != RECIPE
        or origin.recipe_id is None
        or origin.recipe_id != leftover.recipe_id
    ):
        return ORIGIN_CHANGED
    if origin.skipped:
        return ORIGIN_SKIPPED
    available = origin.servings - origin.people
    for linked in linked_leftovers(origin, slots):
        available -= linked.people
        if linked.id == leftover.id:
            return NOT_ENOUGH_LEFT if available < 0 else None
    return None


def origin_error(origin: PlanSlot) -> LeftoverError | None:
    """Why ``origin`` cannot give leftovers at all (no recipe, a leftover, skipped)."""
    if origin.kind == LEFTOVER:
        return LeftoverError(NO_LEFTOVERS_OF_LEFTOVERS)
    if origin.kind != RECIPE or origin.recipe_id is None:
        return LeftoverError(LEFTOVERS_NEED_RECIPE, {"kind": origin.kind})
    if origin.skipped:
        return LeftoverError(ORIGIN_SKIPPED)
    return None


def check_target(
    origin: PlanSlot, target: PlanSlot, *, leftover_days: int, slots: Iterable[PlanSlot]
) -> LeftoverError | None:
    """Whether the leftovers of ``origin`` can go to ``target``; ``None`` when they can.

    ``slots`` must contain the leftover slots already linked to ``origin``.
    """
    error = origin_error(origin)
    if error is not None:
        return error
    if target.kind != EMPTY:
        return LeftoverError(TARGET_NOT_EMPTY)
    last = until(origin.on, leftover_days)
    if slot_order(target) <= slot_order(origin) or target.on > last:
        return LeftoverError(TARGET_OUT_OF_RANGE, {"until": last})
    spare = spare_servings(origin, slots)
    if spare < target.people:
        return LeftoverError(NOT_ENOUGH_LEFT, {"spare": spare, "people": target.people})
    return None


def first_target(
    origin: PlanSlot,
    *,
    leftover_days: int,
    slots: Iterable[PlanSlot],
    today: dt.date,
    default_people: int,
) -> MealKey | None:
    """Where "Metti negli avanzi" puts the leftovers of ``origin`` with one tap.

    The first **empty** slot after ``origin``, not before ``today``, within
    ``leftover_days``, whose people fit in the spare servings. A meal with no row
    yet (a week never read) counts as empty with ``default_people`` (the household
    size). ``None`` when leftovers are not possible or no slot fits.
    """
    if origin_error(origin) is not None:
        return None
    all_slots = list(slots)
    spare = spare_servings(origin, all_slots)
    by_key = {s.key: s for s in all_slots}
    for key in meal_keys(origin.on, until(origin.on, leftover_days)):
        if key.order() <= slot_order(origin) or key.on < today:
            continue
        slot = by_key.get(key)
        kind, people = (EMPTY, default_people) if slot is None else (slot.kind, slot.people)
        if kind == EMPTY and people <= spare:
            return key
    return None
