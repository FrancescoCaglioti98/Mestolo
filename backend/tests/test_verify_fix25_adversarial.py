"""Verifier of FIX-24…FIX-26: adversarial tests on FIX-25 (PIANO.md §4.8, rules 10-11).

The product's sheet ("Fresco / lunga conservazione", "Scorta sì/no", the expiry date)
is not an answer: no sequence of sheet changes, alone or mixed with a tick and its
"Annulla", may raise the estimate or its confidence, or take a doubt away, without an
answer or a purchase. All through the API, against the real service and estimate.
"""

import datetime as dt
from dataclasses import replace
from datetime import timedelta
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from app.domain.pantry import (
    Event,
    attribute_change_doubt,
    confidence_rank,
    counts_as_to_buy,
    estimate,
    is_in_doubt,
    needs_check,
)
from tests.recipes_helpers import create_recipe
from tests.test_pantry_attribute_change import with_cards
from tests.test_pantry_attribute_change_api import WED, garlic, in_check, setup_garlic
from tests.test_pantry_properties import EPSILON, PROPERTY_SETTINGS, START, Story, stories

THU = WED + dt.timedelta(days=1)


def patch(client: TestClient, key: str, today: dt.date, body: dict[str, Any]) -> dict[str, Any]:
    response = client.patch(f"/api/pantry/product?today={today}&key={quote(key)}", json=body)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def product(client: TestClient, key: str, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def shopping(client: TestClient, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/shopping?today={today}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def checked(client: TestClient, key: str, today: dt.date) -> bool:
    return any(item["key"] == key for item in shopping(client, today)["check"])


def plan_dinner(client: TestClient, recipe_id: int, week: dt.date, on: dt.date) -> None:
    slots = client.get(f"/api/plan?today={week}&week={week}").json()["slots"]
    sid = next(s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == "dinner")
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2}
    response = client.patch(f"/api/plan/slots/{sid}?today={week}", json=body)
    assert response.status_code == 200, response.text


def test_verify_a_chain_of_sheet_changes_never_clears_the_garlic_doubt(
    client: TestClient,
) -> None:
    """Every field of the sheet, one after the other and back, on the collaudo's garlic
    (card ignored, "incerto"): always ``low`` and in "Controlla", never "finito"; the
    same-day "ce l'ho" is still the answer that clears it."""
    setup_garlic(client)
    assert garlic(client, WED)["confidence"] == "low"
    steps: list[dict[str, Any]] = [
        {"kind": "long_life"},
        {"is_stock": True},
        {"expires_on": "2029-12-31"},
        {"is_stock": False},
        {"expires_on": None},
        {"kind": "fresh"},
        {"kind": "long_life", "is_stock": True},
        {"kind": "fresh", "is_stock": False},
        {"kind": "long_life"},
    ]
    for body in steps:
        state = patch(client, "garlic", WED, body)
        assert state["confidence"] == "low", (body, state)
        assert state["status"] != "finito", (body, state)
        assert in_check(client, WED), body
    later = garlic(client, THU)
    assert later["confidence"] == "low" and later["status"] != "finito"
    assert in_check(client, THU)
    response = client.post(
        f"/api/shopping/check?today={THU}", json={"key": "garlic", "answer": "have"}
    )
    assert response.status_code == 201, response.text
    assert garlic(client, THU)["confidence"] != "low"
    assert not in_check(client, THU)


def test_verify_an_expired_product_given_a_new_expiry_stays_to_check(client: TestClient) -> None:
    """Spaghetti expired yesterday: writing a later expiry date (or removing it) is a
    correction of a field, not "I still have them"."""
    mon = dt.date(2028, 12, 11)
    recipe = create_recipe(
        client, title="Spaghetti della verifica", ingredients_text="200 g di spaghetti"
    )
    plan_dinner(client, recipe["id"], mon, mon + timedelta(days=4))
    body = {"ingredient_id": "spaghetti", "quantity": {"amount": 500, "unit": "g"}}
    response = client.post(
        f"/api/pantry/products?today={mon}",
        json={**body, "expires_on": str(mon + timedelta(days=1))},
    )
    assert response.status_code == 201, response.text
    wed = mon + timedelta(days=2)
    before = product(client, "spaghetti", wed)
    assert before["confidence"] == "low" and checked(client, "spaghetti", wed)

    for change in ({"expires_on": "2030-01-31"}, {"expires_on": None}, {"is_stock": True}):
        state = patch(client, "spaghetti", wed, change)
        assert state["confidence"] == "low", (change, state)
        assert checked(client, "spaghetti", wed), change
        for later in (wed + timedelta(days=1), wed + timedelta(days=2)):
            assert product(client, "spaghetti", later)["confidence"] == "low", (change, later)
            assert checked(client, "spaghetti", later), (change, later)


def test_verify_a_stock_with_the_rhythm_due_stays_to_check_through_the_sheet(
    client: TestClient,
) -> None:
    """Coffee bought every week as a stock: on the day the rhythm is due it is in
    "Controlla". "Scorta: no", "Scorta: sì", "Fresco" must not take it out."""
    mon = dt.date(2028, 12, 11)
    for weeks_ago in (2, 1, 0):
        on = mon - timedelta(days=7 * weeks_ago)
        response = client.post(
            f"/api/pantry/products?today={on}",
            json={"ingredient_id": "coffee", "quantity": {"amount": 250, "unit": "g"}},
        )
        assert response.status_code == 201, response.text
    patch(client, "coffee", mon, {"is_stock": True})
    next_mon = mon + timedelta(days=7)
    recipe = create_recipe(
        client, title="Tiramisù della verifica", ingredients_text="10 g di caffè"
    )
    plan_dinner(client, recipe["id"], next_mon, next_mon + timedelta(days=1))
    assert checked(client, "coffee", next_mon)

    for change in ({"is_stock": False}, {"is_stock": True}, {"kind": "fresh"}, {"is_stock": False}):
        state = patch(client, "coffee", next_mon, change)
        assert state["status"] != "finito", (change, state)
        assert checked(client, "coffee", next_mon), (change, state)
        assert checked(client, "coffee", next_mon + timedelta(days=1)), change


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Verifier FIX-24…26: the kept doubt is decided only by comparing the estimate "
        "just before and just after the change. A same-day tick (an alignment) hides the "
        "card's doubt at that moment; after the kind change, its 'Annulla' removes the "
        "purchase and the garlic, now long-life, is 'C'è' (ok/medium) with no answer; "
        "it stays in 'Controlla' only because its amount is unknown."
    ),
)
def test_verify_kind_changed_between_a_tick_and_its_undo_keeps_the_doubt(
    client: TestClient,
) -> None:
    setup_garlic(client)
    assert garlic(client, WED)["confidence"] == "low" and in_check(client, WED)
    response = client.post(f"/api/shopping/cart?today={WED}", json={"key": "garlic"})
    assert response.status_code == 201, response.text
    cart = next(item for item in response.json()["cart"] if item["key"] == "garlic")
    patch(client, "garlic", WED, {"kind": "long_life"})  # in casa now: nothing to keep
    response = client.delete(f"/api/shopping/cart/{cart['purchase']['cart_id']}?today={WED}")
    assert response.status_code == 200, response.text
    state = garlic(client, WED)
    assert state["confidence"] == "low", state
    assert in_check(client, WED)


