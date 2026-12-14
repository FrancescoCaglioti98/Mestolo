"""D15 (b) (PIANO.md §0, FIX-16): the rhythm question pauses after "Abbastanza" / "ce l'ho".

A stock whose purchase rhythm is due is asked about in the home (§4.8 rule 12). After an
explicit "Abbastanza" or "ce l'ho" (from the home, from "Controlla prima di uscire" or
from the pantry) the home does not ask about it again for ``RHYTHM_QUESTION_PAUSE_DAYS``
days. Nothing else changes: the rhythm counts from the last purchase, so the stock stays
in "Controlla prima di uscire"; the estimate and the confidence do not move; "Sta finendo"
and "Finito" are not "Abbastanza"; the questions about today's and tomorrow's meals are
never paused.
"""

import datetime as dt
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.domain import pantry
from app.domain.catalog import UsualPackage
from app.domain.pantry import (
    INITIAL_MARGIN,
    MAX_URGENT,
    RHYTHM_QUESTION_PAUSE_DAYS,
    Event,
    EventSource,
    EventType,
    PantryState,
    Product,
    Reason,
    Use,
    estimate,
    needs_check,
    rhythm_question_paused,
    urgent_questions,
)
from tests.test_pantry_properties import PROPERTY_SETTINGS, Story, not_more_state, stories

MONDAY = date(2026, 12, 14)
#: Purchases every 10 days: the rhythm is due from day 9 (0.9 x 10).
DUE = 9


def day(offset: int) -> date:
    return MONDAY + timedelta(days=offset)


def stock(item_key: str = "coffee") -> Product:
    return Product(
        item_key=item_key,
        kind="long_life",
        is_stock=True,
        unit="g",
        margin=INITIAL_MARGIN,
        shelf_life_days=365,
        usual_package=UsualPackage(250, "g"),
    )


def history() -> list[Event]:
    return [Event("purchase", day(offset), 250, "list") for offset in (-20, -10, 0)]


def asked(
    product: Product, events: list[Event], on: date, uses: tuple[Use, ...] = ()
) -> list[tuple[str, Reason]]:
    state = estimate(product, events, uses, on)
    return [(q.item_key, q.reason) for q in urgent_questions({}, {}, {product.item_key: state}, on)]


# --- the pause -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "source"),
    [
        ("enough", "question"),  # "Abbastanza" in the home
        ("have", "check"),  # "ce l'ho" in "Controlla prima di uscire"
        ("have", "manual"),  # "Ce l'ho" in the pantry page
    ],
)
def test_rhythm_question_does_not_come_back_for_six_days_and_returns_on_the_seventh(
    answer: EventType, source: EventSource
) -> None:
    coffee = stock()
    assert asked(coffee, history(), day(DUE)) == [("coffee", Reason.RHYTHM_DUE)]
    events = [*history(), Event(answer, day(DUE), None, source)]

    for after in range(1, RHYTHM_QUESTION_PAUSE_DAYS):
        on = day(DUE + after)
        assert estimate(coffee, events, [], on).rhythm_due  # still due by the rhythm…
        assert asked(coffee, events, on) == [], after  # …but not asked during the pause
    back = day(DUE + RHYTHM_QUESTION_PAUSE_DAYS)
    assert asked(coffee, events, back) == [("coffee", Reason.RHYTHM_DUE)]


def test_pause_counts_from_the_day_of_the_answer() -> None:
    # RHYTHM_QUESTION_PAUSE_DAYS = 7 (D15) is checked with the other constants in test_pantry.
    state = estimate(
        stock(), [*history(), Event("enough", day(DUE), None, "question")], [], day(DUE)
    )
    assert state.confirmed_on == day(DUE)
    assert rhythm_question_paused(state, day(DUE + 6))
    assert not rhythm_question_paused(state, day(DUE + 7))


@pytest.mark.parametrize("answer", ["running_low", "finished", "to_buy"])
def test_running_low_or_finished_do_not_start_the_pause(answer: EventType) -> None:
    coffee = stock()
    events = [*history(), Event(answer, day(DUE), None, "question")]
    state = estimate(coffee, events, [], day(DUE + 1))
    assert state.confirmed_on is None
    assert not rhythm_question_paused(state, day(DUE + 1))
    assert needs_check(state, 0) == "buy"  # an explicit answer: it is bought


def test_running_low_after_enough_ends_the_pause() -> None:
    coffee = stock()
    events = [
        *history(),
        Event("enough", day(DUE), None, "question"),
        Event("running_low", day(DUE + 2), None, "manual"),
    ]
    state = estimate(coffee, events, [], day(DUE + 3))
    assert state.confirmed_on is None
    assert needs_check(state, 0) == "buy"


def test_purchase_during_the_pause_restarts_the_rhythm_normally() -> None:
    coffee = stock()
    events = [
        *history(),
        Event("enough", day(DUE), None, "question"),
        Event("purchase", day(DUE + 3), 250, "list"),
    ]
    # Purchases on days -20, -10, 0, 12: the rhythm stays 10 days, due again from day 21.
    for on in range(DUE + 3, 21):
        state = estimate(coffee, events, [], day(on))
        assert not state.rhythm_due and state.confirmed_on is None
        assert asked(coffee, events, day(on)) == []
    assert asked(coffee, events, day(21)) == [("coffee", Reason.RHYTHM_DUE)]


def test_stock_stays_in_controlla_during_the_pause_and_the_estimate_does_not_rise() -> None:
    coffee = stock()
    answered = [*history(), Event("enough", day(DUE), None, "question")]
    at_answer = estimate(coffee, answered, [], day(DUE))
    previous = at_answer
    for after in range(RHYTHM_QUESTION_PAUSE_DAYS + 1):
        state = estimate(coffee, answered, [], day(DUE + after))
        assert needs_check(state, 0) == "check", after  # "Controlla prima di uscire"
        assert not_more_state(state, previous)
        previous = state


