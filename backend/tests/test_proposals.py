"""Proponimi, domain (PIANO.md §4.5 "Punteggio", §6 "Proponimi", LEZIONI.md §6.4).

Rule-by-rule tests of ``app.domain.proposals``; the properties over random weeks
are in ``test_proposals_properties.py``.
"""

from dataclasses import replace
from datetime import date, timedelta
from typing import get_args

import pytest

from app.domain import proposals
from app.domain.proposals import (
    COOKED_RECENTLY,
    DISLIKED_VOTE,
    FAVORITE,
    INGREDIENT_TO_USE,
    INGREDIENT_TO_USE_MAX,
    LAST_DISLIKED,
    LIKED_VOTE,
    LONG_WEEKDAY,
    MAX_REASONS,
    NEVER_COOKED,
    NOISE_MAX,
    NOT_COOKED_LATELY,
    PROPOSABLE_CATEGORIES,
    SAME_CATEGORY_AS_PREVIOUS,
    SAME_RECIPE_IN_WEEK,
    TO_TRY,
    TOO_COMPLEX_WEEKDAY,
    TOO_COMPLEX_WEEKDAY_LAST,
    TOO_COMPLEX_WEEKEND,
    WISH,
    WISH_MAX,
    Candidate,
    IngredientToUse,
    Meal,
    RatingInfo,
    Reason,
    ReasonCode,
    Score,
    Signal,
    SlotKind,
    SlotNotProposableError,
    WeekContext,
    WeekSlot,
    Wishes,
    change_proposal,
    propose_week,
    score_candidate,
)
from app.domain.recipes import RECIPE_CATEGORIES
from app.models.enums import Effort, Verdict
from app.models.enums import Meal as MealEnum
from app.models.enums import SlotKind as SlotKindEnum

MONDAY = date(2026, 12, 14)
WEDNESDAY = MONDAY + timedelta(days=2)
SATURDAY = MONDAY + timedelta(days=5)
SEEDS = range(50)


def day(offset: int) -> date:
    return MONDAY + timedelta(days=offset)


def slot_id(offset: int, meal: Meal) -> int:
    return offset * 2 + (1 if meal == "lunch" else 2)


def week(**kinds: tuple[SlotKind, int | None]) -> tuple[WeekSlot, ...]:
    """The 14 slots of the week of ``MONDAY``, all empty except ``kinds``.

    Keys are ``d<offset>_<meal>`` (``d3_dinner``), values ``(kind, recipe_id)``.
    """
    slots: list[WeekSlot] = []
    for offset in range(7):
        for meal in get_args(Meal):
            kind, recipe_id = kinds.get(f"d{offset}_{meal}", ("empty", None))
            slots.append(WeekSlot(slot_id(offset, meal), day(offset), meal, kind, recipe_id))
    return tuple(slots)


def recipe(recipe_id: int, **changes: object) -> Candidate:
    fields: dict[str, object] = {
        "recipe_id": recipe_id,
        "title": f"Ricetta {recipe_id}",
        "category": "first_course",
        # Same neutral history for everyone: cooked 10 days before the week.
        "last_cooked": day(-10),
    }
    fields.update(changes)
    return Candidate(**fields)  # type: ignore[arg-type]


def slot_on(on: date, meal: Meal = "dinner") -> WeekSlot:
    offset = (on - MONDAY).days
    return WeekSlot(slot_id(offset, meal), on, meal, "empty")


def better_by_4(recipe_id: int) -> Candidate:
    """Favorite (+2), one 👍 5★ (+2 +0.5): better than ``recipe()`` by 4.5 (< 5)."""
    return recipe(recipe_id, is_favorite=True, ratings=(RatingInfo(day(-30), "liked", stars=5),))


def parts_of(score: Score) -> dict[Signal, float]:
    """Total value per signal (noise excluded)."""
    totals: dict[Signal, float] = {}
    for part in score.parts:
        if part.signal is not Signal.NOISE:
            totals[part.signal] = totals.get(part.signal, 0.0) + part.value
    return totals


def without_noise(score: Score) -> float:
    return sum(parts_of(score).values())


def codes(score: Score) -> list[ReasonCode]:
    return [r.code for r in score.reasons]


# --- constants and closed sets -----------------------------------------------------


