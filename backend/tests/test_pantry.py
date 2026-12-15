"""Pantry estimate (PIANO.md §4.8): forgetting scenarios of §6 and rule-by-rule tests.

The properties P1-P8 are in ``test_pantry_properties.py``. Uses are built the way
the service (T31) must build them: one ``Use`` per **done** meal (date before
"today" or cooked), none for skipped, leftover or future meals.
"""

import ast
from datetime import date, timedelta
from pathlib import Path
from typing import get_args

import pytest

from app.domain import pantry
from app.domain.catalog import UsualPackage
from app.domain.pantry import (
    INITIAL_MARGIN,
    LOW_FRACTION,
    MARGIN_DOWN,
    MARGIN_MAX,
    MARGIN_MIN,
    MARGIN_UP,
    MAX_URGENT,
    Event,
    PantryState,
    Product,
    Reason,
    Use,
    calibrate,
    confidence,
    counts_as_to_buy,
    estimate,
    is_expiring_soon,
    is_rhythm_due,
    needs_check,
    purchase_rhythm,
    shows_on_card,
    urgent_questions,
)
from app.models.enums import PantryEventSource, PantryEventType, ProductKind, StockState, Unit

MONDAY = date(2026, 12, 14)


def day(offset: int) -> date:
    return MONDAY + timedelta(days=offset)


def rice(**changes: object) -> Product:
    fields: dict[str, object] = {
        "item_key": "rice",
        "kind": "long_life",
        "is_stock": False,
        "unit": "g",
        "margin": INITIAL_MARGIN,
        "shelf_life_days": 365,
        "usual_package": UsualPackage(1000, "g"),
    }
    fields.update(changes)
    return Product(**fields)  # type: ignore[arg-type]


def zucchini(**changes: object) -> Product:
    fields: dict[str, object] = {
        "item_key": "zucchini",
        "kind": "fresh",
        "is_stock": False,
        "unit": "g",
        "margin": INITIAL_MARGIN,
        "shelf_life_days": 5,
    }
    fields.update(changes)
    return Product(**fields)  # type: ignore[arg-type]


def buy(offset: int, amount: float | None = None, source: str = "list") -> Event:
    return Event("purchase", day(offset), amount, source)  # type: ignore[arg-type]


def meal(offset: int, amount: float | None, *, to_taste: bool = False) -> Use:
    return Use(day(offset), amount, "plan", to_taste)


# --- the 7 forgetting scenarios (PIANO.md §4.8 and §6) ----------------------------------


def test_planned_meal_never_marked_counts_as_cooked() -> None:
    """Nobody says "I cooked it": the meal of Tuesday counts once its date has passed."""
    events = [buy(0, 1000)]
    on_tuesday = estimate(rice(), events, [], day(1))  # Tuesday's dinner not done yet
    on_wednesday = estimate(rice(), events, [meal(1, 400)], day(2))

    assert on_tuesday.amount == 1000
    assert on_wednesday.amount == pytest.approx(1000 - 400 * INITIAL_MARGIN)
    assert on_wednesday.status == "ok"
    assert on_wednesday.confidence == "high"


def test_skipped_meal_restores_estimate() -> None:
    """Marking a done meal "skipped" later removes its use: the estimate goes back up."""
    events = [buy(0, 1000)]
    both_done = estimate(rice(), events, [meal(1, 300), meal(2, 300)], day(4))
    second_skipped = estimate(rice(), events, [meal(1, 300)], day(4))
    never_planned = estimate(rice(), events, [], day(4))

    assert both_done.amount == pytest.approx(1000 - 600 * INITIAL_MARGIN)
    assert second_skipped.amount == pytest.approx(1000 - 300 * INITIAL_MARGIN)
    assert never_planned.amount == 1000
    # D16 (a): the counted meals alone made it short of the need: to buy.
    assert needs_check(both_done, 500) == "buy"
    assert needs_check(second_skipped, 500) == "none"