def test_needed_soon_questions_are_not_paused() -> None:
    # Rice is a stock with its rhythm due, answered "Abbastanza" on day 9; the meal of day
    # 9 uses most of it and tomorrow's meal needs more: the home asks again on day 10.
    rice = stock("rice")
    events = [*history(), Event("enough", day(DUE), 300, "question")]
    uses = (Use(day(DUE), 200),)
    state = estimate(rice, events, uses, day(DUE + 1))
    assert rhythm_question_paused(state, day(DUE + 1))
    questions = urgent_questions({"rice": state}, {"rice": 150.0}, {"rice": state}, day(DUE + 1))
    assert [(q.item_key, q.reason) for q in questions] == [("rice", Reason.NEEDED_SOON)]


def test_estimate_zero_question_is_not_paused() -> None:
    # After "ce l'ho" a done meal brings the estimate to zero again: new information,
    # asked as "estimate_zero" even during the rhythm pause (docs/DECISIONI.md, FIX-16).
    coffee = stock()
    events = [*history(), Event("have", day(DUE), 100, "check")]
    uses = (Use(day(DUE + 1), 300),)
    state = estimate(coffee, events, uses, day(DUE + 2))
    assert rhythm_question_paused(state, day(DUE + 2)) and state.status == "basso"
    assert asked(coffee, events, day(DUE + 2), uses) == [("coffee", Reason.ESTIMATE_ZERO)]


def test_paused_products_leave_room_but_never_more_than_two_questions() -> None:
    products = {key: stock(key) for key in ("a", "b", "c", "d", "e")}
    states: dict[str, PantryState] = {}
    for key, product in products.items():
        events = history()
        if key in ("a", "b"):
            events.append(Event("enough", day(DUE), None, "question"))
        states[key] = estimate(product, events, [], day(DUE + 1))
    questions = urgent_questions(states, {}, states, day(DUE + 1))
    assert len(questions) == MAX_URGENT
    assert [q.item_key for q in questions] == ["c", "d"]


# --- property: the pause is only about the question ------------------------------------------


@PROPERTY_SETTINGS
@given(stories(), st.integers(min_value=0, max_value=60))
def test_pause_never_raises_the_estimate_nor_the_confidence(story: Story, later: int) -> None:
    """With and without the pause, estimate, confidence, status and list decision are equal;
    a paused stock with its rhythm due is still checked before shopping."""
    on = story.last_day + timedelta(days=later)
    with_pause = estimate(story.product, story.events, story.uses, on)
    original = pantry.RHYTHM_QUESTION_PAUSE_DAYS
    try:
        pantry.RHYTHM_QUESTION_PAUSE_DAYS = 0
        without_pause = estimate(story.product, story.events, story.uses, on)
        assert not rhythm_question_paused(without_pause, on)
    finally:
        pantry.RHYTHM_QUESTION_PAUSE_DAYS = original
    assert with_pause.amount == without_pause.amount
    assert with_pause.confidence == without_pause.confidence
    assert with_pause.status == without_pause.status
    for need in (0.0, None, 100.0):
        assert needs_check(with_pause, need) == needs_check(without_pause, need)
    if with_pause.is_stock and with_pause.rhythm_due and rhythm_question_paused(with_pause, on):
        assert needs_check(with_pause, 0) != "none"


# --- through the API: "ce l'ho" in "Controlla prima di uscire" ---------------------------------

API_MON = dt.date(2028, 10, 2)


def _post(client: TestClient, url: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(url, json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def _check_keys(client: TestClient, today: dt.date) -> set[str]:
    data = client.get(f"/api/shopping?today={today}").json()
    return {item["key"] for item in data["check"]}


def _home_questions(client: TestClient, today: dt.date) -> list[tuple[str, str]]:
    data = client.get(f"/api/home?today={today}").json()
    return [(q["item_key"], q["reason"]) for q in data["questions"]]


def test_have_from_controlla_pauses_the_home_question_and_keeps_the_stock_in_controlla(
    client: TestClient,
) -> None:
    _post(
        client,
        f"/api/pantry/stock-proposal/confirm?today={API_MON - dt.timedelta(days=30)}",
        {"ingredient_id": "coffee"},
    )
    for days_before in (28, 14, 0):
        bought = API_MON - dt.timedelta(days=days_before)
        _post(client, f"/api/pantry/products?today={bought}", {"ingredient_id": "coffee"})
    due = API_MON + dt.timedelta(days=13)  # rhythm 14 days
    assert _home_questions(client, due) == [("coffee", "rhythm_due")]
    assert "coffee" in _check_keys(client, due)

    _post(client, f"/api/shopping/check?today={due}", {"key": "coffee", "answer": "have"})
    for after in range(1, RHYTHM_QUESTION_PAUSE_DAYS):
        on = due + dt.timedelta(days=after)
        assert _home_questions(client, on) == [], after
        assert "coffee" in _check_keys(client, on), after  # until the next purchase
    back = due + dt.timedelta(days=RHYTHM_QUESTION_PAUSE_DAYS)
    assert _home_questions(client, back) == [("coffee", "rhythm_due")]

    # "Sta finendo" from the home is not "Abbastanza": the stock goes to buy, no question.
    key = quote("coffee")
    _post(
        client,
        f"/api/pantry/product/events?today={back}&key={key}",
        {"type": "running_low", "source": "question"},
    )
    assert _home_questions(client, back + dt.timedelta(days=1)) == []