# --- domain: a chain of changes is never better than the first estimate ----------------

attributes = st.tuples(
    st.sampled_from(["fresh", "long_life"]),
    st.booleans(),
    st.one_of(st.none(), st.integers(min_value=0, max_value=120)),
)


@PROPERTY_SETTINGS
@given(stories(), st.lists(attributes, min_size=2, max_size=5), st.booleans(), st.integers(1, 3000))
def test_verify_a_chain_of_attribute_changes_never_beats_the_original_doubt(
    story: Story,
    chain: list[tuple[str, bool, int | None]],
    card_ignored: bool,
    need_amount: int,
) -> None:
    """Several changes on the same day, each judged against the one before (as the
    service does): at the end the product claims no more than with its first fields."""
    on = story.last_day
    need = float(need_amount)
    cards = (Event("fresh_uncertain", on, None, "card"),) if card_ignored else ()
    uses = list(story.uses)
    first = story.product
    events = list(story.events)
    original = estimate(first, with_cards(first, events, cards), uses, on)
    current = first
    for kind, is_stock, expiry in chain:
        new = replace(
            current,
            kind=kind,  # type: ignore[arg-type]
            is_stock=is_stock,
            expires_on=None if expiry is None else START + timedelta(days=expiry),
        )
        before = estimate(current, with_cards(current, events, cards), uses, on)
        after = estimate(new, with_cards(new, events, cards), uses, on)
        kept = attribute_change_doubt(before, after, need, on)
        if kept is not None:
            events.append(kept)
        current = new
    final = estimate(current, with_cards(current, events, cards), uses, on)
    assert confidence_rank(final.confidence) <= confidence_rank(original.confidence), (
        original,
        final,
    )
    if is_in_doubt(original):
        assert is_in_doubt(final), (original, final)
    if counts_as_to_buy(needs_check(original, need)):
        assert counts_as_to_buy(needs_check(final, need)), (original, final)
    if original.amount is not None and final.confidence != "low":
        assert final.amount is not None and final.amount <= original.amount + EPSILON
    assert final.status != "finito" or original.status == "finito"