def test_ignored_card_makes_fresh_uncertain() -> None:
    """A meal card that expires without an answer makes its fresh products uncertain."""
    events = [buy(0)]  # zucchini ticked in the list without a quantity
    uses = [meal(1, 400)]
    after_the_meal = estimate(zucchini(), events, uses, day(2))
    assert after_the_meal.status == "in_casa"
    assert shows_on_card(after_the_meal)
    assert needs_check(after_the_meal, 300) == "none"

    # Tuesday's card expires on Thursday unanswered: the service passes the event.
    ignored = [*events, Event("fresh_uncertain", day(3), None, "card")]
    next_time = estimate(zucchini(), ignored, uses, day(4))
    assert next_time.status == "incerto"
    assert next_time.confidence == "low"
    assert Reason.CARD_IGNORED in next_time.reasons
    assert needs_check(next_time, 300) == "check"

    # A new purchase realigns it.
    bought_again = estimate(zucchini(), [*ignored, buy(5)], uses, day(5))
    assert bought_again.status == "in_casa"


def test_cooking_off_plan_raises_margin_after_finished() -> None:
    """Rice cooked outside the plan runs out early: "finished" raises the margin and
    the purchase rhythm brings the check forward next time."""
    stocked = rice(is_stock=True)
    history = [buy(-42, 1000), buy(-28, 1000), buy(-14, 1000), buy(0, 1000)]
    uses = [meal(2, 200), meal(5, 200)]
    before_answer = estimate(stocked, history, uses, day(8))
    assert before_answer.amount == pytest.approx(1000 - 400 * INITIAL_MARGIN)
    assert needs_check(before_answer, 200) == "none"

    # The user taps "Finito" (the off-plan risottos were never recorded).
    new_margin = calibrate(stocked.margin, before_answer.amount, "finished", need=200)
    assert new_margin == pytest.approx(INITIAL_MARGIN * MARGIN_UP)
    finished = estimate(stocked, [*history, Event("finished", day(8), None, "card")], uses, day(8))
    assert finished.status == "finito"
    assert finished.stock_state == "finished"
    assert needs_check(finished, 0) == "buy"

    # Next cycle: the same meals consume more with the raised margin.
    next_cycle = [*history, Event("finished", day(8)), buy(9, 1000)]
    later = [meal(10, 200), meal(12, 200)]
    old = estimate(stocked, next_cycle, later, day(13))
    new = estimate(rice(is_stock=True, margin=new_margin), next_cycle, later, day(13))
    assert new.amount is not None and old.amount is not None
    assert new.amount < old.amount

    # The rhythm (every 14 days) makes the stock due 13 days after the last purchase,
    # even though the estimate still says there is enough.
    due = estimate(stocked, history, [], day(13))
    assert due.amount == 1000
    assert due.rhythm_due
    assert Reason.RHYTHM_DUE in due.reasons
    assert due.confidence == "medium"
    assert needs_check(due, 0) == "check"
    assert not estimate(stocked, history, [], day(12)).rhythm_due


def test_weeks_without_app_lower_confidence_to_check() -> None:
    """No use recorded for weeks: the estimate does not move but the confidence drops."""
    events = [buy(0, 500)]
    assert estimate(rice(), events, [], day(10)).confidence == "high"
    after_three_weeks = estimate(rice(), events, [], day(21))
    assert after_three_weeks.confidence == "medium"
    assert needs_check(after_three_weeks, 200) == "none"

    after_six_weeks = estimate(rice(), events, [], day(42))
    assert after_six_weeks.amount == 500
    assert after_six_weeks.confidence == "low"
    assert Reason.STALE in after_six_weeks.reasons
    assert needs_check(after_six_weeks, 200) == "check"


