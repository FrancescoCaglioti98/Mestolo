"""State of the meal cards on the database (T50): ``meal_card`` and ``rating`` rows.

A small reader with no dependency on the other services, so that both the pantry
(``services.pantry``: the ignored cards make their fresh products uncertain) and the
cards (``services.cards``) can use it without importing each other. The rules are in
``app.domain.cards``.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping

from sqlmodel import Session, col, select

from app.domain.cards import CardMeal, rating_counts
from app.domain.recipes import MealRecord
from app.models.plan import MealCard, MealSlot
from app.models.recipes import Rating


def local_day(at: dt.datetime) -> dt.date:
    """The day of a stored datetime in the server's time zone (as the pantry events)."""
    return at.astimezone().date()


def card_rows(session: Session, slot_ids: Iterable[int]) -> dict[int, MealCard]:
    ids = list(slot_ids)
    if not ids:
        return {}
    statement = select(MealCard).where(col(MealCard.slot_id).in_(ids))
    return {row.slot_id: row for row in session.exec(statement)}


def slot_ratings(session: Session, slot_ids: Iterable[int]) -> dict[int, Rating]:
    """The rating of each slot (one per slot: the last one written if there were more)."""
    ids = list(slot_ids)
    if not ids:
        return {}
    statement = select(Rating).where(col(Rating.slot_id).in_(ids)).order_by(col(Rating.id))
    found: dict[int, Rating] = {}
    for row in session.exec(statement):
        assert row.slot_id is not None
        found[row.slot_id] = row
    return found


def card_meal(
    slot_id: int,
    on: dt.date,
    kind: str,
    skipped: bool,
    cooked: bool,
    recipe_id: int | None,
    card: MealCard | None,
    rating: Rating | None,
) -> CardMeal:
    """The domain view of one card: answered = a rating for the slot's current recipe."""
    return CardMeal(
        slot_id=slot_id,
        on=on,
        kind=kind,
        skipped=skipped,
        cooked=cooked,
        answered=rating is not None and recipe_id is not None and rating.recipe_id == recipe_id,
        dismissed_on=(
            None if card is None or card.dismissed_at is None else local_day(card.dismissed_at)
        ),
    )


def card_meals(
    session: Session,
    meals: Iterable[tuple[int, dt.date, str, bool, bool]],
    recipe_of: Mapping[int, int],
) -> list[CardMeal]:
    """``CardMeal`` for ``meals`` given as ``(slot_id, on, kind, skipped, cooked)``;
    ``recipe_of`` maps a slot to its current recipe."""
    rows = list(meals)
    ids = [row[0] for row in rows]
    cards = card_rows(session, ids)
    ratings = slot_ratings(session, ids)
    return [
        card_meal(
            slot_id,
            on,
            kind,
            skipped,
            cooked,
            recipe_of.get(slot_id),
            cards.get(slot_id),
            ratings.get(slot_id),
        )
        for slot_id, on, kind, skipped, cooked in rows
    ]


def valid_ratings(session: Session, recipe_id: int | None = None) -> list[Rating]:
    """The ratings that count (statistics of the recipe page, Proponimi): not those of a
    meal marked "saltato" afterwards or whose recipe was changed (``cards.rating_counts``).
    One recipe if ``recipe_id``; in the order they were written."""
    statement = (
        select(Rating, MealSlot)
        .join(MealSlot, col(Rating.slot_id) == col(MealSlot.id), isouter=True)
        .order_by(col(Rating.id))
    )
    if recipe_id is not None:
        statement = statement.where(Rating.recipe_id == recipe_id)
    found: list[Rating] = []
    for rating, slot in session.exec(statement):
        record = (
            None
            if slot is None
            else MealRecord(slot.date, slot.kind, slot.skipped, slot.cooked_at is not None)
        )
        if rating_counts(rating.recipe_id, record, None if slot is None else slot.recipe_id):
            found.append(rating)
    return found
