"""Proponimi over random weeks (PIANO.md §4.5, §6): Hypothesis properties.

Any week (kinds, recipes, drafts), any "today" around it, any cookbook and wishes:
proposals only on empty slots from today on, one each, and only recipes of the
proposable categories (D14); deterministic with the seed; only positive reasons;
"cambia" never proposes a recipe rejected in the round.
Deterministic (``derandomize``, no example database), like the pantry properties.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import get_args

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.proposals import (
    MAX_REASONS,
    PROPOSABLE_CATEGORIES,
    Candidate,
    IngredientToUse,
    Meal,
    RatingInfo,
    Reason,
    ReasonCode,
    SlotKind,
    SlotNotProposableError,
    WeekSlot,
    Wishes,
    change_proposal,
    is_proposable,
    propose_week,
)
from app.domain.recipes import RECIPE_CATEGORIES

PROPERTY_SETTINGS = settings(max_examples=200, derandomize=True, database=None, deadline=None)
MONDAY = date(2026, 12, 14)
RECIPE_IDS = st.integers(min_value=1, max_value=12)
WORDS = st.sampled_from(["pesce", "forno", "zucchine", "pollo", "veloce", "torta", "riso"])
INGREDIENTS = st.sampled_from(["zucchini", "salmon", "rice", "chicken", "eggs", "ricotta"])


@dataclass(frozen=True)
class Week:
    candidates: tuple[Candidate, ...]
    slots: tuple[WeekSlot, ...]
    today: date
    wishes: Wishes
    seed: int


@st.composite
def ratings(draw: st.DrawFn) -> tuple[RatingInfo, ...]:
    return tuple(
        RatingInfo(
            MONDAY - timedelta(days=draw(st.integers(1, 90))),
            draw(st.sampled_from(["liked", "disliked"])),
            draw(st.none() | st.integers(1, 5)),
            draw(st.none() | st.sampled_from(["easy", "right", "too_complex"])),
        )
        for _ in range(draw(st.integers(0, 3)))
    )


@st.composite
def candidates(draw: st.DrawFn) -> tuple[Candidate, ...]:
    ids = draw(st.lists(RECIPE_IDS, min_size=0, max_size=8, unique=True))
    return tuple(
        Candidate(
            recipe_id=recipe_id,
            title=" ".join(draw(st.lists(WORDS, max_size=3))),
            category=draw(st.sampled_from(RECIPE_CATEGORIES)),
            tags=tuple(draw(st.lists(WORDS, max_size=2))),
            total_min=draw(st.none() | st.integers(5, 120)),
            is_favorite=draw(st.booleans()),
            to_try=draw(st.booleans()),
            ingredient_ids=frozenset(draw(st.lists(INGREDIENTS, max_size=3))),
            ingredient_texts=tuple(draw(st.lists(WORDS, max_size=3))),
            ratings=draw(ratings()),
            last_cooked=draw(
                st.none() | st.integers(1, 60).map(lambda d: MONDAY - timedelta(days=d))
            ),
        )
        for recipe_id in ids
    )


@st.composite
def weeks(draw: st.DrawFn) -> Week:
    slots: list[WeekSlot] = []
    for offset in range(7):
        for meal in get_args(Meal):
            kind: SlotKind = draw(st.sampled_from(get_args(SlotKind)))
            recipe_id = draw(RECIPE_IDS) if kind in ("recipe", "leftover") else None
            draft = draw(st.none() | RECIPE_IDS) if kind == "empty" else None
            slots.append(
                WeekSlot(
                    slot_id=len(slots) + 1,
                    on=MONDAY + timedelta(days=offset),
                    meal=meal,
                    kind=kind,
                    recipe_id=recipe_id,
                    skipped=draw(st.booleans()) if kind == "recipe" else False,
                    draft_recipe_id=draft,
                    draft_rejected=tuple(draw(st.lists(RECIPE_IDS, max_size=4))),
                )
            )
    wishes = Wishes(
        tags=tuple(draw(st.lists(WORDS, max_size=2))),
        words=tuple(draw(st.lists(WORDS, max_size=2))),
        ingredients_to_use=tuple(
            IngredientToUse(i) for i in draw(st.lists(INGREDIENTS, max_size=3))
        ),
    )
    return Week(
        candidates=draw(candidates()),
        slots=tuple(draw(st.permutations(slots))),
        today=MONDAY + timedelta(days=draw(st.integers(-3, 9))),
        wishes=wishes,
        seed=draw(st.integers(0, 2**32)),
    )


@PROPERTY_SETTINGS
@given(weeks())
def test_proposals_only_on_empty_slots_from_today_one_each(week: Week) -> None:
    result = propose_week(
        week.candidates, week.slots, today=week.today, seed=week.seed, wishes=week.wishes
    )
    by_id = {s.slot_id: s for s in week.slots}
    proposed = [p.slot_id for p in result]
    allowed = [s.slot_id for s in week.slots if s.kind == "empty" and s.on >= week.today]
    proposable = _proposable_ids(week.candidates)
    assert len(proposed) == len(set(proposed))
    assert set(proposed) == (set(allowed) if proposable else set())
    for proposal in result:
        slot = by_id[proposal.slot_id]
        assert slot.kind == "empty"
        assert slot.on >= week.today
        assert proposal.recipe_id in proposable


def _proposable_ids(candidates: tuple[Candidate, ...]) -> set[int]:
    """D14 (a): only primo, secondo, piatto unico and altro can be a draft."""
    return {c.recipe_id for c in candidates if c.category in PROPOSABLE_CATEGORIES}


@PROPERTY_SETTINGS
@given(weeks())
def test_same_seed_same_proposals_and_only_positive_reasons(week: Week) -> None:
    args = (week.candidates, week.slots)
    first = propose_week(*args, today=week.today, seed=week.seed, wishes=week.wishes)
    again = propose_week(*args, today=week.today, seed=week.seed, wishes=week.wishes)
    assert first == again
    recipes = {c.recipe_id: c for c in week.candidates}
    for proposal in first:
        assert len(proposal.reasons) <= MAX_REASONS
        for reason in proposal.reasons:
            assert _is_a_positive_fact(reason, recipes[proposal.recipe_id], week.wishes)


def _is_a_positive_fact(reason: Reason, recipe: Candidate, wishes: Wishes) -> bool:
    """A reason is a true, positive fact about the recipe, never a penalty."""
    params = dict(reason.params)
    last = sorted(recipe.ratings, key=lambda r: r.on)[-1] if recipe.ratings else None
    match reason.code:
        case ReasonCode.TO_TRY:
            return recipe.to_try
        case ReasonCode.FAVORITE:
            return recipe.is_favorite
        case ReasonCode.LIKED:
            return last is not None and last.verdict == "liked"
        case ReasonCode.NEVER_COOKED:
            return recipe.last_cooked is None
        case ReasonCode.NOT_COOKED_LATELY:
            return recipe.last_cooked is not None and int(params["days"]) >= 21
        case ReasonCode.WISH:
            return params["wish"] in (*wishes.tags, *wishes.words)
        case ReasonCode.USES_INGREDIENT:
            wanted = {i.ingredient_id for i in wishes.ingredients_to_use}
            return params["ingredient_id"] in wanted & recipe.ingredient_ids


@PROPERTY_SETTINGS
@given(weeks())
def test_change_never_proposes_a_rejected_recipe(week: Week) -> None:
    for slot in week.slots:
        if not is_proposable(slot, week.today):
            try:
                change_proposal(slot.slot_id, week.candidates, week.slots, today=week.today, seed=0)
            except SlotNotProposableError:
                continue
            raise AssertionError(f"slot {slot.slot_id} is not proposable")
        result = change_proposal(
            slot.slot_id,
            week.candidates,
            week.slots,
            today=week.today,
            seed=week.seed,
            wishes=week.wishes,
        )
        rejected = set(slot.draft_rejected)
        if slot.draft_recipe_id is not None:
            rejected.add(slot.draft_recipe_id)
        assert set(result.rejected) == rejected
        left = _proposable_ids(week.candidates) - rejected
        if result.proposal is None:
            assert result.outcome == "no_other_proposal"
            assert not left
        else:
            assert result.proposal.recipe_id in left
            assert result.proposal.slot_id == slot.slot_id