def test_skipped_check_items_are_bought() -> None:
    """An item of "Controlla prima di uscire" left without an answer is bought."""
    events = [buy(0, 1000)]
    uses = [meal(1, 100), Use(day(2), None, "plan")]  # a line that does not convert
    state = estimate(rice(), events, uses, day(6))
    decision = needs_check(state, 200)
    assert decision == "check"
    assert counts_as_to_buy(decision)

    # Skipping the section writes nothing: on the shopping day it is still bought.
    assert counts_as_to_buy(needs_check(estimate(rice(), events, uses, day(7)), 200))

    # With an answer it is not ("ce l'ho"), or it is for sure ("da comprare").
    have = estimate(rice(), [*events, Event("have", day(6), 200, "check")], uses, day(6))
    assert not counts_as_to_buy(needs_check(have, 200))
    to_buy = estimate(rice(), [*events, Event("to_buy", day(6), None, "check")], uses, day(6))
    assert needs_check(to_buy, 200) == "buy"


def test_purchase_realigns_estimate() -> None:
    """After a purchase the previous error is gone: the estimate is the amount bought."""
    drifted_events = [buy(0, 1000)]
    drifted_uses = [meal(1, 200), Use(day(2), None, "cooking")]
    drifted = estimate(rice(), drifted_events, drifted_uses, day(3))
    assert drifted.confidence == "low"

    realigned = estimate(rice(), [*drifted_events, buy(4, 500)], drifted_uses, day(4))
    assert realigned.amount == 500
    assert realigned.confidence == "high"
    assert realigned.reasons == (Reason.PURCHASED,)

    # With a trusted estimate the remainder is carried over.
    trusted = estimate(rice(), [*drifted_events, buy(4, 500)], [meal(1, 200)], day(4))
    assert trusted.amount == pytest.approx(500 + 1000 - 200 * INITIAL_MARGIN)
    assert Reason.CARRIED_OVER in trusted.reasons


# --- calibration (rule 4) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("estimate_before", "answer", "need", "expected"),
    [
        (600, "finished", 200, INITIAL_MARGIN * MARGIN_UP),
        (600, "to_buy", None, INITIAL_MARGIN * MARGIN_UP),
        (600, "fresh_finished", 0, INITIAL_MARGIN * MARGIN_UP),
        (100, "finished", 200, INITIAL_MARGIN),  # the estimate already said "not enough"
        (0, "finished", None, INITIAL_MARGIN),  # the estimate was right
        (0, "have", None, INITIAL_MARGIN * MARGIN_DOWN),
        (100, "enough", 200, INITIAL_MARGIN * MARGIN_DOWN),
        (300, "have", 200, INITIAL_MARGIN),  # the estimate was right
        (300, "running_low", 200, INITIAL_MARGIN),
        (None, "finished", 200, INITIAL_MARGIN),  # an unknown amount teaches nothing
    ],
)
def test_calibrate(
    estimate_before: float | None, answer: str, need: float | None, expected: float
) -> None:
    assert calibrate(INITIAL_MARGIN, estimate_before, answer, need) == pytest.approx(expected)  # type: ignore[arg-type]


def test_calibrate_rises_faster_than_it_falls_and_stays_in_bounds() -> None:
    assert MARGIN_UP - 1 > 1 - MARGIN_DOWN
    assert calibrate(MARGIN_MAX, 500, "finished") == MARGIN_MAX
    assert calibrate(MARGIN_MIN, 0, "have") == MARGIN_MIN
    assert calibrate(5.0, None, "have") == MARGIN_MAX


# --- purchase rhythm (rule 6) ---------------------------------------------------------


def test_purchase_rhythm_needs_two_purchase_days() -> None:
    assert purchase_rhythm([]) is None
    assert purchase_rhythm([day(0)]) is None
    assert purchase_rhythm([day(0), day(0)]) is None  # one shopping trip
    assert purchase_rhythm([day(0), day(10)]) == 10


