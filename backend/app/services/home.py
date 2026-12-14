"""Home "Oggi" on the database (T51, PIANO.md §4.9): reads, never writes.

Thin layer: it reads today's plan slots, the pantry (``services.pantry.read_pantry``: the
products with at least one event up to ``today``, with their estimate) and the meals of
the list's horizon, then asks ``app.domain.home`` what to show. **No rule lives here.**
The meal cards (section 2) are T50's own route (``GET /api/cards``). The API is
``app.api.home``; the contract is in ``docs/API.md`` ("Home Oggi").
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlmodel import Session

from app.domain import home as domain
from app.domain import pantry_uses
from app.domain.catalog import Ingredient
from app.domain.pantry import UrgentQuestion
from app.domain.shopping import week_bounds
from app.models.plan import MealSlot
from app.models.recipes import Recipe
from app.services import pantry as pantry_service
from app.services.catalog import get_catalog
from app.services.plan import slots_between


@dataclass(frozen=True, slots=True)
class Names:
    """The names of a product: the catalog's, or its key for a text product."""

    name_it: str
    name_en: str

    @classmethod
    def of(cls, key: str, ingredient: Ingredient | None) -> Names:
        if ingredient is None:
            return cls(key, key)
        return cls(ingredient.name_it, ingredient.name_en)


@dataclass(frozen=True, slots=True)
class MealView:
    meal: domain.TodayMeal
    recipe: Recipe


@dataclass(frozen=True, slots=True)
class HomeView:
    meals: list[MealView]
    questions: list[tuple[UrgentQuestion, Names]]
    expiring: list[tuple[domain.Expiring, Names]]
    proposal_week: dt.date
    stock: list[tuple[domain.StockLine, Names]]


def _home_slot(slot: MealSlot, recipe: Recipe | None) -> domain.HomeSlot:
    assert slot.id is not None
    return domain.HomeSlot(
        slot_id=slot.id,
        on=slot.date,
        meal=slot.meal,
        kind=slot.kind,
        recipe_id=None if recipe is None else recipe.id,
        recipe_deleted=recipe is not None and recipe.deleted_at is not None,
        skipped=slot.skipped,
        cooked=slot.cooked_at is not None,
    )


def _week_slots(session: Session, today: dt.date) -> list[tuple[MealSlot, Recipe | None]]:
    """The existing slots from ``today`` to Sunday (none is created: a GET writes nothing)."""
    sunday = week_bounds(today)[1]
    found: list[tuple[MealSlot, Recipe | None]] = []
    for slot in slots_between(session, today, sunday):
        recipe = session.get(Recipe, slot.recipe_id) if slot.recipe_id is not None else None
        found.append((slot, recipe))
    return found


def read_home(session: Session, today: dt.date) -> HomeView:
    """Everything the home shows on ``today`` except the meal cards."""
    catalog = get_catalog()
    week = _week_slots(session, today)
    slots = [_home_slot(slot, recipe) for slot, recipe in week]
    recipes = {slot.id: recipe for slot, recipe in week if recipe is not None}
    meals = [MealView(meal, recipes[meal.slot_id]) for meal in domain.today_meals(slots, today)]

    views = pantry_service.read_pantry(session, today)
    states = {view.row.item_key: view.state for view in views}
    names = {view.row.item_key: Names.of(view.row.item_key, view.ingredient) for view in views}

    sunday = week_bounds(today)[1]
    planned = pantry_service.planned_meals(
        session, today, max(sunday, today + dt.timedelta(days=1))
    )
    questions = domain.home_questions(
        states, pantry_uses.next_day_needs(planned, today, catalog), today
    )
    products = [(pantry_service.domain_product(view.row, catalog), view.state) for view in views]
    stock = domain.stock_row(states, pantry_uses.horizon_needs(planned, today, catalog))
    return HomeView(
        meals=meals,
        questions=[(question, names[question.item_key]) for question in questions],
        expiring=[(item, names[item.item_key]) for item in domain.expiring(products, today)],
        proposal_week=domain.proposal_week(slots, today),
        stock=[(line, names[line.item_key]) for line in stock],
    )
