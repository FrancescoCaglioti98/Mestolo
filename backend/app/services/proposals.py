"""Proponimi on the database (T25, PIANO.md §4.5): drafts of a week, "cambia", accept, discard.

**No rule of choice lives here**: candidates, score, variety, reasons and "cambia" are
the pure functions of ``app.domain.proposals`` (T24). This module builds their inputs
from the database and stores their results in ``meal_slot``:

- ``Candidate`` for **every** recipe of the recipe book (``active_recipes``): lines and
  catalog terms, valid ratings (``card_state.valid_ratings``), last **done** meal with
  the client's ``today`` (never leftovers), "da provare" since the local day it was set;
- ``WeekSlot`` for the 14 rows of the week (leftovers carry their origin's recipe);
- ``Wishes`` from ``services.wishes.proposal_wishes`` (the wishes of the week plus the
  automatic ingredients to use of the pantry).

The drafts are stored as ``draft_recipe_id``, ``draft_reasons`` (``Reason.as_dict``)
and ``draft_rejected`` (the recipes said "no" to in this round). A new seed is drawn at
every press of Proponimi, so a new press can give a different week. The API is
``app.api.proposals``; the contract is in ``docs/API.md`` ("Proponimi (T25)").
"""

from __future__ import annotations

import datetime as dt
import secrets
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from sqlmodel import Session, col, select

from app.domain import proposals as domain
from app.domain.plan import WEEK_DAYS, week_start
from app.domain.recipes import MealRecord, cooking_history, total_minutes
from app.models.enums import SlotKind
from app.models.plan import MealSlot
from app.models.recipes import Recipe, RecipeIngredient
from app.services import plan as plan_service
from app.services.card_state import local_day, valid_ratings
from app.services.plan import PlanError, shows_draft
from app.services.recipes import active_recipes, meals_by_recipe
from app.services.wishes import proposal_wishes

ProposeOutcome = Literal["proposed", "no_empty_slots", "no_recipes"]


def new_seed() -> int:
    """A new seed at every press of Proponimi (docs/API.md, "Proponimi: dominio")."""
    return secrets.randbits(32)


# --- inputs of the domain ----------------------------------------------------------------


def candidates(session: Session, today: dt.date) -> list[domain.Candidate]:
    """Every recipe of the recipe book, with what the score needs (as of ``today``)."""
    recipes = list(session.exec(active_recipes()).all())
    ids = [r.id for r in recipes if r.id is not None]
    lines: dict[int, list[RecipeIngredient]] = defaultdict(list)
    if ids:
        statement = (
            select(RecipeIngredient)
            .where(col(RecipeIngredient.recipe_id).in_(ids))
            .order_by(col(RecipeIngredient.position))
        )
        for line in session.exec(statement):
            lines[line.recipe_id].append(line)
    ratings: dict[int, list[domain.RatingInfo]] = defaultdict(list)
    for rating in valid_ratings(session):
        ratings[rating.recipe_id].append(
            domain.RatingInfo(
                on=rating.date,
                verdict=cast(domain.Verdict, rating.verdict),
                stars=rating.stars,
                effort=cast(domain.Effort | None, rating.effort),
            )
        )
    meals = meals_by_recipe(session)
    return [
        _candidate(r, lines[rid], ratings[rid], meals.get(rid, []), today)
        for r in recipes
        if (rid := r.id) is not None
    ]


def _candidate(
    recipe: Recipe,
    lines: Sequence[RecipeIngredient],
    ratings: Sequence[domain.RatingInfo],
    meals: Iterable[MealRecord],
    today: dt.date,
) -> domain.Candidate:
    assert recipe.id is not None
    texts = [line.raw_text for line in lines]
    texts += [line.catalog_terms for line in lines if line.ingredient_id and line.catalog_terms]
    _, last_cooked = cooking_history(meals, today)
    return domain.Candidate(
        recipe_id=recipe.id,
        title=recipe.title,
        category=recipe.category,
        tags=tuple(recipe.tags),
        total_min=total_minutes(recipe.prep_min, recipe.cook_min),
        is_favorite=recipe.is_favorite,
        to_try=recipe.to_try,
        to_try_since=None if recipe.to_try_since is None else local_day(recipe.to_try_since),
        ingredient_ids=frozenset(line.ingredient_id for line in lines if line.ingredient_id),
        ingredient_texts=tuple(texts),
        ratings=tuple(ratings),
        last_cooked=last_cooked,
    )