def test_purchase_rhythm_is_the_median_of_the_last_five_purchases() -> None:
    purchases = [day(-200), day(0), day(7), day(21), day(28), day(40)]
    # the oldest purchase is outside the window; intervals 7, 14, 7, 12 → median 9.5
    assert purchase_rhythm(purchases) == 9.5
    assert purchase_rhythm(reversed(purchases)) == 9.5


def test_rhythm_due_at_ninety_percent_of_the_rhythm() -> None:
    purchases = [day(0), day(10), day(20)]
    assert not is_rhythm_due(purchases, day(28))
    assert is_rhythm_due(purchases, day(29))
    assert not is_rhythm_due([day(0)], day(400))


# --- confidence over time (rule 7) ----------------------------------------------------


@pytest.mark.parametrize(
    ("days", "uses", "unknown", "due", "expected"),
    [
        (14, 4, 0, False, "high"),
        (15, 0, 0, False, "medium"),
        (0, 5, 0, False, "medium"),
        (0, 0, 0, True, "medium"),
        (35, 0, 0, False, "medium"),
        (36, 0, 0, False, "low"),
        (0, 1, 1, False, "low"),
    ],
)
def test_confidence(days: int, uses: int, unknown: int, due: bool, expected: str) -> None:
    assert confidence(days, uses, unknown, due) == expected


def test_many_uses_lower_confidence_to_medium() -> None:
    uses = [meal(i, 10) for i in range(1, 6)]
    state = estimate(rice(), [buy(0, 1000)], uses, day(6))
    assert state.confidence == "medium"
    assert Reason.MANY_USES in state.reasons


# --- alignment, answers and the other rules ---------------------------------------------


def test_never_seen_product_is_unknown_and_checked() -> None:
    state = estimate(rice(), [], [meal(1, 100)], day(2))
    assert (state.amount, state.confidence, state.status) == (None, "low", "sconosciuto")
    assert state.reasons == (Reason.NEVER_SEEN,)
    assert needs_check(state, 100) == "check"


def test_purchase_without_quantity_uses_the_usual_package_with_medium_confidence() -> None:
    state = estimate(rice(), [buy(0)], [], day(0))
    assert state.amount == 1000
    assert state.confidence == "medium"
    assert Reason.PURCHASED_USUAL_PACKAGE in state.reasons


def test_purchase_without_quantity_or_package_is_present_with_unknown_amount() -> None:
    for product in (rice(usual_package=None), rice(usual_package=UsualPackage(1, "ml"))):
        state = estimate(product, [buy(0)], [], day(1))
        assert (state.amount, state.confidence, state.status) == (None, "medium", "ok")
        assert needs_check(state, 200) == "check"  # a quantity can't be promised
        assert needs_check(state, None) == "none"  # "q.b.": it is there


def test_have_sets_at_least_the_need_with_medium_confidence() -> None:
    events = [buy(0, 1000)]
    uses = [meal(1, 800)]
    state = estimate(rice(), [*events, Event("have", day(3), 300, "check")], uses, day(3))
    assert state.amount == 300
    assert state.confidence == "medium"
    more = estimate(rice(), [*events, Event("enough", day(3), 50, "question")], uses, day(3))
    assert more.amount == pytest.approx(1000 - 800 * INITIAL_MARGIN)
    assert more.last_question_on == day(3)


def test_have_on_a_zero_estimate_without_quantity_means_present_until_a_use() -> None:
    events = [buy(0, 100), Event("have", day(3))]
    state = estimate(rice(), events, [meal(1, 200)], day(3))
    assert (state.amount, state.status, state.confidence) == (0, "ok", "medium")
    assert needs_check(state, None) == "none"  # "q.b.": it is there
    assert needs_check(state, 100) == "check"  # but no quantity can be promised
    used_again = estimate(rice(), events, [meal(1, 200), meal(4, 10)], day(5))
    # D16 (a): the use after "ce l'ho" brought it to zero: "basso", the confidence of the
    # answer (not "low" for the zero alone), and to buy.
    assert (used_again.status, used_again.confidence) == ("basso", "medium")
    assert needs_check(used_again, 100) == "buy"


