"""Meal cards and ratings on the database (T50, PIANO.md §4.9): thin layer.

Reads the plan slots, their ``meal_card``/``rating`` rows and the pantry estimate, and
applies the pure rules of ``app.domain.cards``. Writes: the verdict and the details
(``rating``), the ✕ (``meal_card.dismissed_at``) and the fresh products finished from a
card (a ``fresh_finished`` pantry event with ``source="card"``, through
``services.pantry.record_event``). The effect of an ignored card on the pantry is
applied by ``services.pantry`` itself. API: ``app.api.cards``; contract in
``docs/API.md`` ("Card dei pasti e valutazioni").
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from sqlmodel import Session, col, select

from app.domain import cards as rules
from app.domain.catalog import normalize
from app.domain.pantry import Event, EventSource, EventType, PantryState
from app.models.enums import Meal, SlotKind
from app.models.pantry import PantryEvent
from app.models.plan import MealCard, MealSlot
from app.models.recipes import Rating, Recipe
from app.services import pantry as pantry_service
from app.services.card_state import card_meal, card_rows, local_day, slot_ratings
from app.services.catalog import get_catalog

_FINISHED: tuple[str, ...] = ("finished", "fresh_finished")
#: Details of a rating that ``set_details`` may change.
DETAIL_FIELDS: tuple[str, ...] = ("stars", "effort", "notes", "make_again")


class CardError(Exception):
    """An error of the cards for the API: HTTP status, code and params."""

    def __init__(self, code: str, params: Mapping[str, object], *, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.params = dict(params)
        self.status = status


def _not_found(slot_id: int) -> CardError:
    return CardError("card_not_found", {"slot_id": slot_id}, status=404)


@dataclass(frozen=True, slots=True)
class FreshChip:
    item_key: str
    name_it: str
    name_en: str
    finished: bool


@dataclass(frozen=True, slots=True)
class CardView:
    """A card ready for the API."""

    slot: MealSlot
    recipe: Recipe
    meal: rules.CardMeal
    open: bool
    rating: Rating | None
    fresh: tuple[FreshChip, ...]

    @property
    def expires_on(self) -> dt.date:
        return rules.card_ends_on(self.meal)


# --- reading ---------------------------------------------------------------------------


def _meal(session: Session, slot: MealSlot) -> rules.CardMeal:
    assert slot.id is not None
    return card_meal(
        slot.id,
        slot.date,
        slot.kind,
        slot.skipped,
        slot.cooked_at is not None,
        slot.recipe_id,
        card_rows(session, [slot.id]).get(slot.id),
        slot_ratings(session, [slot.id]).get(slot.id),
    )


def finished_events(session: Session, today: dt.date, keys: Sequence[str]) -> dict[str, Event]:
    """The last "finished" answer (up to ``today``) of each product of ``keys``."""
    if not keys:
        return {}
    statement = (
        select(PantryEvent)
        .where(col(PantryEvent.item_key).in_(list(keys)), col(PantryEvent.type).in_(_FINISHED))
        .order_by(col(PantryEvent.at), col(PantryEvent.id))
    )
    found: dict[str, Event] = {}
    for row in session.exec(statement):
        on = local_day(row.at)
        if on <= today:
            found[row.item_key] = Event(
                cast(EventType, row.type), on, row.amount, cast(EventSource, row.source)
            )
    return found


def fresh_chips(
    keys: Sequence[str],
    meal: rules.CardMeal,
    states: Mapping[str, PantryState],
    finished: Mapping[str, Event],
) -> tuple[FreshChip, ...]:
    catalog = get_catalog()
    chips: list[FreshChip] = []
    for key in keys:
        state = states.get(key)
        if state is None:
            continue
        done = rules.finished_on_card(state, finished.get(key), meal.on)
        if not done and not rules.card_chip(state):
            continue
        ingredient = catalog.get(key)
        name_it = key if ingredient is None else ingredient.name_it
        name_en = key if ingredient is None else ingredient.name_en
        chips.append(FreshChip(key, name_it, name_en, done))
    return tuple(sorted(chips, key=lambda c: (normalize(c.name_it), c.item_key)))


def _views(session: Session, today: dt.date, slots: Sequence[MealSlot]) -> list[CardView]:
    """The cards of ``slots`` (those that have one), with their chips."""
    meals = [(slot, _meal(session, slot)) for slot in slots]
    meals = [(slot, meal) for slot, meal in meals if rules.has_card(meal, today)]
    if not meals:
        return []
    first = min(slot.date for slot, _ in meals)
    last = max(slot.date for slot, _ in meals)
    products = pantry_service.meal_products(session, today, first, last)
    states = pantry_service.pantry_states(session, today)
    keys = sorted({key for slot, _ in meals for key in products.get(cast(int, slot.id), ())})
    finished = finished_events(session, today, keys)
    views: list[CardView] = []
    for slot, meal in meals:
        recipe = session.get(Recipe, slot.recipe_id) if slot.recipe_id is not None else None
        if recipe is None:
            continue
        ratings = slot_ratings(session, [meal.slot_id])
        views.append(
            CardView(
                slot=slot,
                recipe=recipe,
                meal=meal,
                open=rules.is_open(meal, today),
                rating=ratings.get(meal.slot_id) if meal.answered else None,
                fresh=fresh_chips(products.get(meal.slot_id, ()), meal, states, finished),
            )
        )
    return views


def _slot(session: Session, slot_id: int) -> MealSlot:
    slot = session.get(MealSlot, slot_id)
    if slot is None:
        raise _not_found(slot_id)
    return slot


def read_card(session: Session, today: dt.date, slot_id: int) -> CardView:
    """One card (open or not); ``CardError`` 404 if the meal has none."""
    views = _views(session, today, [_slot(session, slot_id)])
    if not views:
        raise _not_found(slot_id)
    return views[0]


_MEAL_ORDER = {Meal.LUNCH.value: 0, Meal.DINNER.value: 1}


def open_cards(session: Session, today: dt.date) -> list[CardView]:
    """The open cards, the most recent first (day, then dinner before lunch)."""
    statement = select(MealSlot).where(
        col(MealSlot.date) >= today - dt.timedelta(days=rules.CARD_DAYS),
        col(MealSlot.date) <= today,
        MealSlot.kind == SlotKind.RECIPE.value,
    )
    views = [view for view in _views(session, today, list(session.exec(statement))) if view.open]
    return sorted(views, key=lambda v: (v.slot.date, _MEAL_ORDER.get(v.slot.meal, 0)), reverse=True)


# --- writing ---------------------------------------------------------------------------


def _open_card(session: Session, today: dt.date, slot_id: int) -> CardView:
    view = read_card(session, today, slot_id)
    if not view.open:
        raise CardError("card_closed", {"slot_id": slot_id}, status=409)
    return view


def _card_row(session: Session, slot_id: int) -> MealCard:
    row = card_rows(session, [slot_id]).get(slot_id)
    if row is None:
        row = MealCard(slot_id=slot_id)
        session.add(row)
    return row


def set_verdict(session: Session, today: dt.date, slot_id: int, verdict: str) -> CardView:
    """👍 / 👎: writes (or rewrites) the rating of the slot. No pantry event."""
    view = _open_card(session, today, slot_id)
    slot = view.slot
    assert slot.recipe_id is not None
    rating = slot_ratings(session, [slot_id]).get(slot_id)
    if rating is None:
        rating = Rating(recipe_id=slot.recipe_id, slot_id=slot_id, date=slot.date, verdict=verdict)
    elif rating.recipe_id != slot.recipe_id:
        # The meal now has another recipe: the old rating's details do not apply.
        rating.recipe_id, rating.date, rating.verdict = slot.recipe_id, slot.date, verdict
        for name in DETAIL_FIELDS:
            setattr(rating, name, None)
    else:
        rating.verdict = verdict
    session.add(rating)
    card = _card_row(session, slot_id)
    if card.answered_at is None:
        card.answered_at = pantry_service.event_time(today)
    session.add(card)
    session.commit()
    return read_card(session, today, slot_id)


def set_details(
    session: Session, today: dt.date, slot_id: int, changes: Mapping[str, Any]
) -> CardView:
    """The optional details (stars, effort, notes, make again) after the verdict."""
    view = _open_card(session, today, slot_id)
    if view.rating is None:
        raise CardError("card_not_answered", {"slot_id": slot_id}, status=409)
    rating = view.rating
    for name, value in changes.items():
        if name in DETAIL_FIELDS:
            setattr(rating, name, value)
    session.add(rating)
    session.commit()
    return read_card(session, today, slot_id)


def finish_fresh(session: Session, today: dt.date, slot_id: int, key: str) -> CardView:
    """A chip tapped: the product is finished (explicit answer, ``source="card"``)."""
    view = _open_card(session, today, slot_id)
    if not any(chip.item_key == key and not chip.finished for chip in view.fresh):
        raise CardError("card_fresh_not_on_card", {"key": key})
    pantry_service.record_event(session, today, key, "fresh_finished", source="card")
    return read_card(session, today, slot_id)


def undo_fresh(session: Session, today: dt.date, slot_id: int, key: str) -> CardView:
    """The tap undone: the card's "finished" event is removed and the product is back as
    it was before the tap, expiry date and margin included (``pantry.undo_event``)."""
    view = _open_card(session, today, slot_id)
    if not any(chip.item_key == key and chip.finished for chip in view.fresh):
        raise CardError("card_fresh_not_finished", {"key": key})
    undo_card_finished(session, key, view.meal.on, today)
    return read_card(session, today, slot_id)


def undo_card_finished(session: Session, key: str, meal_on: dt.date, today: dt.date) -> None:
    """Remove the last "finished" written by a card for ``key`` from ``meal_on`` to
    ``today`` and put the product back as it was (``pantry.undo_event``); commits.
    Shared with the final card of a cooking outside the plan (T52)."""
    statement = (
        select(PantryEvent)
        .where(
            PantryEvent.item_key == key,
            col(PantryEvent.type).in_(_FINISHED),
            PantryEvent.source == "card",
        )
        .order_by(col(PantryEvent.at).desc(), col(PantryEvent.id).desc())
    )
    for row in session.exec(statement):
        if meal_on <= local_day(row.at) <= today:
            pantry_service.undo_event(session, row)
            session.commit()
            break


def dismiss(session: Session, today: dt.date, slot_id: int) -> None:
    """The ✕: the card is closed (idempotent; the first closing day is kept)."""
    read_card(session, today, slot_id)
    card = _card_row(session, slot_id)
    if card.dismissed_at is None:
        card.dismissed_at = pantry_service.event_time(today)
        session.add(card)
    session.commit()
