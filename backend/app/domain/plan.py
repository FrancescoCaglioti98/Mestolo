"""Weekly plan rules (PIANO.md §3 "Piano", §4.5, T20): weeks, meals, "saltato", copy.

Pure functions, no I/O: the plan service (``app.services.plan``) reads the slots and
passes them here as ``PlanSlot`` values. "Today" is always the client's.

- A week runs Monday to Sunday; every day has a lunch and a dinner (``MEALS``), in
  this order: 14 slots per week, always present (the service creates them).
- ``can_skip``: "saltato" can be set only on a meal with a recipe of today or of the
  ``SKIP_WINDOW_DAYS`` days before; removing it is always allowed.
- ``upcoming_keys``: the next ``UPCOMING_MEALS`` meals from today ("Aggiungi al piano").
- ``past_weeks`` / ``repeat_week``: "Ripeti una settimana passata".
- ``clean_guest_names`` / ``guest_name_suggestions``: the optional names of the guests.

The "done" state of a meal is ``app.domain.recipes.is_done`` (the same rule for the
plan, the statistics, the pantry and the cards); the leftovers are in
``app.domain.leftovers``.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from app.domain.catalog import normalize

#: Meals of a day, in their order (``Meal`` of ``app.models.enums``).
LUNCH: Final = "lunch"
DINNER: Final = "dinner"
MEALS: Final[tuple[str, ...]] = (LUNCH, DINNER)

#: Slot kinds (``SlotKind`` of ``app.models.enums``).
EMPTY: Final = "empty"
RECIPE: Final = "recipe"
LEFTOVER: Final = "leftover"
FREE: Final = "free"
OUT: Final = "out"

#: Days in a week (Monday to Sunday).
WEEK_DAYS: Final = 7
#: "Saltato" can be set on the meals of today and of this many days before (§4.5).
SKIP_WINDOW_DAYS: Final = 7
#: "Aggiungi al piano" offers this many meals from today (§4.5).
UPCOMING_MEALS: Final = 14
#: "Ripeti una settimana passata" offers this many weeks before the current one (§4.5).
PAST_WEEKS: Final = 8
#: Guest names: at most this many per meal, each at most this many characters.
MAX_GUEST_NAMES: Final = 20
MAX_GUEST_NAME_LENGTH: Final = 40


@dataclass(frozen=True, slots=True)
class MealKey:
    """A meal of the plan: a day and lunch or dinner. Sorts in plan order."""

    on: dt.date
    meal: str

    def order(self) -> tuple[dt.date, int]:
        return (self.on, MEALS.index(self.meal))


@dataclass(frozen=True, slots=True)
class PlanSlot:
    """What the rules need of a plan slot (``meal_slot``)."""

    id: int
    on: dt.date
    meal: str
    kind: str
    recipe_id: int | None = None
    leftover_of: int | None = None  # ``leftover_of_slot_id``
    people: int = 1
    servings: int = 1
    skipped: bool = False

    @property
    def key(self) -> MealKey:
        return MealKey(self.on, self.meal)


def slot_order(slot: PlanSlot) -> tuple[dt.date, int]:
    """Plan order of a slot: by date, lunch before dinner."""
    return slot.key.order()


# --- weeks ---------------------------------------------------------------------------


def week_start(day: dt.date) -> dt.date:
    """The Monday of the week of ``day``."""
    return day - dt.timedelta(days=day.weekday())


def is_week_start(day: dt.date) -> bool:
    return day.weekday() == 0


def meal_keys(start: dt.date, end: dt.date) -> list[MealKey]:
    """Every meal from ``start`` to ``end`` (both included), in plan order."""
    days = (end - start).days + 1
    return [
        MealKey(start + dt.timedelta(days=offset), meal)
        for offset in range(max(days, 0))
        for meal in MEALS
    ]


def week_keys(monday: dt.date) -> list[MealKey]:
    """The 14 meals of the week starting on ``monday``."""
    return meal_keys(monday, monday + dt.timedelta(days=WEEK_DAYS - 1))


def upcoming_keys(today: dt.date) -> list[MealKey]:
    """The next ``UPCOMING_MEALS`` meals, today's lunch included."""
    days = -(-UPCOMING_MEALS // len(MEALS))
    return meal_keys(today, today + dt.timedelta(days=days - 1))[:UPCOMING_MEALS]


def past_weeks(today: dt.date) -> list[dt.date]:
    """The Mondays of the ``PAST_WEEKS`` weeks before the week of ``today``, latest first."""
    current = week_start(today)
    return [current - dt.timedelta(weeks=n) for n in range(1, PAST_WEEKS + 1)]


# --- "saltato" -----------------------------------------------------------------------


def skip_window(today: dt.date) -> tuple[dt.date, dt.date]:
    """First and last day (both included) whose meals can be marked "saltato"."""
    return today - dt.timedelta(days=SKIP_WINDOW_DAYS), today


def can_skip(kind: str, on: dt.date, today: dt.date) -> bool:
    """True when a meal can be marked "saltato" now: a recipe meal of the window."""
    first, last = skip_window(today)
    return kind == RECIPE and first <= on <= last


# --- guests --------------------------------------------------------------------------


def clean_guest_names(names: Iterable[str]) -> tuple[str, ...]:
    """Guest names as stored: trimmed, single spaces, no empties, no duplicates.

    Duplicates ignore case and accents; the first spelling and the order are kept.
    Limits (``MAX_GUEST_NAMES``, ``MAX_GUEST_NAME_LENGTH``) are checked by the API.
    """
    seen: set[str] = set()
    cleaned: list[str] = []
    for name in names:
        value = " ".join(name.split())
        key = normalize(value)
        if value and key not in seen:
            seen.add(key)
            cleaned.append(value)
    return tuple(cleaned)


def guest_name_suggestions(meals: Iterable[Sequence[str]]) -> tuple[str, ...]:
    """Every guest name used, the most used first, then alphabetically.

    Spellings that differ only by case or accents count as one name (the most recent
    spelling of ``meals``, given in plan order, is shown).
    """
    counts: dict[str, int] = {}
    shown: dict[str, str] = {}
    for names in meals:
        for name in clean_guest_names(names):
            key = normalize(name)
            counts[key] = counts.get(key, 0) + 1
            shown[key] = name
    return tuple(shown[key] for key in sorted(counts, key=lambda key: (-counts[key], key)))


# --- "Ripeti una settimana passata" --------------------------------------------------


@dataclass(frozen=True, slots=True)
class CopiedMeal:
    """A slot of the target week filled by ``repeat_week``.

    ``kind`` is ``recipe`` or ``leftover``; for a leftover, ``leftover_of`` is the id of
    the **target** slot that received the copy of its origin.
    """

    target_slot_id: int
    kind: str
    recipe_id: int
    people: int
    servings: int
    leftover_of: int | None = None


def _by_weekday(slots: Iterable[PlanSlot], monday: dt.date) -> dict[tuple[int, str], PlanSlot]:
    return {
        ((slot.on - monday).days, slot.meal): slot
        for slot in slots
        if 0 <= (slot.on - monday).days < WEEK_DAYS
    }


def repeat_week(
    source: Sequence[PlanSlot],
    target: Sequence[PlanSlot],
    *,
    source_week: dt.date,
    target_week: dt.date,
    today: dt.date,
    is_assignable: Callable[[int], bool],
) -> list[CopiedMeal]:
    """Copy the meals with a recipe of ``source_week`` into the empty slots of ``target_week``.

    Same weekday and meal; people and servings are copied. Only **empty** target slots
    from ``today`` on are filled (a past slot would count as done). ``is_assignable``
    says whether a recipe can still be planned (a deleted one cannot). A leftover is
    copied only when its origin (in the source week) is copied too and its own target
    slot is empty; it is linked to the copy of the origin. A leftover whose recipe is no
    longer the origin's (``leftover_issue`` ``origin_changed``) is not copied.
    """
    sources = _by_weekday(source, source_week)
    targets = _by_weekday(target, target_week)

    def free_target(position: tuple[int, str]) -> PlanSlot | None:
        slot = targets.get(position)
        if slot is None or slot.kind != EMPTY or slot.on < today:
            return None
        return slot

    copies: list[CopiedMeal] = []
    copied_origin: dict[int, int] = {}  # source slot id → target slot id
    for position, slot in sorted(sources.items(), key=lambda item: slot_order(item[1])):
        if slot.kind != RECIPE or slot.recipe_id is None or not is_assignable(slot.recipe_id):
            continue
        destination = free_target(position)
        if destination is None:
            continue
        copied_origin[slot.id] = destination.id
        copies.append(
            CopiedMeal(
                target_slot_id=destination.id,
                kind=RECIPE,
                recipe_id=slot.recipe_id,
                people=slot.people,
                servings=slot.servings,
            )
        )
    by_id = {slot.id: slot for slot in sources.values()}
    for position, slot in sorted(sources.items(), key=lambda item: slot_order(item[1])):
        if slot.kind != LEFTOVER or slot.leftover_of not in copied_origin:
            continue
        origin = by_id[slot.leftover_of]
        destination = free_target(position)
        if destination is None or slot.recipe_id != origin.recipe_id:
            continue
        assert origin.recipe_id is not None
        copies.append(
            CopiedMeal(
                target_slot_id=destination.id,
                kind=LEFTOVER,
                recipe_id=origin.recipe_id,
                people=slot.people,
                servings=slot.servings,
                leftover_of=copied_origin[slot.leftover_of],
            )
        )
    return copies