def test_weights_are_the_ones_of_the_plan() -> None:
    """LEZIONI.md §6.4 and PIANO.md §4.5, defined once in the module."""
    assert (FAVORITE, LIKED_VOTE, DISLIKED_VOTE, LAST_DISLIKED) == (2, 0.5, -2, -3)
    assert (TOO_COMPLEX_WEEKDAY, TOO_COMPLEX_WEEKDAY_LAST, TOO_COMPLEX_WEEKEND) == (-2, -3, -0.5)
    assert (COOKED_RECENTLY, proposals.COOKED_RECENTLY_DAYS) == (-3, 7)
    assert (NOT_COOKED_LATELY, proposals.NOT_COOKED_LATELY_DAYS, NEVER_COOKED) == (1, 21, 0.5)
    assert (TO_TRY, WISH, WISH_MAX) == (3, 2, 4)
    assert (INGREDIENT_TO_USE, INGREDIENT_TO_USE_MAX) == (1.5, 4.5)
    assert (LONG_WEEKDAY, proposals.WEEKDAY_MAX_MINUTES) == (-2, 45)
    assert (SAME_RECIPE_IN_WEEK, SAME_CATEGORY_AS_PREVIOUS) == (-5, -0.5)
    assert (NOISE_MAX, MAX_REASONS, proposals.RATING_NEUTRAL_STARS) == (0.5, 2, 3)


def test_literals_match_the_stored_values() -> None:
    assert set(get_args(Meal)) == {m.value for m in MealEnum}
    assert set(get_args(SlotKind)) == {k.value for k in SlotKindEnum}
    assert set(get_args(proposals.Verdict)) == {v.value for v in Verdict}
    assert set(get_args(proposals.Effort)) == {e.value for e in Effort}


# --- which slots ---------------------------------------------------------------------


def test_proposes_only_empty_slots_from_today_on() -> None:
    slots = week(
        d2_lunch=("free", None),
        d2_dinner=("out", None),
        d3_lunch=("leftover", 1),
        d3_dinner=("recipe", 1),
    )
    result = propose_week([recipe(1), recipe(2), recipe(3)], slots, today=WEDNESDAY, seed=1)

    expected = [s.slot_id for s in slots if s.kind == "empty" and s.on >= WEDNESDAY]
    assert [p.slot_id for p in result] == expected
    # Never Monday or Tuesday (past), never the free, out, leftover or recipe slots.
    assert {p.slot_id for p in result}.isdisjoint(
        {slot_id(0, "lunch"), slot_id(1, "dinner"), *[s.slot_id for s in slots[4:8]]}
    )


def test_today_is_proposable() -> None:
    result = propose_week([recipe(1)], week(), today=SATURDAY, seed=0)
    weekend = [slot_id(offset, meal) for offset in (5, 6) for meal in get_args(Meal)]
    assert [p.slot_id for p in result] == weekend


def test_a_pending_draft_is_replaced_by_a_new_round() -> None:
    slots = tuple(
        replace(s, draft_recipe_id=1, draft_rejected=(2,))
        if s.slot_id == slot_id(6, "dinner")
        else s
        for s in week()
    )
    result = propose_week([recipe(1), recipe(2)], slots, today=day(6), seed=3)
    assert [p.slot_id for p in result] == [slot_id(6, "lunch"), slot_id(6, "dinner")]


def test_no_candidates_no_proposals() -> None:
    assert propose_week([], week(), today=MONDAY, seed=0) == ()


def test_with_few_recipes_repetition_is_a_penalty_not_a_ban() -> None:
    result = propose_week([recipe(1)], week(), today=MONDAY, seed=0)
    assert len(result) == 14
    assert {p.recipe_id for p in result} == {1}


# --- which recipes (D14 a) --------------------------------------------------------------

#: D14 (a): never a draft, but assignable by hand (antipasto, contorno, dolce).
NOT_PROPOSED = frozenset({"appetizer", "side_dish", "dessert"})
#: D14 (a): primo, secondo, piatto unico, altro.
PROPOSED = frozenset({"first_course", "main_course", "single_course", "other"})


def test_proposable_categories_are_the_ones_of_d14() -> None:
    assert PROPOSABLE_CATEGORIES == PROPOSED
    assert set(RECIPE_CATEGORIES) - PROPOSABLE_CATEGORIES == NOT_PROPOSED


def mixed_cookbook() -> list[Candidate]:
    """One recipe per category (D5). The excluded ones are the best on paper:
    favorite, to try, loved, never cooked, with the wish "tiramisu" and the zucchini."""
    best = {
        "is_favorite": True,
        "to_try": True,
        "last_cooked": None,
        "ratings": (RatingInfo(day(-30), "liked", stars=5),),
        "tags": ("tiramisu",),
        "ingredient_ids": frozenset({"zucchini"}),
    }
    return [
        recipe(i, category=category, **(best if category in NOT_PROPOSED else {}))
        for i, category in enumerate(RECIPE_CATEGORIES, start=1)
    ]


CRAVING = Wishes(
    tags=("tiramisu",), words=("tiramisu",), ingredients_to_use=(IngredientToUse("zucchini"),)
)