def test_zero_estimate_is_low_never_finished() -> None:
    state = estimate(rice(), [buy(0, 300)], [meal(1, 400)], day(2))
    assert state.amount == 0
    # D16 (a): reached by a counted meal, the zero is "basso" but keeps its confidence.
    assert (state.status, state.confidence) == ("basso", "high")
    assert Reason.ESTIMATE_ZERO in state.reasons
    fresh = estimate(zucchini(), [buy(0, 300)], [meal(1, 400)], day(2))
    assert (fresh.status, fresh.confidence) == ("incerto", "high")


def test_finished_only_from_an_explicit_answer() -> None:
    state = estimate(rice(), [buy(0, 300), Event("finished", day(2), None, "manual")], [], day(2))
    assert (state.amount, state.status, state.answer) == (0, "finito", "finished")
    fresh = estimate(
        zucchini(), [buy(0), Event("fresh_finished", day(1), None, "card")], [], day(1)
    )
    assert fresh.status == "finito"
    assert not shows_on_card(fresh)


def test_to_buy_is_low_with_high_confidence_and_is_bought() -> None:
    state = estimate(rice(), [buy(0, 1000), Event("to_buy", day(1), None, "check")], [], day(1))
    assert (state.amount, state.status, state.confidence) == (0, "basso", "high")
    assert state.stock_state == "running_low"
    assert needs_check(state, 100) == "buy"
    fresh = estimate(zucchini(), [buy(0), Event("to_buy", day(1))], [], day(1))
    assert fresh.status == "incerto"
    assert needs_check(fresh, 100) == "buy"


def test_running_low_caps_the_stock_at_a_fraction_of_the_usual_package() -> None:
    coffee = rice(item_key="coffee", is_stock=True, usual_package=UsualPackage(250, "g"))
    events = [buy(0, 500), Event("running_low", day(3), None, "question")]
    state = estimate(coffee, events, [], day(3))
    assert state.amount == pytest.approx(LOW_FRACTION * 250)
    assert (state.status, state.stock_state) == ("basso", "running_low")
    assert needs_check(state, 0) == "buy"  # stocks "sta finendo" are always in the list
    # Without a usual package the reference amount of the last alignment is used.
    no_package = estimate(rice(usual_package=None), events, [], day(3))
    assert no_package.amount == pytest.approx(LOW_FRACTION * 500)
    # Before any alignment the amount stays unknown (the cap is not a quantity).
    assert estimate(coffee, events[1:], [], day(3)).amount is None
    unseen = estimate(rice(usual_package=None), events[1:], [], day(3))
    assert (unseen.amount, unseen.status) == (None, "basso")
    unseen_fresh = estimate(zucchini(), [Event("running_low", day(1))], [], day(1))
    assert unseen_fresh.status == "incerto"
    # A purchase clears it.
    assert estimate(coffee, [*events, buy(4, 250)], [], day(4)).stock_state == "ok"


def test_manual_set_aligns_with_medium_confidence() -> None:
    events = [buy(0, 1000), Event("manual_set", day(2), 700, "manual")]
    state = estimate(rice(), events, [meal(3, 100)], day(4))
    assert state.amount == pytest.approx(700 - 100 * INITIAL_MARGIN)
    assert state.confidence == "medium"
    without_amount = estimate(rice(), [buy(0, 1000), Event("manual_set", day(2))], [], day(2))
    assert without_amount.amount == 1000


def test_fresh_without_quantity_becomes_uncertain_after_its_shelf_life() -> None:
    assert estimate(zucchini(), [buy(0)], [], day(4)).status == "in_casa"
    late = estimate(zucchini(), [buy(0)], [], day(5))
    assert (late.status, late.confidence) == ("incerto", "low")
    assert Reason.SHELF_LIFE_PASSED in late.reasons
    # "ce l'ho" realigns it.
    assert estimate(zucchini(), [buy(0), Event("have", day(5))], [], day(6)).status == "in_casa"


