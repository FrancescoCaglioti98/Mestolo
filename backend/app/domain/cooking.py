"""Cooking mode (T52, PIANO.md §4.10): the rules of the end of a cooking, pure, no I/O.

When the cooking mode reaches its end the meal is cooked:

- the meal of the plan the cooking belongs to gets ``cooked_at`` (it is "fatto" on the
  day itself, PIANO.md §3). The cooking belongs to a meal when the client says so
  (entering from a meal) or, entering from the recipe page, when the recipe is in the
  plan of ``today`` and that meal is not cooked yet (``plan_meal_for``: "se la ricetta
  non era nel piano si registra un uso fuori piano", PIANO.md §4.10);
- otherwise the cooking is **outside the plan**: a ``cooking_session`` row with the
  servings actually cooked and the recipe's dose of that moment (D11: a meal counts
  with the recipe as it was when it was cooked), a use for the pantry
  (``source="cooking"``) and a cooking in the recipe's statistics.

``COOKED_PORTIONS_RULE`` (D13): what the servings chosen in the cooking mode do to the
meal of the plan. "today" is always the client's (an argument).
"""

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Literal

from app.domain.recipes import RECIPE_KIND

#: D13 (PIANO.md §0): the servings cooked in the cooking mode, for a meal of the plan.
#: ``keep``: display only, the meal keeps its servings; ``cooked``: the servings cooked
#: become the meal's (the pantry counts what was cooked); ``if_more``: only when more.
CookedPortionsRule = Literal["keep", "cooked", "if_more"]
COOKED_PORTIONS_RULE: Final[CookedPortionsRule] = "cooked"

#: Order of the meals of a day (the first meal not cooked yet is the one being cooked).
MEAL_ORDER: Final = ("lunch", "dinner")


@dataclass(frozen=True, slots=True)
class PlanMeal:
    """What the rules need of a plan slot (``meal_slot``)."""

    slot_id: int
    on: dt.date
    meal: str
    kind: str
    recipe_id: int | None
    skipped: bool
    cooked: bool


def slot_servings_after_cooking(
    planned: int, cooked: int, rule: CookedPortionsRule = COOKED_PORTIONS_RULE
) -> int:
    """The servings of a meal of the plan after it was cooked for ``cooked`` servings (D13)."""
    if rule == "cooked":
        return cooked
    if rule == "if_more":
        return max(planned, cooked)
    return planned


def plan_meal_for(meals: Iterable[PlanMeal], recipe_id: int, today: dt.date) -> PlanMeal | None:
    """The meal of the plan a "Cucina ora" of ``recipe_id`` belongs to, if any.

    A meal of ``today`` with that recipe, not skipped and not cooked yet; lunch before
    dinner. ``None``: the recipe is not in today's plan, the cooking is outside the plan.
    """
    found = [
        meal
        for meal in meals
        if meal.on == today
        and meal.kind == RECIPE_KIND
        and meal.recipe_id == recipe_id
        and not meal.skipped
        and not meal.cooked
    ]
    found.sort(key=lambda m: MEAL_ORDER.index(m.meal) if m.meal in MEAL_ORDER else len(MEAL_ORDER))
    return found[0] if found else None


#: Why a meal of the plan cannot be ended by a cooking of a recipe (error codes).
FinishProblem = Literal["cooking_slot_changed", "cooking_slot_in_future"]


def finish_problem(meal: PlanMeal, recipe_id: int, today: dt.date) -> FinishProblem | None:
    """Whether the cooking of ``recipe_id`` can end the meal ``meal`` on ``today``.

    ``cooking_slot_changed``: the meal no longer has that recipe (changed meanwhile);
    ``cooking_slot_in_future``: a meal of a later day (it would count as done before its
    day; cooking it today is a cooking outside the plan). A skipped meal can be cooked:
    cooking it is an explicit answer, it is no longer skipped.
    """
    if meal.kind != RECIPE_KIND or meal.recipe_id != recipe_id:
        return "cooking_slot_changed"
    if meal.on > today:
        return "cooking_slot_in_future"
    return None