def test_a_mixed_cookbook_drafts_only_primo_secondo_piatto_unico_and_altro() -> None:
    cookbook = mixed_cookbook()
    category = {c.recipe_id: c.category for c in cookbook}
    for seed in SEEDS:
        result = propose_week(cookbook, week(), today=MONDAY, seed=seed, wishes=CRAVING)
        assert len(result) == 14
        # The four proposable categories all come (variety), the other three never.
        assert {category[p.recipe_id] for p in result} == PROPOSED


def test_cambia_never_drafts_an_excluded_category_even_after_every_no() -> None:
    cookbook = mixed_cookbook()
    proposable = {c.recipe_id for c in cookbook if c.category in PROPOSED}
    target = slot_id(3, "dinner")
    draft = propose_week(cookbook, week(), today=MONDAY, seed=5, wishes=CRAVING)[7].recipe_id
    seen = [draft]
    rejected: tuple[int, ...] = ()
    while True:
        result = change_proposal(
            target,
            cookbook,
            _with_draft(week(), target, draft, rejected),
            today=MONDAY,
            seed=5,
            wishes=CRAVING,
        )
        rejected = result.rejected
        if result.proposal is None:
            break
        draft = result.proposal.recipe_id
        seen.append(draft)
    assert sorted(seen) == sorted(proposable)
    assert result.outcome == "no_other_proposal"


def test_a_dessert_to_try_and_wished_for_is_not_proposed() -> None:
    """Option (b) of D14 was discarded: neither "da provare" nor a wish brings it back."""
    tiramisu = recipe(1, title="Tiramisù", category="dessert", to_try=True, last_cooked=None)
    chicken = recipe(2, title="Pollo arrosto", category="main_course")
    wishes = Wishes(words=("tiramisù",))
    # On paper the dessert wins by far: the filter, not the score, keeps it out.
    dessert = score_candidate(tiramisu, slot_on(MONDAY), wishes=wishes)
    assert {Signal.TO_TRY, Signal.WISH} <= set(parts_of(dessert))
    assert dessert.total > score_candidate(chicken, slot_on(MONDAY), wishes=wishes).total

    result = propose_week([tiramisu, chicken], week(), today=MONDAY, seed=0, wishes=wishes)
    assert {p.recipe_id for p in result} == {2}
    target = slot_id(0, "dinner")
    change = change_proposal(
        target, [tiramisu, chicken], _with_draft(week(), target, 2), today=MONDAY, seed=0
    )
    assert change.outcome == "no_other_proposal"


def test_a_cookbook_of_only_excluded_categories_gives_no_drafts() -> None:
    """As a small cookbook: no draft is invented (the API answers ``no_recipes``)."""
    cookbook = [recipe(i, category=c, to_try=True) for i, c in enumerate(sorted(NOT_PROPOSED), 1)]
    assert propose_week(cookbook, week(), today=MONDAY, seed=0) == ()
    change = change_proposal(slot_id(2, "lunch"), cookbook, week(), today=MONDAY, seed=0)
    assert change.proposal is None


# --- determinism (seed) --------------------------------------------------------------


def test_same_seed_same_proposals() -> None:
    candidates = [recipe(i) for i in range(1, 8)]
    first = propose_week(candidates, week(), today=MONDAY, seed=42)
    assert propose_week(candidates, week(), today=MONDAY, seed=42) == first


def test_the_seed_breaks_ties_between_equal_recipes() -> None:
    picks = {
        propose_week([recipe(1), recipe(2)], week(), today=day(6), seed=seed)[0].recipe_id
        for seed in SEEDS
    }
    assert picks == {1, 2}


def test_noise_is_deterministic_and_below_the_maximum() -> None:
    for seed in SEEDS:
        score = score_candidate(recipe(1), slot_on(MONDAY), seed=seed)
        noise = [p.value for p in score.parts if p.signal is Signal.NOISE]
        assert len(noise) == 1
        assert 0 <= noise[0] < NOISE_MAX
        assert score_candidate(recipe(1), slot_on(MONDAY), seed=seed) == score


# --- weights of LEZIONI.md §6.4 ------------------------------------------------------


def test_favorite() -> None:
    score = score_candidate(recipe(1, is_favorite=True), slot_on(MONDAY))
    assert parts_of(score)[Signal.FAVORITE] == FAVORITE
    assert ReasonCode.FAVORITE in codes(score)


