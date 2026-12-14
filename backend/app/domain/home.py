"""Home "Oggi" (T51, PIANO.md §4.9): what the home shows. Pure functions, no I/O.

The home is short and asks nothing mandatory. Its five sections, in this order, each
hidden when empty:

1. **Cosa si cucina oggi** (``today_meals``): the lunch and the dinner of ``today``
   with a recipe (or leftovers), not skipped and not cooked yet; "Cucina ora" only on a
   recipe meal whose recipe is still in the recipe book.
2. **Card dei pasti appena fatti**: ``app.domain.cards`` (T50), not repeated here.
3. **Domande urgenti** (``home_questions``): ``pantry.urgent_questions`` (rule 12) on
   the products the pantry knows, with the need of today's and tomorrow's meals, and
   at most ``MAX_URGENT`` **a day**: the questions already answered today use up the
   room, so answering one never brings a third one (docs/DECISIONI.md, T51).
4. **In scadenza** (``expiring``): the products with an expiry date from ``today`` to
   ``today + EXPIRY_SOON_DAYS`` (D4), the same ones that are automatic ingredients to
   use for Proponimi (``wishes.to_use``, reason ``expiring_soon``); ``proposal_week``
   is the plan week that "Proponimi qualcosa che li usa" opens (nothing is written).
5. **Scorte** (``stock_row``): every stock product, the one bought longest ago first,
   with ``in_list`` when the shopping list already buys it.

``today`` is always the client's.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final, Literal

from app.domain.pantry import (
    MAX_URGENT,
    PantryState,
    Product,
    UrgentQuestion,
    needs_check,
    urgent_questions,
)
from app.domain.shopping import week_bounds
from app.domain.wishes import to_use, week_in_reach

RECIPE: Final = "recipe"
LEFTOVER: Final = "leftover"
EMPTY: Final = "empty"
#: Plan order of the meals of a day.
MEAL_ORDER: Final = ("lunch", "dinner")

TodayMealKind = Literal["recipe", "leftover"]


@dataclass(frozen=True, slots=True)
class HomeSlot:
    """A plan slot as the home reads it."""

    slot_id: int
    on: date
    meal: str
    kind: str
    recipe_id: int | None = None
    recipe_deleted: bool = False
    skipped: bool = False
    cooked: bool = False


@dataclass(frozen=True, slots=True)
class TodayMeal:
    """A meal of "Cosa si cucina oggi"."""

    slot_id: int
    meal: str
    kind: TodayMealKind
    recipe_id: int
    #: "Cucina ora" is offered (a recipe meal whose recipe is not deleted).
    can_cook: bool


@dataclass(frozen=True, slots=True)
class Expiring:
    """A product of "In scadenza"."""

    item_key: str
    expires_on: date


@dataclass(frozen=True, slots=True)
class StockLine:
    """A stock product of the "Scorte" row."""

    item_key: str
    last_purchase_on: date | None
    #: The shopping list already buys it ("sta finendo", finished, "da comprare").
    in_list: bool


def _meal_rank(meal: str) -> int:
    return MEAL_ORDER.index(meal) if meal in MEAL_ORDER else len(MEAL_ORDER)


def today_meals(slots: Iterable[HomeSlot], today: date) -> tuple[TodayMeal, ...]:
    """Section 1: what is cooked today, lunch before dinner.

    Only ``today``'s recipe and leftover meals that are not skipped and not cooked yet
    (a cooked meal has its card, section 2); empty, free and "out" slots are not shown.
    """
    found: list[TodayMeal] = []
    for slot in sorted(slots, key=lambda s: _meal_rank(s.meal)):
        if slot.on != today or slot.recipe_id is None or slot.skipped or slot.cooked:
            continue
        if slot.kind == RECIPE:
            kind: TodayMealKind = "recipe"
        elif slot.kind == LEFTOVER:
            kind = "leftover"
        else:
            continue
        can_cook = kind == "recipe" and not slot.recipe_deleted
        found.append(TodayMeal(slot.slot_id, slot.meal, kind, slot.recipe_id, can_cook))
    return tuple(found)


def home_questions(
    states: Mapping[str, PantryState],
    needs_next_day: Mapping[str, float | None],
    today: date,
) -> tuple[UrgentQuestion, ...]:
    """Section 3: the urgent questions (rule 12), never more than ``MAX_URGENT`` a day.

    ``states`` are the products the pantry knows (at least one event up to ``today``);
    ``needs_next_day`` the need of today's and tomorrow's meals. Every question answered
    today (an event with source ``question``) takes one of the ``MAX_URGENT`` places.
    """
    answered = sum(1 for state in states.values() if state.last_question_on == today)
    room = max(0, MAX_URGENT - answered)
    stock = {key: state for key, state in states.items() if state.is_stock}
    return urgent_questions(states, needs_next_day, stock, today)[:room]


def expiring(products: Iterable[tuple[Product, PantryState]], today: date) -> tuple[Expiring, ...]:
    """Section 4: the products expiring from ``today`` to ``today + EXPIRY_SOON_DAYS``,
    the soonest first (an expired, finished or "da comprare" product is not shown)."""
    found = [
        Expiring(product.item_key, item.until)
        for product, state in products
        if (item := to_use(product, state, today)) is not None and item.reason == "expiring_soon"
    ]
    return tuple(sorted(found, key=lambda item: (item.expires_on, item.item_key)))


def proposal_week(slots: Iterable[HomeSlot], today: date) -> date:
    """The Monday of the plan week that "Proponimi qualcosa che li usa" opens.

    The week of ``today`` if it still has an empty meal from ``today`` on (a slot that
    does not exist yet is empty), or if the next week is out of reach of the expiry
    window (``wishes.week_in_reach``: its ingredients to use would be empty); otherwise
    the next week (Proponimi fills only empty meals from today on).
    """
    monday, sunday = week_bounds(today)
    following = monday + timedelta(days=7)
    taken = {
        (slot.on, slot.meal) for slot in slots if slot.kind != EMPTY and today <= slot.on <= sunday
    }
    days = ((sunday - today).days + 1) if today <= sunday else 0
    room = any(
        (today + timedelta(days=n), meal) not in taken for n in range(days) for meal in MEAL_ORDER
    )
    if room or not week_in_reach(following, today):
        return monday
    return following


def stock_row(
    states: Mapping[str, PantryState], needs: Mapping[str, float | None]
) -> tuple[StockLine, ...]:
    """Section 5: every stock product, the one bought longest ago first (never bought
    first of all), then by key. ``needs`` is the need until Sunday (``needs_check``)."""
    lines = [
        StockLine(key, state.last_purchase_on, needs_check(state, needs.get(key, 0.0)) == "buy")
        for key, state in states.items()
        if state.is_stock
    ]
    return tuple(
        sorted(
            lines,
            key=lambda line: (
                line.last_purchase_on is not None,
                line.last_purchase_on or date.min,
                line.item_key,
            ),
        )
    )