def test_fresh_with_quantity_is_uncertain_after_shelf_life_even_with_stock() -> None:
    state = estimate(zucchini(), [buy(0, 1000)], [], day(5))
    assert state.amount == 1000
    assert state.status == "incerto"
    assert needs_check(state, 100) == "check"


def test_fresh_with_quantity_on_the_card_only_near_zero() -> None:
    plenty = estimate(zucchini(), [buy(0, 1000)], [meal(1, 400)], day(2))
    assert plenty.status == "in_casa"
    assert not shows_on_card(plenty)
    near_zero = estimate(zucchini(), [buy(0, 1000)], [meal(1, 700)], day(2))
    assert near_zero.amount == pytest.approx(1000 - 700 * INITIAL_MARGIN)
    assert shows_on_card(near_zero)
    assert not shows_on_card(estimate(rice(), [buy(0)], [], day(1)))


def test_expired_product_is_checked() -> None:
    product = zucchini(shelf_life_days=30, expires_on=day(3))
    assert estimate(product, [buy(0, 500)], [], day(3)).status == "in_casa"
    expired = estimate(product, [buy(0, 500)], [], day(4))
    assert (expired.status, expired.confidence) == ("incerto", "low")
    assert Reason.EXPIRED in expired.reasons
    assert estimate(rice(expires_on=day(3)), [buy(0, 500)], [], day(4)).confidence == "low"


def test_is_expiring_soon_within_five_days() -> None:
    assert is_expiring_soon(rice(expires_on=day(5)), day(0))
    assert is_expiring_soon(rice(expires_on=day(-1)), day(0))
    assert not is_expiring_soon(rice(expires_on=day(6)), day(0))
    assert not is_expiring_soon(rice(), day(0))


def test_uses_on_the_purchase_day_count_after_the_purchase() -> None:
    state = estimate(rice(), [buy(1, 1000)], [meal(1, 200)], day(2))
    assert state.amount == pytest.approx(1000 - 200 * INITIAL_MARGIN)


def test_uses_before_the_first_alignment_are_ignored() -> None:
    state = estimate(rice(), [buy(2, 1000)], [meal(1, 200)], day(3))
    assert state.amount == 1000


def test_unconvertible_use_lowers_confidence_but_to_taste_use_does_not() -> None:
    events = [buy(0, 1000)]
    unconvertible = estimate(rice(), events, [Use(day(1), None, "plan")], day(2))
    assert (unconvertible.amount, unconvertible.confidence) == (1000, "low")
    assert Reason.UNKNOWN_USE in unconvertible.reasons
    to_taste = estimate(rice(), events, [meal(1, None, to_taste=True)], day(2))
    assert (to_taste.amount, to_taste.confidence) == (1000, "high")
    assert pantry.TO_TASTE_USE_LOWERS_CONFIDENCE is False  # D9


def test_margin_out_of_bounds_is_clamped() -> None:
    low = estimate(rice(margin=0.5), [buy(0, 1000)], [meal(1, 100)], day(2))
    assert low.amount == pytest.approx(900)  # never less than the recipe dose
    high = estimate(rice(margin=9.0), [buy(0, 1000)], [meal(1, 100)], day(2))
    assert high.amount == pytest.approx(1000 - 100 * MARGIN_MAX)


# --- needs_check (rule 11) --------------------------------------------------------------