def test_ratings_mean_and_votes() -> None:
    ratings = (
        RatingInfo(day(-30), "liked", stars=5),
        RatingInfo(day(-20), "disliked", stars=2),
        RatingInfo(day(-15), "liked"),
    )
    parts = parts_of(score_candidate(recipe(1, ratings=ratings), slot_on(MONDAY)))
    assert parts[Signal.RATING_MEAN] == pytest.approx(3.5 - 3)
    assert parts[Signal.LIKED_VOTES] == 2 * LIKED_VOTE
    assert parts[Signal.DISLIKED_VOTES] == DISLIKED_VOTE
    assert Signal.LAST_DISLIKED not in parts


def test_last_rating_disliked_weighs_more() -> None:
    # Given in any order: the latest by date is the 👎.
    ratings = (RatingInfo(day(-15), "disliked"), RatingInfo(day(-40), "liked"))
    parts = parts_of(score_candidate(recipe(1, ratings=ratings), slot_on(MONDAY)))
    assert parts[Signal.LAST_DISLIKED] == LAST_DISLIKED
    assert parts[Signal.DISLIKED_VOTES] == DISLIKED_VOTE


@pytest.mark.parametrize(
    ("last_effort", "on", "expected"),
    [
        ("too_complex", MONDAY, 2 * TOO_COMPLEX_WEEKDAY + TOO_COMPLEX_WEEKDAY_LAST),
        ("right", MONDAY, 2 * TOO_COMPLEX_WEEKDAY),
        # Details not given the last time: the last time was not "too complex".
        (None, MONDAY, 2 * TOO_COMPLEX_WEEKDAY),
        ("too_complex", SATURDAY, 3 * TOO_COMPLEX_WEEKEND),
        ("right", SATURDAY, 2 * TOO_COMPLEX_WEEKEND),
    ],
)
def test_too_complex_votes(last_effort: proposals.Effort | None, on: date, expected: float) -> None:
    ratings = (
        RatingInfo(day(-40), "liked", effort="too_complex"),
        RatingInfo(day(-30), "liked", effort="too_complex"),
        RatingInfo(day(-20), "liked", effort=last_effort),
    )
    parts = parts_of(score_candidate(recipe(1, ratings=ratings), slot_on(on)))
    assert parts[Signal.TOO_COMPLEX] == expected


@pytest.mark.parametrize(
    ("days_before", "signal", "value"),
    [
        (0, Signal.COOKED_RECENTLY, COOKED_RECENTLY),
        (7, Signal.COOKED_RECENTLY, COOKED_RECENTLY),
        (8, None, 0),
        (20, None, 0),
        (21, Signal.NOT_COOKED_LATELY, NOT_COOKED_LATELY),
    ],
)
def test_last_time_cooked_counts_from_the_slot_day(
    days_before: int, signal: Signal | None, value: float
) -> None:
    on = day(4)
    score = score_candidate(recipe(1, last_cooked=on - timedelta(days=days_before)), slot_on(on))
    history = {
        s: v
        for s, v in parts_of(score).items()
        if s in (Signal.COOKED_RECENTLY, Signal.NOT_COOKED_LATELY, Signal.NEVER_COOKED)
    }
    assert history == ({} if signal is None else {signal: value})


def test_never_cooked() -> None:
    score = score_candidate(recipe(1, last_cooked=None), slot_on(MONDAY))
    assert parts_of(score) == {Signal.NEVER_COOKED: NEVER_COOKED}
    assert score.reasons == (Reason(ReasonCode.NEVER_COOKED),)


def test_lessons_weights_pick_the_loved_recipe_and_never_the_hated_one() -> None:
    """LEZIONI.md §6.4: 👍 5★ chosen often, 👎 "troppo complicata" never (5 weeks)."""
    loved = recipe(1, ratings=(RatingInfo(day(-60), "liked", stars=5),), last_cooked=day(-60))
    hated = recipe(
        2,
        ratings=(RatingInfo(day(-60), "disliked", stars=1, effort="too_complex"),),
        last_cooked=day(-60),
    )
    others = [recipe(i, last_cooked=day(-60)) for i in range(3, 9)]
    chosen = [
        p.recipe_id
        for seed in range(5)
        for p in propose_week([loved, hated, *others], week(), today=MONDAY, seed=seed)
    ]
    assert chosen.count(1) >= 5
    assert 2 not in chosen


# --- signals of PIANO.md §4.5 ----------------------------------------------------------


def test_to_try_bonus_until_cooked() -> None:
    marked = day(-20)
    fresh = recipe(1, to_try=True, to_try_since=marked, last_cooked=None)
    cooked_before = recipe(1, to_try=True, to_try_since=marked, last_cooked=day(-30))
    cooked_after = recipe(1, to_try=True, to_try_since=marked, last_cooked=day(-12))
    assert parts_of(score_candidate(fresh, slot_on(MONDAY)))[Signal.TO_TRY] == TO_TRY
    assert parts_of(score_candidate(cooked_before, slot_on(MONDAY)))[Signal.TO_TRY] == TO_TRY
    assert Signal.TO_TRY not in parts_of(score_candidate(cooked_after, slot_on(MONDAY)))


