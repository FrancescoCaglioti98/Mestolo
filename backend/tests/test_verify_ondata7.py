"""Wave-7 verifier (CLAUDE.md, "Verifica di fine ondata", point 7): adversarial tests on
the pantry **through the real API** of the wave (T41 shopping list, T50 meal cards) on
top of T31 and FIX-12 (D11).

PIANO.md §1 and §4.8: "in doubt the estimate is lower, never higher", and a product never
becomes "finito" without an explicit answer. Each test tries to make the pantry trust a
product more than is safe, passing only through ``/api/recipes``, ``/api/plan``,
``/api/pantry``, ``/api/cards`` and ``/api/shopping`` with the client's ``today``:

1. a fresh chip tapped "finito" on a card and then undone must leave the product exactly
   as it was: its hand-written expiry date included (otherwise, once expired, it stays
   "in casa" instead of "incerto");
2. a recipe edited after the meal (D11) does not take back the ignored card: the fresh
   product the meal used still becomes "incerto", and the long-life product is still
   scaled by the dose it was cooked with;
3. a fresh product made "incerto" by an ignored card stays uncertain (and in "Controlla")
   when it is ticked and the tick undone, and when "Ho fatto la spesa" leaves it out;
4. an unrecognized item (D10) is never trusted "in casa" after a done meal used it, also
   after a "ce l'ho" and a second meal, and is never "finito" nor "da comprare" without an
   explicit answer.

Week of the tests: Monday 6 to Sunday 12 December 2027.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.domain.shopping import UNRECOGNIZED_RULE
from tests.recipes_helpers import create_recipe

MON = dt.date(2027, 12, 6)
TUE, WED, THU, FRI, SAT = (MON + dt.timedelta(days=n) for n in (1, 2, 3, 4, 5))


def _recipe(client: TestClient, title: str, ingredients: str) -> int:
    recipe = create_recipe(client, title=title, servings=2, ingredients_text=ingredients)
    recipe_id: int = recipe["id"]
    return recipe_id


def _plan(client: TestClient, recipe_id: int, on: dt.date, meal: str = "dinner") -> int:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={MON}&week={monday}").json()["slots"]
    slot_id: int = next(s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == meal)
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2}
    response = client.patch(f"/api/plan/slots/{slot_id}?today={MON}", json=body)
    assert response.status_code == 200, response.text
    return slot_id


def _add(client: TestClient, body: dict[str, Any], today: dt.date = MON) -> None:
    response = client.post(f"/api/pantry/products?today={today}", json=body)
    assert response.status_code == 201, response.text


def _product(client: TestClient, key: str, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _list(client: TestClient, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/shopping?today={today}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _shop(
    client: TestClient, method: str, path: str, today: dt.date, body: Any = None
) -> dict[str, Any]:
    response = client.request(method, f"/api/shopping{path}?today={today}", json=body)
    assert response.status_code in (200, 201), response.text
    data: dict[str, Any] = response.json()
    return data


def _check_keys(data: dict[str, Any]) -> set[str]:
    return {item["key"] for item in data["check"]}


def _buy_keys(data: dict[str, Any]) -> set[str]:
    return {item["key"] for group in data["aisles"] for item in group["items"]}


def _cart(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in data["cart"]}


def _put_recipe(client: TestClient, recipe_id: int, today: dt.date, **changes: Any) -> None:
    current = client.get(f"/api/recipes/{recipe_id}?today={today}").json()
    body = {
        "title": current["title"],
        "category": current["category"],
        "servings": current["servings"],
        "tags": current["tags"],
        "ingredients_text": current["ingredients_text"],
        "steps_text": current["steps_text"],
        **changes,
    }
    response = client.put(f"/api/recipes/{recipe_id}?today={today}", json=body)
    assert response.status_code == 200, response.text


def _not_finished(state: dict[str, Any]) -> None:
    assert state["status"] != "finito" and state["answer"] is None, state


# --- 1. a card tap undone ------------------------------------------------------------------


def _mozzarella_dinner(client: TestClient) -> int:
    """Monday: mozzarella bought without a quantity, expiring on Wednesday (its shelf life,
    5 days, lasts until Saturday); Monday's dinner uses it; Friday's needs it again."""
    recipe = _recipe(client, "Caprese della verifica 7", "mozzarella q.b.")
    _add(client, {"ingredient_id": "mozzarella", "expires_on": WED.isoformat()})
    _plan(client, recipe, FRI)
    return _plan(client, recipe, MON)


def test_without_the_tap_an_expired_mozzarella_is_uncertain_and_checked(
    client: TestClient,
) -> None:
    """The reference for the next test: 👍 on Tuesday, nothing tapped."""
    dinner = _mozzarella_dinner(client)
    response = client.put(f"/api/cards/{dinner}/verdict?today={TUE}", json={"verdict": "liked"})
    assert response.status_code == 200, response.text
    state = _product(client, "mozzarella", THU)
    assert state["status"] == "incerto" and "expired" in state["reasons"], state
    assert "mozzarella" in _check_keys(_list(client, THU))


@pytest.mark.xfail(
    strict=True,
    reason=(
        "wave-7 verifier, T50: a card's 'finito' tap clears pantry_product.expires_on "
        "(services/pantry.py record_event, FINISHED_ANSWERS) and its undo "
        "(services/cards.py undo_fresh) only deletes the event: the expiry date is lost, "
        "so after the expiry the mozzarella stays 'in casa' and leaves 'Controlla'"
    ),
)
def test_a_card_finished_tap_undone_keeps_the_expiry_date(client: TestClient) -> None:
    dinner = _mozzarella_dinner(client)
    response = client.put(f"/api/cards/{dinner}/verdict?today={TUE}", json={"verdict": "liked"})
    assert response.status_code == 200, response.text
    url = f"/api/cards/{dinner}/fresh/finished?today={TUE}&key=mozzarella"
    assert client.post(url).status_code == 200
    assert client.delete(url).status_code == 200  # "Annulla": a tap by mistake

    assert _product(client, "mozzarella", TUE)["expires_on"] == WED.isoformat()
    state = _product(client, "mozzarella", THU)
    _not_finished(state)
    assert state["status"] == "incerto" and "expired" in state["reasons"], state
    assert "mozzarella" in _check_keys(_list(client, THU))


# --- 2. D11 and the ignored card -----------------------------------------------------------


def test_a_recipe_edited_after_the_meal_keeps_its_ignored_card_and_its_dose(
    client: TestClient,
) -> None:
    recipe = _recipe(client, "Riso all'aneto della verifica 7", "aneto q.b.\n300 g di riso")
    _add(client, {"ingredient_id": "dill"})
    _add(client, {"ingredient_id": "rice", "quantity": {"amount": 1000, "unit": "g"}})
    dinner = _plan(client, recipe, MON)
    rice_tuesday = _product(client, "rice", TUE)["amount"]
    assert rice_tuesday is not None and rice_tuesday <= 1000 - 300
    assert "dill" in {
        c["item_key"] for c in client.get(f"/api/cards/{dinner}?today={TUE}").json()["fresh"]
    }

    # Tuesday: "next time without dill and with less rice" — the card is left unanswered.
    _put_recipe(client, recipe, TUE, ingredients_text="100 g di riso")

    for today in (WED, THU):
        dill = _product(client, "dill", today)
        _not_finished(dill)
        assert dill["status"] == "incerto" and "card_ignored" in dill["reasons"], (today, dill)
        rice = _product(client, "rice", today)
        assert rice["amount"] is not None and rice["amount"] <= rice_tuesday, (today, rice)


# --- 3. an uncertain fresh product, ticked and undone, left out of the shopping ------------


def test_an_uncertain_fresh_stays_uncertain_after_an_undone_tick_and_a_bulk_without_it(
    client: TestClient,
) -> None:
    lunch = _recipe(client, "Insalata della verifica 7", "aneto q.b.")
    other = _recipe(client, "Peperonata della verifica 7", "4 peperoni")
    _add(client, {"ingredient_id": "dill"})
    _plan(client, lunch, MON, "lunch")  # its card is ignored: dill "incerto" on Wednesday
    _plan(client, lunch, FRI, "lunch")  # the list needs the dill again
    _plan(client, other, FRI)

    data = _list(client, WED)
    assert "dill" in _check_keys(data)
    _not_finished(_product(client, "dill", WED))

    # A tick by mistake, then "Annulla": back to uncertain, not "in casa".
    data = _shop(client, "POST", "/cart", WED, {"key": "dill"})
    cart_id = _cart(data)["dill"]["purchase"]["cart_id"]
    data = _shop(client, "DELETE", f"/cart/{cart_id}", WED)
    dill = _product(client, "dill", WED)
    _not_finished(dill)
    assert dill["status"] == "incerto" and dill["confidence"] == "low", dill
    assert "dill" in _check_keys(data) and "dill" not in _cart(data)

    # "Ho fatto la spesa" without the dill (not found): it stays uncertain, never finished,
    # and still counts as to buy.
    data = _shop(client, "POST", "/bulk-purchase", WED, {"items": [{"key": "bell_pepper"}]})
    assert "bell_pepper" in _cart(data)
    dill = _product(client, "dill", WED)
    _not_finished(dill)
    assert dill["status"] == "incerto"
    assert "dill" in _check_keys(data)
    for today in (THU, FRI):
        _not_finished(_product(client, "dill", today))
        assert "dill" in _check_keys(_list(client, today)), today


# --- 4. D10: an unrecognized item across several meals --------------------------------------


@pytest.mark.skipif(UNRECOGNIZED_RULE != "until_used_check", reason="D10 (c) only")
def test_an_unrecognized_item_is_never_trusted_after_a_done_meal_nor_finished(
    client: TestClient,
) -> None:
    label = "zrbl della verifica"
    recipe = create_recipe(
        client,
        title="Risotto della verifica 7",
        servings=2,
        ingredients_text=f"200 g di {label}\n2 carote",
    )
    line = recipe["ingredients"][0]
    assert recipe["ingredients"][1]["ingredient_id"] == "carrot"
    assert line["ingredient_id"] is None, line
    for day in (MON, WED, FRI):
        _plan(client, recipe["id"], day)

    data = _list(client, MON)
    key = next(k for k in _buy_keys(data) if label in k)
    _shop(client, "POST", "/cart", MON, {"key": key})  # bought on Monday

    # Monday's dinner may come after the purchase: on Tuesday it is to check, not at home,
    # and not "to buy" without an answer.
    data = _list(client, TUE)
    assert key in _check_keys(data) and key not in _buy_keys(data)
    _shop(client, "POST", "/check", TUE, {"key": key, "answer": "have"})
    assert key not in _check_keys(_list(client, TUE)) | _buy_keys(_list(client, TUE))

    # Wednesday's dinner used it again: Thursday it is to check again.
    data = _list(client, THU)
    assert key in _check_keys(data) and key not in _buy_keys(data)

    # "Ho fatto la spesa" leaving it out (only the carrots): still to check, never
    # finished, until Friday's dinner (the last meal that needs it).
    data = _shop(client, "POST", "/bulk-purchase", THU, {"items": [{"key": "carrot"}]})
    assert "carrot" in _cart(data)
    for today in (THU, FRI):
        _not_finished(_product(client, key, today))
        data = _list(client, today)
        assert key in _check_keys(data) and key not in _buy_keys(data), today
    _not_finished(_product(client, key, SAT))
