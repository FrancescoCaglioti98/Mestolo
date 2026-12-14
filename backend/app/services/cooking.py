"""Cooking mode on the database (T52, PIANO.md §4.10): thin layer.

- ``plan_meal``: the meal of today's plan a "Cucina ora" of a recipe belongs to
  (``app.domain.cooking.plan_meal_for``), so the cooking mode shows its servings.
- ``finish``: the end of a cooking. A meal of the plan gets ``cooked_at`` (and the
  servings cooked, D13); a cooking outside the plan becomes a ``cooking_session`` row
  with the servings cooked and the recipe's dose of that moment (D11). Nothing is
  written before the end: leaving the cooking mode earlier changes nothing.
- The final card of a cooking outside the plan (the same card as the home's, with the
  rules of ``app.domain.cards``): verdict (a ``rating`` without slot), details, fresh
  products finished, ✕. The card of a meal of the plan is the one of ``services.cards``.

The pantry reads the sessions by itself (``services.pantry._cooking_meals``); the
statistics of the recipe too (``services.recipes.meals_by_recipe``). API:
``app.api.cooking``; contract in ``docs/API.md`` ("Modalità cottura (T52)").
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlmodel import Session, select

from app.domain import cards as card_rules
from app.domain import cooking as rules
from app.domain import pantry_uses as uses_domain
from app.models.cooking import CookingSession
from app.models.plan import MealSlot
from app.models.recipes import Rating, Recipe
from app.services import cards as cards_service
from app.services import cooking_state
from app.services import pantry as pantry_service
from app.services.cards import DETAIL_FIELDS, CardError, FreshChip
from app.services.catalog import get_catalog
from app.services.recipe_lines import recipe_dose
from app.services.recipes import load_recipe


class CookingError(Exception):
    """An error of the cooking mode for the API: HTTP status, code and params."""

    def __init__(self, code: str, params: Mapping[str, object], *, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.params = dict(params)
        self.status = status


def _plan_meal(slot: MealSlot) -> rules.PlanMeal:
    assert slot.id is not None
    return rules.PlanMeal(
        slot_id=slot.id,
        on=slot.date,
        meal=slot.meal,
        kind=slot.kind,
        recipe_id=slot.recipe_id,
        skipped=slot.skipped,
        cooked=slot.cooked_at is not None,
    )


def plan_meal(session: Session, today: dt.date, recipe_id: int) -> MealSlot | None:
    """The slot of today's plan a cooking of ``recipe_id`` belongs to, if any."""
    slots = session.exec(
        select(MealSlot).where(MealSlot.date == today, MealSlot.recipe_id == recipe_id)
    ).all()
    found = rules.plan_meal_for((_plan_meal(slot) for slot in slots), recipe_id, today)
    if found is None:
        return None
    return next(slot for slot in slots if slot.id == found.slot_id)


@dataclass(frozen=True, slots=True)
class Finished:
    """The end of a cooking: the meal of the plan, or the session outside the plan."""

    slot: MealSlot | None = None
    cooking: CookingSession | None = None


def _recipe(session: Session, recipe_id: int) -> Recipe:
    recipe = load_recipe(session, recipe_id)
    if recipe is None:
        raise CookingError("recipe_not_found", {"id": recipe_id}, status=404)
    return recipe