def week_slot(slot: MealSlot) -> domain.WeekSlot:
    """A row of the plan in the shape of the domain."""
    assert slot.id is not None
    return domain.WeekSlot(
        slot_id=slot.id,
        on=slot.date,
        meal=cast(domain.Meal, slot.meal),
        kind=cast(domain.SlotKind, slot.kind),
        recipe_id=slot.recipe_id,
        skipped=slot.skipped,
        draft_recipe_id=slot.draft_recipe_id,
        draft_rejected=tuple(slot.draft_rejected),
    )


def _week_rows(session: Session, monday: dt.date) -> list[MealSlot]:
    plan_service.check_week(monday)
    return plan_service.read_slots(session, monday, monday + dt.timedelta(days=WEEK_DAYS - 1))


def _set_draft(slot: MealSlot, proposal: domain.Proposal | None, rejected: Sequence[int]) -> None:
    slot.draft_recipe_id = None if proposal is None else proposal.recipe_id
    slot.draft_reasons = [] if proposal is None else [r.as_dict() for r in proposal.reasons]
    slot.draft_rejected = list(rejected)


# --- actions -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Proposed:
    outcome: ProposeOutcome
    proposed: int


def propose(session: Session, monday: dt.date, today: dt.date) -> Proposed:
    """ "Proponimi": a new round of drafts for the empty slots of the week from ``today``.

    Every other slot of the week loses its leftover draft; the rejected recipes of the
    previous round are forgotten. Nothing but the draft fields changes.
    """
    rows = _week_rows(session, monday)
    slots = [week_slot(row) for row in rows]
    proposals = domain.propose_week(
        candidates(session, today),
        slots,
        today=today,
        seed=new_seed(),
        wishes=proposal_wishes(session, today, monday),
    )
    by_slot = {p.slot_id: p for p in proposals}
    for row in rows:
        _set_draft(row, by_slot.get(cast(int, row.id)), ())
        session.add(row)
    session.commit()
    if proposals:
        return Proposed("proposed", len(proposals))
    if not any(domain.is_proposable(slot, today) for slot in slots):
        return Proposed("no_empty_slots", 0)
    return Proposed("no_recipes", 0)


def change(session: Session, slot_id: int, today: dt.date) -> tuple[MealSlot, bool]:
    """ "cambia" on one draft: the next best recipe of this round, or none.

    Returns the slot and whether a new draft was proposed (``False`` = "Nessun'altra
    proposta": the slot stays empty without a draft, the "no" is remembered for the round).
    """
    slot = plan_service.get_slot(session, slot_id)
    monday = week_start(slot.date)
    rows = _week_rows(session, monday)
    try:
        result = domain.change_proposal(
            slot_id,
            candidates(session, today),
            [week_slot(row) for row in rows],
            today=today,
            seed=new_seed(),
            wishes=proposal_wishes(session, today, monday),
        )
    except domain.SlotNotProposableError:
        raise PlanError("slot_not_proposable", {"id": slot_id}) from None
    _set_draft(slot, result.proposal, result.rejected)
    session.add(slot)
    session.commit()
    session.refresh(slot)
    return slot, result.proposal is not None


def accept_all(session: Session, monday: dt.date, today: dt.date) -> int:
    """ "Accetta tutto": every shown draft of the week becomes a planned meal.

    Drafts left on past days or with a deleted recipe are dropped, never planned.
    People, servings and guests of the slot stay as they are.
    """
    rows = _week_rows(session, monday)
    wanted = {row.draft_recipe_id for row in rows if shows_draft(row, today)}
    statement = active_recipes().where(col(Recipe.id).in_(wanted))
    active = {r.id for r in session.exec(statement).all()} if wanted else set()
    accepted = 0
    for row in rows:
        if row.draft_recipe_id is None and not row.draft_rejected:
            continue
        if shows_draft(row, today) and row.draft_recipe_id in active:
            row.kind = SlotKind.RECIPE
            row.recipe_id = row.draft_recipe_id
            row.leftover_of_slot_id = None
            row.skipped = False
            row.cooked_at = None
            accepted += 1
        _set_draft(row, None, ())
        session.add(row)
    session.commit()
    return accepted


def discard(session: Session, monday: dt.date) -> int:
    """ "Scarta le proposte": every draft of the week goes away; nothing else changes."""
    rows = _week_rows(session, monday)
    discarded = 0
    for row in rows:
        if row.draft_recipe_id is None and not row.draft_rejected and not row.draft_reasons:
            continue
        discarded += row.draft_recipe_id is not None
        _set_draft(row, None, ())
        session.add(row)
    session.commit()
    return discarded