@pytest.mark.parametrize(
    ("wishes", "candidate"),
    [
        (Wishes(tags=("Pesce",)), recipe(1, tags=("pesce", "veloce"))),
        (Wishes(words=("forno",)), recipe(1, title="Orata al forno")),
        (Wishes(words=("veg",)), recipe(1, tags=("Vegetariano",))),
        (Wishes(words=("zucchin",)), recipe(1, ingredient_texts=("2 zucchine",))),
        (Wishes(words=("pesce",)), recipe(1, ingredient_texts=("pesce spada swordfish",))),
        (Wishes(words=("caffe",)), recipe(1, title="Tiramisù al caffè")),
        (Wishes(words=("al forno",)), recipe(1, title="Pasta al forno")),
        # Same search as §4.1 (search_prefixes): "pesce" → "pesc*" also finds "pesche",
        # exactly like the recipe book (docs/DECISIONI.md, T10 and FIX-9).
        (Wishes(words=("pesce",)), recipe(1, ingredient_texts=("2 pesche",))),
        # The example of §4.4: fillers, articles and prepositions describe no dish (T25).
        (Wishes(words=("qualcosa al forno",)), recipe(1, title="Pasta al forno")),
        (Wishes(words=("qualcosa al forno",)), recipe(1, title="Patate", tags=("forno",))),
        (Wishes(words=("qualcosa con le zucchine",)), recipe(1, ingredient_texts=("zucchina",))),
    ],
)
def test_a_wish_found_in_title_tags_or_ingredients(wishes: Wishes, candidate: Candidate) -> None:
    score = score_candidate(candidate, slot_on(MONDAY), wishes=wishes)
    assert parts_of(score)[Signal.WISH] == WISH
    wish = (wishes.tags or wishes.words)[0]
    assert score.reasons[0] == Reason(ReasonCode.WISH, (("wish", wish),))


@pytest.mark.parametrize(
    ("wishes", "candidate"),
    [
        # A tag wish needs the tag, not a word of the title.
        (Wishes(tags=("pesce",)), recipe(1, title="Zuppa di pesce")),
        # A word is searched as the start of a word: "pollo" is not in "cipollotto".
        (Wishes(words=("pollo",)), recipe(1, ingredient_texts=("1 cipollotto",))),
        # Every word of the wish must be found.
        (Wishes(words=("pasta al forno",)), recipe(1, title="Orata al forno")),
        (Wishes(words=("qualcosa al forno",)), recipe(1, title="Qualcosa di fresco")),
        # Only fillers: nothing to look for.
        (Wishes(words=("qualcosa di",)), recipe(1, title="Qualcosa di buono")),
        (Wishes(words=("  ",)), recipe(1)),
    ],
)
def test_a_wish_not_found(wishes: Wishes, candidate: Candidate) -> None:
    assert Signal.WISH not in parts_of(score_candidate(candidate, slot_on(MONDAY), wishes=wishes))


def test_wishes_add_up_to_the_cap() -> None:
    wishes = Wishes(tags=("pesce", "PESCE"), words=("forno", "limone", "pesce"))
    candidate = recipe(
        1, title="Orata al forno con limone", tags=("pesce",), ingredient_texts=("orata",)
    )
    score = score_candidate(candidate, slot_on(MONDAY), wishes=wishes)
    assert parts_of(score)[Signal.WISH] == WISH_MAX
    # A wish beyond the cap adds nothing and leaves no trace in the score.
    assert len([p for p in score.parts if p.signal is Signal.WISH]) == 2
    # Duplicates count once; the reasons are the first two wishes found.
    assert score.reasons == (
        Reason(ReasonCode.WISH, (("wish", "pesce"),)),
        Reason(ReasonCode.WISH, (("wish", "forno"),)),
    )


def test_ingredients_to_use_add_up_to_the_cap() -> None:
    to_use = (
        IngredientToUse("zucchini", "zucchine"),
        IngredientToUse("zucchini"),
        IngredientToUse("ricotta"),
        IngredientToUse("eggs"),
        IngredientToUse("basil"),
        IngredientToUse("salmon"),
    )
    candidate = recipe(1, ingredient_ids=frozenset({"zucchini", "ricotta", "eggs", "basil"}))
    score = score_candidate(candidate, slot_on(MONDAY), wishes=Wishes(ingredients_to_use=to_use))
    assert parts_of(score)[Signal.USES_INGREDIENT] == INGREDIENT_TO_USE_MAX
    assert score.reasons == (
        Reason(ReasonCode.USES_INGREDIENT, (("ingredient_id", "zucchini"),)),
        Reason(ReasonCode.USES_INGREDIENT, (("ingredient_id", "ricotta"),)),
    )


