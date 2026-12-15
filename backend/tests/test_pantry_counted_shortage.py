"""D16 and D17 (PIANO.md §0, FIX-17): what the counted meals used up is to buy.

A product bought for the week and used by the planned meals (counted in silence) reaches
an estimate below the next need, or zero. Rules 10-11 of §4.8 to the letter put it in
"Controlla prima di uscire"; with the demo data that made 28 items there in the second
week. D16 (a): a shortage made **only by counted uses** after an alignment (no unknown or
"q.b." use, confidence ``high``/``medium``) is **to buy**; a zero reached that way stays
``basso`` (never ``finito``) and keeps its confidence. D17 (a): the doubts that can only
lower the estimate (fresh past its shelf life, card ignored, expiry passed, purchase rhythm
due except for a stock, D15) do not hold such a shortage back in "Controlla".

Nothing here changes the estimate itself, and the urgent questions of the home (rule 12)
are the same with or without D16. The collaudo scenario through the API is at the end.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.domain import pantry
from app.domain.catalog import UsualPackage
from app.domain.pantry import (
    INITIAL_MARGIN,
    MEDIUM_DAYS,
    Event,
    PantryState,
    Product,
    Reason,
    Use,
    estimate,
    is_counted_shortage,
    needs_check,
    prudent_check,
    urgent_questions,
)
from tests.test_pantry_properties import PROPERTY_SETTINGS, Story, stories

MONDAY = date(2026, 12, 14)


def day(offset: int) -> date:
    return MONDAY + timedelta(days=offset)


def rice(**changes: Any) -> Product:
    return replace(
        Product("rice", "long_life", False, "g", INITIAL_MARGIN, 365, UsualPackage(1000, "g")),
        **changes,
    )


def spinach(**changes: Any) -> Product:
    return replace(Product("spinach", "fresh", False, "g", INITIAL_MARGIN, 4), **changes)


def buy(offset: int, amount: float | None = None) -> Event:
    return Event("purchase", day(offset), amount, "list")


def meal(offset: int, amount: float | None, *, to_taste: bool = False) -> Use:
    return Use(day(offset), amount, "plan", to_taste)


@contextmanager
def rules(counted: str = "buy", lowering: str = "buy") -> Iterator[None]:
    """The two decisions set for the block (the constants are read at every call)."""
    with (
        patch.object(pantry, "COUNTED_SHORTAGE_RULE", counted),
        patch.object(pantry, "SHORTAGE_WITH_LOWERING_DOUBT_RULE", lowering),
    ):
        yield


# --- D16 (a): the counted meals made it short → to buy ---------------------------------------


def test_d16_rice_bought_for_the_week_and_eaten_by_the_meals_is_to_buy() -> None:
    """500 g bought on Monday, two risottos of 200 g counted: 40 g left, 300 g needed."""
    state = estimate(rice(), [buy(0, 500)], [meal(1, 200), meal(2, 200)], day(4))
    assert state.amount == pytest.approx(500 - 400 * INITIAL_MARGIN)
    assert (state.status, state.confidence, state.counted_confidence) == ("ok", "high", "high")
    assert is_counted_shortage(state, 300)
    assert needs_check(state, 300) == "buy"
    assert prudent_check(state, 300) == "check"  # rule 11 to the letter (urgent questions)
    assert needs_check(state, 40) == "none"  # enough for a smaller need: not in the list


def test_d16_eaten_to_zero_stays_basso_keeps_its_confidence_and_is_to_buy() -> None:
    state = estimate(rice(), [buy(0, 300)], [meal(1, 300)], day(2))
    assert state.amount == 0
    assert (state.status, state.answer, state.stock_state) == ("basso", None, "ok")
    assert state.confidence == "high"  # not "low" for the zero alone
    assert Reason.ESTIMATE_ZERO in state.reasons
    assert needs_check(state, 300) == "buy"
    assert needs_check(state, None) == "buy"  # a "q.b." line: none is left to use
    assert needs_check(state, 0) == "none"  # not a stock, no meal needs it


def test_d16_a_stock_eaten_to_zero_is_to_buy_even_without_a_meal() -> None:
    oil = rice(item_key="olive_oil", unit="ml", is_stock=True, usual_package=None)
    state = estimate(oil, [buy(0, 500)], [meal(1, 250), meal(3, 250)], day(5))
    assert (state.amount, state.status) == (0, "basso")
    assert needs_check(state, 0) == "buy"


def test_d16_a_fresh_product_eaten_to_zero_within_its_shelf_life_is_to_buy() -> None:
    state = estimate(spinach(), [buy(0, 300)], [meal(1, 300)], day(2))
    assert (state.amount, state.status, state.confidence) == (0, "incerto", "high")
    assert needs_check(state, 200) == "buy"


def test_d16_after_ce_l_ho_the_counted_meals_also_count() -> None:
    """D16 says "dopo un allineamento": "ce l'ho" (the need until Sunday) is one too."""
    events = [buy(0, 100), Event("have", day(1), 600, "check")]
    state = estimate(rice(), events, [meal(2, 300), meal(4, 300)], day(5))
    assert state.amount == 0
    assert state.confidence == "medium"
    assert needs_check(state, 300) == "buy"


# --- the doubts that keep "Controlla" ----------------------------------------------------


@pytest.mark.parametrize(
    ("events", "uses", "today"),
    [
        # an unknown use (an unconvertible line): how much was used is not known
        ([buy(0, 500)], [meal(1, 200), meal(2, None)], day(4)),
        # a "q.b." use (D9 b): the amount is only an upper bound
        ([buy(0, 500)], [meal(1, 200), meal(2, None, to_taste=True)], day(4)),
        # time: more than MEDIUM_DAYS since the purchase (bought outside the app?)
        ([buy(0, 500)], [meal(1, 400)], day(MEDIUM_DAYS + 2)),
        # short because less was bought: no use made the shortage
        ([buy(0, 100)], [], day(2)),
        # "ce l'ho" on a zero estimate without a quantity: present, amount unknown
        ([buy(0, 100), Event("have", day(2))], [meal(1, 200)], day(3)),
    ],
    ids=["unknown-use", "q.b.-use", "stale", "bought-less", "have-without-quantity"],
)
def test_genuine_doubts_stay_in_check(events: list[Event], uses: list[Use], today: date) -> None:
    state = estimate(rice(), events, uses, today)
    assert state.answer is None and state.status != "finito"
    assert not is_counted_shortage(state, 300)
    assert needs_check(state, 300) == "check"


def test_a_stock_whose_rhythm_is_due_stays_in_check_until_bought_d15() -> None:
    """D15: a stock with its purchase rhythm due stays in "Controlla" until a purchase,
    even when the counted meals made it short (D17 does not apply to a stock's rhythm)."""
    coffee = rice(item_key="coffee", is_stock=True, usual_package=UsualPackage(250, "g"))
    events = [buy(-20, 250), buy(-10, 250)]
    state = estimate(coffee, events, [meal(-5, 200), meal(-2, 200)], day(0))
    assert state.rhythm_due and state.amount is not None and state.amount < 100
    assert needs_check(state, 100) == "check"
    assert needs_check(state, 0) == "check"


def test_a_fresh_product_without_a_quantity_and_a_card_ignored_stays_in_check() -> None:
    events = [buy(0), Event("fresh_uncertain", day(2), None, "card")]
    state = estimate(spinach(), events, [meal(1, 200)], day(3))
    assert (state.amount, state.status) == (None, "incerto")
    assert needs_check(state, 200) == "check"


def test_a_fresh_product_with_enough_left_but_past_its_shelf_life_stays_in_check() -> None:
    state = estimate(spinach(), [buy(0, 1000)], [meal(1, 200)], day(6))
    assert state.amount is not None and state.amount > 300
    assert Reason.SHELF_LIFE_PASSED in state.reasons
    assert needs_check(state, 300) == "check"


# --- D17 (a): a doubt that can only lower the estimate does not hold the shortage back ------


@pytest.mark.parametrize(
    ("product", "events", "uses", "today", "doubt"),
    [
        (spinach(), [buy(0, 300)], [meal(1, 300)], day(6), Reason.SHELF_LIFE_PASSED),
        (
            spinach(),
            [buy(0, 300), Event("fresh_uncertain", day(3), None, "card")],
            [meal(1, 250)],
            day(3),
            Reason.CARD_IGNORED,
        ),
        (rice(expires_on=day(2)), [buy(0, 500)], [meal(1, 400)], day(4), Reason.EXPIRED),
        (
            rice(),
            [buy(-14, 500), buy(-7, 500)],
            [meal(-6, 400), meal(-3, 400)],
            day(0),
            Reason.RHYTHM_DUE,
        ),
    ],
    ids=["shelf-life", "card-ignored", "expired", "rhythm-due"],
)
def test_d17_a_lowering_doubt_on_a_counted_shortage_is_to_buy(
    product: Product, events: list[Event], uses: list[Use], today: date, doubt: Reason
) -> None:
    state = estimate(product, events, uses, today)
    assert doubt in state.reasons
    assert state.amount is not None and state.amount < 300
    assert needs_check(state, 300) == "buy"
    with rules(lowering="check"):  # D17 (b): D16 to the letter
        assert needs_check(state, 300) == "check"


# --- the rules switched off: today's behaviour ---------------------------------------------


def test_with_rule_check_everything_is_as_before_d16() -> None:
    with rules(counted="check"):
        zero = estimate(rice(), [buy(0, 300)], [meal(1, 300)], day(2))
        short = estimate(rice(), [buy(0, 500)], [meal(1, 200), meal(2, 200)], day(4))
        assert (zero.status, zero.confidence) == ("basso", "low")
        assert needs_check(zero, 300) == "check"
        assert needs_check(short, 300) == "check"
        assert not is_counted_shortage(short, 300)


# --- properties ------------------------------------------------------------------------------


def _both(story: Story, offset: int) -> tuple[PantryState, PantryState]:
    today = story.last_day + timedelta(days=offset)
    with rules(counted="check"):
        before = estimate(story.product, story.events, story.uses, today)
    return before, estimate(story.product, story.events, story.uses, today)


needs = st.one_of(st.none(), st.integers(0, 3000).map(float))


@PROPERTY_SETTINGS
@given(stories(), st.integers(0, 60))
def test_property_d16_never_changes_the_estimate_and_never_says_finished(
    story: Story, offset: int
) -> None:
    """The amount, the status, the reasons and the answer are the same as without D16; the
    confidence may only be kept (not lowered for a counted zero), never raised above what
    time and uses give."""
    before, after = _both(story, offset)
    assert after.amount == before.amount
    assert (after.status, after.reasons, after.answer) == (
        before.status,
        before.reasons,
        before.answer,
    )
    assert after.stock_state == before.stock_state
    assert pantry.confidence_rank(after.confidence) >= pantry.confidence_rank(before.confidence)
    if after.confidence != before.confidence:
        assert Reason.ESTIMATE_ZERO in after.reasons
        assert after.confidence == after.counted_confidence


@PROPERTY_SETTINGS
@given(stories(), st.integers(0, 60), needs)
def test_property_d16_only_moves_check_to_buy_for_a_counted_shortage(
    story: Story, offset: int, need: float | None
) -> None:
    before, after = _both(story, offset)
    with rules(counted="check"):
        old = needs_check(before, need)
    new = needs_check(after, need)
    assert prudent_check(after, need) == old  # rule 11 to the letter is unchanged
    if new != old:
        assert (old, new) == ("check", "buy")
        assert is_counted_shortage(after, need)
        assert after.answer is None and after.counted_confidence in ("high", "medium")
        assert after.amount is not None and (after.amount <= 0 or (need or 0) > after.amount)


@PROPERTY_SETTINGS
@given(st.lists(st.tuples(stories(), needs), min_size=1, max_size=4), st.integers(0, 20))
def test_property_d16_leaves_the_urgent_questions_as_they_were(
    histories: list[tuple[Story, float | None]], offset: int
) -> None:
    """Rule 12 and D15: the home asks the same questions with or without D16."""
    today = max(story.last_day for story, _ in histories) + timedelta(days=offset)
    keyed = [
        (replace(s.product, item_key=f"item{n}"), s, need) for n, (s, need) in enumerate(histories)
    ]
    with rules(counted="check"):
        old = {p.item_key: estimate(p, s.events, s.uses, today) for p, s, _ in keyed}
        old_questions = urgent_questions(
            old, {p.item_key: need for p, _, need in keyed}, old, today
        )
    new = {p.item_key: estimate(p, s.events, s.uses, today) for p, s, _ in keyed}
    new_questions = urgent_questions(new, {p.item_key: need for p, _, need in keyed}, new, today)
    assert new_questions == old_questions


# --- regression: the collaudo scenario (demo data, a week accepted and eaten) ------------------

#: Monday of the first week of the collaudo (the browser on Monday 1 March 2027).
COLLAUDO_MONDAY = date(2027, 3, 1)
#: Room for "Controlla" in the typical week of §5.3 with Bring!: 15 taps minus Proponimi,
#: two "cambia", Accetta tutto, Invia a Bring! and the 3 taps of "Ho fatto la spesa".
CHECK_ROOM = 15 - (1 + 2 + 1 + 1 + 3)


def _shopping(client: TestClient, today: date) -> dict[str, Any]:
    response = client.get(f"/api/shopping?today={today}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _to_buy(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for aisle in data["aisles"] for item in aisle["items"]]


def _pantry(client: TestClient, today: date) -> dict[str, dict[str, Any]]:
    data = client.get(f"/api/pantry?today={today}").json()
    return {item["item_key"]: item for tab in ("fresh", "stock", "long_life") for item in data[tab]}


def _plan_week(client: TestClient, monday: date, today: date) -> None:
    query = f"today={today}&week={monday}"
    assert client.post(f"/api/plan/proposals?{query}").status_code == 200
    accepted = client.post(f"/api/plan/proposals/accept?{query}")
    assert accepted.status_code == 200, accepted.text


def _shop(client: TestClient, today: date) -> dict[str, Any]:
    """ "Controlla" answered item by item ("ce l'ho", "da comprare", …), then "Ho fatto la
    spesa" with everything to buy but the first item (not found)."""
    data = _shopping(client, today)
    for n, item in enumerate(data["check"]):
        body = {"key": item["key"], "answer": "have" if n % 2 == 0 else "to_buy"}
        response = client.post(f"/api/shopping/check?today={today}", json=body)
        assert response.status_code == 201, response.text
        data = response.json()
    bought = [{"key": item["key"]} for item in _to_buy(data)[1:]]
    response = client.post(f"/api/shopping/bulk-purchase?today={today}", json={"items": bought})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def test_collaudo_demo_weeks_keep_check_short_and_buy_what_the_meals_used(
    client: TestClient,
) -> None:
    """The collaudo of FIX-17: a new database, "Carica dati di esempio" on Monday 1 March
    2027, Proponimi → Accetta tutto, "Controlla" answered and "Ho fatto la spesa"; the meals
    are counted in silence and the cards ignored; then the following weeks the same way.
    Before D16 the second Monday had 28 items in "Controlla" and 1 to buy."""
    assert client.post(f"/api/demo?today={COLLAUDO_MONDAY}").status_code == 200
    _plan_week(client, COLLAUDO_MONDAY, COLLAUDO_MONDAY)
    _shop(client, COLLAUDO_MONDAY)

    for week in (1, 2):
        monday = COLLAUDO_MONDAY + timedelta(weeks=week)
        _plan_week(client, monday, monday - timedelta(days=1))  # on Sunday
        data = _shopping(client, monday)
        check = {item["key"] for item in data["check"]}
        to_buy = {item["key"] for item in _to_buy(data)}
        states = _pantry(client, monday)

        assert len(check) <= CHECK_ROOM, (week, sorted(check))
        # What the meals of the week before used up is to buy, not in "Controlla": every
        # product of the list at zero or below its need by the counted meals alone.
        emptied = {
            key
            for key in check | to_buy
            if key in states
            and states[key]["amount"] == 0
            and states[key]["answer"] is None
            and "unknown_use" not in states[key]["reasons"]
            and not states[key]["is_stock"]
        }
        assert len(emptied) >= 10, (week, sorted(emptied))
        assert emptied <= to_buy, (week, sorted(emptied & check))
        assert len(to_buy) > len(check), (week, sorted(check), sorted(to_buy))
        # Never "finito" without an answer.
        assert all(s["status"] != "finito" or s["answer"] == "finished" for s in states.values())
        _shop(client, monday)