def state_of(**changes: object) -> PantryState:
    fields: dict[str, object] = {
        "item_key": "rice",
        "kind": "long_life",
        "is_stock": False,
        "amount": 500.0,
        "confidence": "high",
        "status": "ok",
    }
    fields.update(changes)
    return PantryState(**fields)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("changes", "need", "expected"),
    [
        ({}, 400, "none"),
        ({}, 600, "check"),
        ({}, None, "none"),
        ({"confidence": "medium"}, 400, "none"),
        ({"confidence": "low"}, 400, "check"),
        ({"status": "basso", "amount": 0.0, "confidence": "low"}, None, "check"),
        ({"status": "finito", "answer": "finished", "amount": 0.0}, 400, "buy"),
        ({"status": "finito", "answer": "finished", "amount": 0.0}, 0, "none"),
        ({"is_stock": True, "status": "finito", "answer": "finished"}, 0, "buy"),
        ({"is_stock": True, "stock_state": "running_low", "status": "basso"}, 0, "buy"),
        ({"is_stock": True, "rhythm_due": True, "confidence": "medium"}, 0, "check"),
        ({"is_stock": True}, 0, "none"),
        ({"status": "sconosciuto", "amount": None, "confidence": "low"}, 100, "check"),
        ({"kind": "fresh", "status": "in_casa", "amount": None}, 300, "none"),
        ({"kind": "fresh", "status": "incerto", "amount": None}, 300, "check"),
        ({"amount": None, "confidence": "medium"}, 300, "check"),
        ({}, 0, "none"),
    ],
)
def test_needs_check(changes: dict[str, object], need: float | None, expected: str) -> None:
    assert needs_check(state_of(**changes), need) == expected


def test_counts_as_to_buy() -> None:
    assert counts_as_to_buy("buy")
    assert counts_as_to_buy("check")
    assert not counts_as_to_buy("none")


# --- urgent questions (rule 12) -----------------------------------------------------------


def test_urgent_questions_never_more_than_two() -> None:
    uncertain = {f"item{i}": state_of(item_key=f"item{i}", confidence="low") for i in range(6)}
    stock = {
        f"stock{i}": state_of(item_key=f"stock{i}", is_stock=True, rhythm_due=True)
        for i in range(6)
    }
    needs = dict.fromkeys(uncertain, 100.0)
    questions = urgent_questions(uncertain, needs, stock, day(0))
    assert len(questions) == MAX_URGENT == 2
    assert [q.item_key for q in questions] == ["item0", "item1"]
    assert {q.reason for q in questions} == {Reason.NEEDED_SOON}


def test_urgent_questions_needed_products_first_then_stock() -> None:
    states = {
        "eggs": state_of(item_key="eggs", amount=1.0),  # 1 egg, 3 needed tomorrow
        "rice": state_of(item_key="rice"),  # enough
        "milk": state_of(item_key="milk", answer="to_buy", status="basso"),  # already answered
    }
    stock = {
        "coffee": state_of(item_key="coffee", is_stock=True, rhythm_due=True),
        "oil": state_of(item_key="oil", is_stock=True, status="basso", amount=0.0),
        "salt": state_of(item_key="salt", is_stock=True),
    }
    needs = {"eggs": 3.0, "rice": 100.0, "milk": 200.0, "flour": 100.0}
    questions = urgent_questions(states, needs, stock, day(0))
    assert [(q.item_key, q.reason) for q in questions] == [
        ("eggs", Reason.NEEDED_SOON),
        ("coffee", Reason.RHYTHM_DUE),
    ]
    without_eggs = urgent_questions({}, {}, stock, day(0))
    assert [(q.item_key, q.reason) for q in without_eggs] == [
        ("coffee", Reason.RHYTHM_DUE),
        ("oil", Reason.ESTIMATE_ZERO),
    ]


def test_urgent_questions_at_most_once_a_day_per_product() -> None:
    coffee = rice(item_key="coffee", is_stock=True)
    history = [buy(-20, 250), buy(-10, 250), buy(0, 250)]
    due = estimate(coffee, history, [], day(9))
    assert [q.item_key for q in urgent_questions({}, {}, {"coffee": due}, day(9))] == ["coffee"]

    # The days after "Abbastanza": D15 pause (tests/test_pantry_rhythm_pause.py).
    answered = [*history, Event("enough", day(9), None, "question")]
    after_answer = estimate(coffee, answered, [], day(9))
    assert after_answer.rhythm_due  # still due by the rhythm…
    assert urgent_questions({}, {}, {"coffee": after_answer}, day(9)) == ()  # …but not today