def test_ingredient_to_use_as_free_text() -> None:
    to_use = Wishes(ingredients_to_use=(IngredientToUse(text="Pollo arrosto"), IngredientToUse()))
    found = recipe(1, ingredient_texts=("300 g di pollo arrosto avanzato",))
    only_title = recipe(2, title="Pollo arrosto", ingredient_texts=("patate",))
    score = score_candidate(found, slot_on(MONDAY), wishes=to_use)
    assert parts_of(score)[Signal.USES_INGREDIENT] == INGREDIENT_TO_USE
    assert score.reasons[0] == Reason(ReasonCode.USES_INGREDIENT, (("text", "Pollo arrosto"),))
    # Ingredients to use are searched in the ingredients only.
    assert Signal.USES_INGREDIENT not in parts_of(
        score_candidate(only_title, slot_on(MONDAY), wishes=to_use)
    )


@pytest.mark.parametrize(
    ("total_min", "on", "penalized"),
    [(60, MONDAY, True), (46, day(4), True), (45, MONDAY, False), (90, SATURDAY, False)],
)
def test_long_recipes_on_weekdays(total_min: int, on: date, penalized: bool) -> None:
    parts = parts_of(score_candidate(recipe(1, total_min=total_min), slot_on(on)))
    assert parts.get(Signal.LONG_WEEKDAY, 0) == (LONG_WEEKDAY if penalized else 0)


def test_unknown_time_is_not_penalized() -> None:
    assert Signal.LONG_WEEKDAY not in parts_of(score_candidate(recipe(1), slot_on(MONDAY)))


def test_a_long_recipe_can_still_be_proposed_on_a_weekday() -> None:
    result = propose_week([recipe(1, total_min=120)], week(), today=day(4), seed=0)
    assert result[0].recipe_id == 1


# --- variety -----------------------------------------------------------------------------


def test_same_recipe_in_the_week_per_use() -> None:
    context = WeekContext(uses={1: 2, 2: 1})
    parts = parts_of(score_candidate(recipe(1), slot_on(MONDAY), context=context))
    assert parts[Signal.SAME_RECIPE_IN_WEEK] == 2 * SAME_RECIPE_IN_WEEK


def test_planned_meals_and_leftovers_count_as_uses_skipped_ones_do_not() -> None:
    slots = tuple(
        replace(s, skipped=True) if s.slot_id == slot_id(1, "lunch") else s
        for s in week(
            d0_lunch=("recipe", 1),
            d0_dinner=("leftover", 1),
            d1_lunch=("recipe", 2),
        )
    )
    favorite_but_eaten = recipe(1, is_favorite=True)
    # Recipe 1 (+2) is used twice (-10); recipe 2 is not penalized (skipped meal).
    result = propose_week([favorite_but_eaten, recipe(2)], slots, today=day(6), seed=0)
    assert {p.recipe_id for p in result} == {2}


def test_proposals_of_the_round_count_for_variety() -> None:
    # Recipe 1 is better by 4 (< 5): once proposed, recipe 2 wins the next slot.
    result = propose_week([better_by_4(1), recipe(2)], week(), today=day(6), seed=0)
    assert [p.recipe_id for p in result] == [1, 2]


def test_same_category_as_the_previous_meal() -> None:
    context = WeekContext(uses={}, previous_category="main_course")
    same = score_candidate(recipe(1, category="main_course"), slot_on(MONDAY), context=context)
    other = score_candidate(recipe(2, category="first_course"), slot_on(MONDAY), context=context)
    assert parts_of(same)[Signal.SAME_CATEGORY_AS_PREVIOUS] == SAME_CATEGORY_AS_PREVIOUS
    assert Signal.SAME_CATEGORY_AS_PREVIOUS not in parts_of(other)


def test_previous_meal_is_the_lunch_for_a_dinner_and_the_last_dinner_for_a_lunch() -> None:
    """Two recipes equal but for the category: the other category wins the next meal."""
    eaten = recipe(9, category="first_course", last_cooked=day(-1))
    candidates = [recipe(1, category="first_course"), recipe(2, category="main_course"), eaten]
    slots = week(d2_dinner=("recipe", 9), d4_lunch=("recipe", 9))
    not_next: set[int] = set()
    for seed in SEEDS:
        for target in (slot_id(3, "lunch"), slot_id(4, "dinner")):
            result = change_proposal(target, candidates, slots, today=MONDAY, seed=seed)
            assert result.proposal is not None and result.proposal.recipe_id == 2
        # The dinner of the day before is not the previous meal of a dinner.
        result = change_proposal(slot_id(3, "dinner"), candidates, slots, today=MONDAY, seed=seed)
        assert result.proposal is not None
        not_next.add(result.proposal.recipe_id)
    assert not_next == {1, 2}