def finish(
    session: Session, today: dt.date, recipe_id: int, servings: int, slot_id: int | None
) -> Finished:
    """End the cooking of ``recipe_id`` for ``servings`` on ``today`` (commits)."""
    _recipe(session, recipe_id)
    at = pantry_service.event_time(today)
    if slot_id is not None:
        slot = session.get(MealSlot, slot_id)
        if slot is None:
            raise CookingError("slot_not_found", {"id": slot_id}, status=404)
        problem = rules.finish_problem(_plan_meal(slot), recipe_id, today)
        if problem is not None:
            status = 409 if problem == "cooking_slot_changed" else 400
            raise CookingError(problem, {"slot_id": slot_id}, status=status)
        slot.skipped = False
        slot.servings = rules.slot_servings_after_cooking(slot.servings, servings)
        if slot.cooked_at is None:
            slot.cooked_at = at
        session.add(slot)
        session.commit()
        session.refresh(slot)
        return Finished(slot=slot)
    dose = recipe_dose(session, recipe_id)
    row = CookingSession(
        recipe_id=recipe_id,
        date=today,
        cooked_at=at,
        servings=servings,
        recipe_servings=dose.servings,
        lines=cooking_state.dose_lines(dose.lines),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return Finished(cooking=row)


# --- the final card of a cooking outside the plan ---------------------------------------


@dataclass(frozen=True, slots=True)
class SessionCardView:
    """The final card of a cooking outside the plan, ready for the API."""

    row: CookingSession
    recipe: Recipe
    meal: card_rules.CardMeal
    open: bool
    rating: Rating | None
    fresh: tuple[FreshChip, ...]

    @property
    def expires_on(self) -> dt.date:
        return card_rules.card_ends_on(self.meal)


def _not_found(session_id: int) -> CardError:
    return CardError("card_not_found", {"session_id": session_id}, status=404)


def read_card(session: Session, today: dt.date, session_id: int) -> SessionCardView:
    """The final card of the session (open or not); 404 if it is not there on ``today``."""
    row = session.get(CookingSession, session_id)
    if row is None or row.date > today:
        raise _not_found(session_id)
    recipe = session.get(Recipe, row.recipe_id)
    if recipe is None:
        raise _not_found(session_id)
    meal = cooking_state.card_meal(row)
    planned = cooking_state.planned_meal(session, row)
    uses = uses_domain.uses_by_meal([planned], today, get_catalog())
    keys = sorted(uses.get(planned.slot_id, {}))
    states = pantry_service.pantry_states(session, today)
    finished = cards_service.finished_events(session, today, keys)
    rating = None if row.rating_id is None else session.get(Rating, row.rating_id)
    return SessionCardView(
        row=row,
        recipe=recipe,
        meal=meal,
        open=card_rules.is_open(meal, today),
        rating=rating,
        fresh=cards_service.fresh_chips(keys, meal, states, finished),
    )


def _open_card(session: Session, today: dt.date, session_id: int) -> SessionCardView:
    view = read_card(session, today, session_id)
    if not view.open:
        raise CardError("card_closed", {"session_id": session_id}, status=409)
    return view


def set_verdict(session: Session, today: dt.date, session_id: int, verdict: str) -> SessionCardView:
    """👍 / 👎: a rating without slot (it always counts in the statistics). No pantry event."""
    view = _open_card(session, today, session_id)
    row = view.row
    rating = view.rating
    if rating is None:
        rating = Rating(recipe_id=row.recipe_id, slot_id=None, date=row.date, verdict=verdict)
        session.add(rating)
        session.flush()
        row.rating_id = rating.id
        session.add(row)
    else:
        rating.verdict = verdict
        session.add(rating)
    session.commit()
    return read_card(session, today, session_id)


def set_details(
    session: Session, today: dt.date, session_id: int, changes: Mapping[str, Any]
) -> SessionCardView:
    """The optional details after the verdict."""
    view = _open_card(session, today, session_id)
    if view.rating is None:
        raise CardError("card_not_answered", {"session_id": session_id}, status=409)
    for name, value in changes.items():
        if name in DETAIL_FIELDS:
            setattr(view.rating, name, value)
    session.add(view.rating)
    session.commit()
    return read_card(session, today, session_id)


def finish_fresh(session: Session, today: dt.date, session_id: int, key: str) -> SessionCardView:
    """A chip tapped: the product is finished (explicit answer, ``source="card"``)."""
    view = _open_card(session, today, session_id)
    if not any(chip.item_key == key and not chip.finished for chip in view.fresh):
        raise CardError("card_fresh_not_on_card", {"key": key})
    pantry_service.record_event(session, today, key, "fresh_finished", source="card")
    return read_card(session, today, session_id)


def undo_fresh(session: Session, today: dt.date, session_id: int, key: str) -> SessionCardView:
    """The tap undone: the product is back as it was before (FIX-14)."""
    view = _open_card(session, today, session_id)
    if not any(chip.item_key == key and chip.finished for chip in view.fresh):
        raise CardError("card_fresh_not_finished", {"key": key})
    cards_service.undo_card_finished(session, key, view.meal.on, today)
    return read_card(session, today, session_id)


def dismiss(session: Session, today: dt.date, session_id: int) -> None:
    """The ✕ of the final card (idempotent; the first closing day is kept)."""
    view = read_card(session, today, session_id)
    if view.row.dismissed_at is None:
        view.row.dismissed_at = pantry_service.event_time(today)
        session.add(view.row)
    session.commit()