def test_urgent_questions_skip_running_low_and_non_stock() -> None:
    stock = {
        "salt": state_of(item_key="salt", is_stock=True, stock_state="running_low", status="basso"),
        "rice": state_of(item_key="rice", rhythm_due=True),
    }
    assert urgent_questions({}, {"pasta": 100.0}, stock, day(0)) == ()


# --- contract with the tables and the constants -------------------------------------------


def test_closed_sets_match_the_table_values() -> None:
    assert set(get_args(pantry.EventType)) == {value.value for value in PantryEventType}
    assert set(get_args(pantry.EventSource)) == {value.value for value in PantryEventSource}
    assert set(get_args(pantry.Kind)) == {value.value for value in ProductKind}
    assert set(get_args(pantry.Unit)) == {value.value for value in Unit}
    assert set(get_args(pantry.StockState)) == {value.value for value in StockState}


#: PIANO.md §4.8 (values given there), D4 (EXPIRY_SOON_DAYS) and the choices recorded
#: in docs/DECISIONI.md (LOW_FRACTION) and PIANO.md §0 (D9).
EXPECTED_CONSTANTS: dict[str, object] = {
    "INITIAL_MARGIN": 1.15,
    "MARGIN_MIN": 1.0,
    "MARGIN_MAX": 2.0,
    "MARGIN_UP": 1.10,
    "MARGIN_DOWN": 0.95,
    "LOW_FRACTION": 0.2,
    "RHYTHM_WINDOW": 5,
    "RHYTHM_DUE_FACTOR": 0.9,
    "HIGH_DAYS": 14,
    "HIGH_USES": 4,
    "MEDIUM_DAYS": 35,
    "NEAR_ZERO_FRACTION": 0.25,
    "MAX_URGENT": 2,
    "EXPIRY_SOON_DAYS": 5,
    "TO_TASTE_USE_LOWERS_CONFIDENCE": False,
    "RHYTHM_QUESTION_PAUSE_DAYS": 7,  # D15 (b), FIX-16
}

APP_DIR = Path(pantry.__file__).resolve().parents[1]


def _module_constants(tree: ast.Module) -> list[str]:
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names += [target.id for target in node.targets if isinstance(target, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
    return names


def test_each_constant_is_defined_once_at_the_top_with_the_planned_value() -> None:
    source = Path(pantry.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = _module_constants(tree)
    for name, value in EXPECTED_CONSTANTS.items():
        assert names.count(name) == 1, name
        assert getattr(pantry, name) == value, name
    # They are the first assignments of the module, one per line.
    assert names[: len(EXPECTED_CONSTANTS)] == list(EXPECTED_CONSTANTS)


def test_no_other_number_is_hard_coded_in_the_estimate() -> None:
    """Every tuning number is one of the constants above.

    The functions use only 0, 1 and 2 (the "at least two purchases" of rule 6).
    """
    tree = ast.parse(Path(pantry.__file__).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.ClassDef):
            numbers = {
                child.value
                for child in ast.walk(node)
                if isinstance(child, ast.Constant)
                and isinstance(child.value, int | float)
                and not isinstance(child.value, bool)
            }
            assert numbers <= {0, 1, 2}, (node.name, numbers)


def test_no_other_module_defines_the_estimate_constants() -> None:
    for path in APP_DIR.rglob("*.py"):
        if path.name == "pantry.py" and path.parent.name == "domain":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        clash = set(_module_constants(tree)) & set(EXPECTED_CONSTANTS)
        assert not clash, (path, clash)