# --- equal history: to try, wishes and ingredients to use win -------------------------


def test_the_recipe_to_try_wins_at_equal_history() -> None:
    plain = recipe(1, last_cooked=None)
    to_try = recipe(2, last_cooked=None, to_try=True)
    for seed in SEEDS:
        result = propose_week([plain, to_try], week(), today=day(6), seed=seed)
        assert result[0].recipe_id == 2
        assert result[0].reasons[0] == Reason(ReasonCode.TO_TRY)


def test_the_recipe_with_the_wish_wins_at_equal_history() -> None:
    plain = recipe(1, title="Pasta al pomodoro")
    wished = recipe(2, title="Spigola al forno", tags=("pesce",))
    for wishes in (Wishes(tags=("pesce",)), Wishes(words=("forno",))):
        for seed in SEEDS:
            result = propose_week([plain, wished], week(), today=day(6), seed=seed, wishes=wishes)
            assert result[0].recipe_id == 2
            assert result[0].reasons[0].code is ReasonCode.WISH


def test_the_recipe_with_an_ingredient_to_use_wins_at_equal_history() -> None:
    plain = recipe(1, ingredient_ids=frozenset({"pasta"}))
    using = recipe(2, ingredient_ids=frozenset({"zucchini"}))
    wishes = Wishes(ingredients_to_use=(IngredientToUse("zucchini"),))
    for seed in SEEDS:
        result = propose_week([plain, using], week(), today=day(6), seed=seed, wishes=wishes)
        assert result[0].recipe_id == 2


# --- reasons -----------------------------------------------------------------------------


def test_penalties_are_never_reasons() -> None:
    bad = recipe(
        1,
        ratings=(RatingInfo(day(-3), "disliked", stars=1, effort="too_complex"),),
        last_cooked=day(-3),
        total_min=90,
    )
    score = score_candidate(
        bad, slot_on(MONDAY), context=WeekContext(uses={1: 1}, previous_category="first_course")
    )
    assert score.total < 0
    assert score.reasons == ()


def test_reasons_are_at_most_two_in_priority_order() -> None:
    candidate = recipe(
        1,
        is_favorite=True,
        to_try=True,
        tags=("pesce",),
        ingredient_ids=frozenset({"lemon"}),
        last_cooked=day(-60),
        ratings=(RatingInfo(day(-60), "liked", stars=5),),
    )
    wishes = Wishes(tags=("pesce",), ingredients_to_use=(IngredientToUse("lemon"),))
    score = score_candidate(candidate, slot_on(MONDAY), wishes=wishes)
    assert codes(score) == [ReasonCode.TO_TRY, ReasonCode.WISH]
    alone = score_candidate(replace(candidate, to_try=False, tags=()), slot_on(MONDAY))
    assert codes(alone) == [ReasonCode.FAVORITE, ReasonCode.LIKED]


def test_liked_only_when_the_ratings_are_positive_and_the_last_is_liked() -> None:
    liked = (RatingInfo(day(-30), "liked", stars=4),)
    mixed = (RatingInfo(day(-30), "disliked"), RatingInfo(day(-20), "liked"))
    last_disliked = (RatingInfo(day(-30), "liked", stars=5), RatingInfo(day(-20), "disliked"))
    slot = slot_on(MONDAY)
    assert codes(score_candidate(recipe(1, ratings=liked), slot)) == [ReasonCode.LIKED]
    assert codes(score_candidate(recipe(1, ratings=mixed), slot)) == []
    assert codes(score_candidate(recipe(1, ratings=last_disliked), slot)) == []


def test_not_cooked_lately_reason_has_the_days() -> None:
    score = score_candidate(recipe(1, last_cooked=day(-30)), slot_on(day(2)))
    assert score.reasons == (Reason(ReasonCode.NOT_COOKED_LATELY, (("days", 32),)),)


def test_never_cooked_is_not_repeated_next_to_to_try() -> None:
    score = score_candidate(recipe(1, last_cooked=None, to_try=True), slot_on(MONDAY))
    assert codes(score) == [ReasonCode.TO_TRY]


def test_reason_json_shape() -> None:
    reasons = [
        Reason(ReasonCode.TO_TRY),
        Reason(ReasonCode.USES_INGREDIENT, (("ingredient_id", "zucchini"),)),
        Reason(ReasonCode.NOT_COOKED_LATELY, (("days", 30),)),
    ]
    assert [r.as_dict() for r in reasons] == [
        {"code": "to_try", "params": {}},
        {"code": "uses_ingredient", "params": {"ingredient_id": "zucchini"}},
        {"code": "not_cooked_lately", "params": {"days": 30}},
    ]


# --- "cambia" --------------------------------------------------------------------------


def _with_draft(
    slots: tuple[WeekSlot, ...], target: int, draft: int, rejected: tuple[int, ...] = ()
) -> tuple[WeekSlot, ...]:
    return tuple(
        replace(s, draft_recipe_id=draft, draft_rejected=rejected) if s.slot_id == target else s
        for s in slots
    )


def test_change_skips_the_current_draft_and_the_rejected_of_the_round() -> None:
    candidates = [recipe(1, is_favorite=True, to_try=True), recipe(2, is_favorite=True), recipe(3)]
    target = slot_id(4, "dinner")
    slots = _with_draft(week(), target, draft=1)
    first = change_proposal(target, candidates, slots, today=MONDAY, seed=0)
    assert first.outcome == "proposed"
    assert first.proposal is not None and first.proposal.recipe_id == 2
    assert first.rejected == (1,)

    slots = _with_draft(week(), target, draft=2, rejected=first.rejected)
    second = change_proposal(target, candidates, slots, today=MONDAY, seed=0)
    assert second.proposal is not None and second.proposal.recipe_id == 3
    assert second.rejected == (1, 2)


def test_change_walks_every_recipe_once_then_no_other_proposal() -> None:
    """No alternation between the top two (LEZIONI.md §6.4): each "no" accumulates."""
    candidates = [recipe(i) for i in range(1, 6)]
    target = slot_id(2, "lunch")
    slots = week()
    seen: list[int] = []
    rejected: tuple[int, ...] = ()
    draft = propose_week(candidates, slots, today=MONDAY, seed=7)[4].recipe_id
    seen.append(draft)
    while True:
        result = change_proposal(
            target, candidates, _with_draft(slots, target, draft, rejected), today=MONDAY, seed=7
        )
        rejected = result.rejected
        if result.proposal is None:
            break
        draft = result.proposal.recipe_id
        seen.append(draft)
    assert sorted(seen) == [1, 2, 3, 4, 5]
    assert result.outcome == "no_other_proposal"
    assert sorted(rejected) == [1, 2, 3, 4, 5]


def test_change_has_no_permanent_effect() -> None:
    candidates = [recipe(1, is_favorite=True), recipe(2)]
    target = slot_id(6, "dinner")
    slots = _with_draft(week(), target, draft=1)
    assert change_proposal(target, candidates, slots, today=day(6), seed=0).rejected == (1,)
    # A new round ignores the rejected of the previous one: recipe 1 is back.
    again = propose_week(candidates, slots, today=day(6), seed=0)
    assert again[0].recipe_id == 1
    # The inputs are unchanged (immutable): nothing is stored by the domain.
    assert slots[-1].draft_rejected == ()
    assert candidates[0].is_favorite


def test_change_counts_the_other_drafts_for_variety() -> None:
    candidates = [better_by_4(1), recipe(2), recipe(3)]
    lunch, dinner = slot_id(6, "lunch"), slot_id(6, "dinner")
    slots = _with_draft(_with_draft(week(), lunch, draft=1), dinner, draft=3)
    # Recipe 1 is already the lunch draft (-5): recipe 2 wins.
    for seed in SEEDS:
        result = change_proposal(dinner, candidates, slots, today=day(6), seed=seed)
        assert result.proposal is not None and result.proposal.recipe_id == 2
    # Without the lunch draft recipe 1 would win.
    alone = change_proposal(
        dinner, candidates, _with_draft(week(), dinner, 3), today=day(6), seed=0
    )
    assert alone.proposal is not None and alone.proposal.recipe_id == 1


@pytest.mark.parametrize(
    ("target", "today"),
    [
        (slot_id(0, "lunch"), WEDNESDAY),  # past
        (slot_id(3, "lunch"), MONDAY),  # free
        (slot_id(3, "dinner"), MONDAY),  # recipe
        (slot_id(4, "lunch"), MONDAY),  # leftover
        (99, MONDAY),  # not in the week
    ],
)
def test_change_refuses_slots_that_are_not_proposable(target: int, today: date) -> None:
    slots = week(d3_lunch=("free", None), d3_dinner=("recipe", 1), d4_lunch=("leftover", 1))
    with pytest.raises(SlotNotProposableError) as error:
        change_proposal(target, [recipe(1), recipe(2)], slots, today=today, seed=0)
    assert error.value.slot_id == target
