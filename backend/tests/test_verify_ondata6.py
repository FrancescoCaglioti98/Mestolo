"""Wave-6 verifier (CLAUDE.md, "Verifica di fine ondata", point 7): adversarial tests on
the pantry **through its real API** (T31 on top of T30 and T20).

PIANO.md §1 and §4.8: "in doubt the estimate is lower, never higher", and a product never
becomes "finito" without an explicit answer. Each test tries to make the pantry trust
an amount more than is safe, passing only through ``/api/recipes``, ``/api/plan`` and
``/api/pantry`` with the client's ``today``:

1. a done meal whose dose cannot be converted into the product unit (a jar, glasses of
   rice) never keeps the estimate trusted, and a recipe that mixes a known and an
   unknown dose scales the known part **and** lowers the confidence;
2. a free-text product (no catalog entry, no shelf life of its own) bought with a
   quantity never stays "in casa" past ``TEXT_PRODUCT_SHELF_LIFE_DAYS`` and never
   becomes "finito" by itself, even after weeks;
3. a typical stock confirmed with one tap ("ce l'ho" without a quantity) is not trusted
   forever: after weeks without the app its confidence is low (to "Controlla");
4. "ce l'ho" tapped again and again on an estimate at zero cannot push the margin under
   1.0: the next meal still removes at least its dose;
5. editing the recipe of a meal already done (a smaller dose, more servings) is not new
   information about the product: it must not raise the estimate.

Week of the tests: Monday 14 to Sunday 20 December 2026.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.domain.pantry import INITIAL_MARGIN, MARGIN_MIN, MEDIUM_DAYS, TEXT_PRODUCT_SHELF_LIFE_DAYS
from app.models.pantry import PantryProduct
from tests.recipes_helpers import create_recipe

MON = dt.date(2026, 12, 14)
TUE, WED, THU = (MON + dt.timedelta(days=n) for n in (1, 2, 3))


def _day(day: dt.date, days: int) -> dt.date:
    return day + dt.timedelta(days=days)


def _product(client: TestClient, key: str, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _add(client: TestClient, body: dict[str, Any], today: dt.date = MON) -> dict[str, Any]:
    response = client.post(f"/api/pantry/products?today={today}", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def _event(client: TestClient, key: str, body: dict[str, Any], today: dt.date) -> dict[str, Any]:
    response = client.post(f"/api/pantry/product/events?today={today}&key={quote(key)}", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def _plan(client: TestClient, recipe_id: int, on: dt.date, servings: int = 4) -> int:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={MON}&week={monday}").json()["slots"]
    slot_id: int = next(
        s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == "dinner"
    )
    response = client.patch(
        f"/api/plan/slots/{slot_id}?today={MON}",
        json={"recipe_id": recipe_id, "people": servings, "servings": servings},
    )
    assert response.status_code == 200, response.text
    return slot_id


def _recipe(client: TestClient, ingredients: str, servings: int = 2) -> int:
    recipe = create_recipe(
        client, title="Riso della verifica 6", servings=servings, ingredients_text=ingredients
    )
    assert all(line["ingredient_id"] == "rice" for line in recipe["ingredients"]), recipe
    recipe_id: int = recipe["id"]
    return recipe_id


def _rice_bought(client: TestClient, grams: float = 1000, today: dt.date = MON) -> None:
    _add(client, {"ingredient_id": "rice", "quantity": {"amount": grams, "unit": "g"}}, today)


def _margin(key: str) -> float:
    with Session(get_engine()) as session:
        row = session.exec(select(PantryProduct).where(PantryProduct.item_key == key)).one()
        return row.margin


# --- 1. doses that do not convert ----------------------------------------------------------


@pytest.mark.parametrize("line", ["1 barattolo di riso", "2 bicchieri di riso"])
def test_an_unconvertible_dose_of_a_done_meal_never_keeps_the_estimate_trusted(
    client: TestClient, line: str
) -> None:
    _rice_bought(client)
    _plan(client, _recipe(client, line), MON)
    before = _product(client, "rice", MON)
    assert (before["amount"], before["confidence"]) == (1000, "high")
    after = _product(client, "rice", TUE)  # Monday's dinner is done
    assert after["amount"] is None or after["amount"] <= 1000
    assert after["confidence"] == "low", after  # better to ask than to invent (rule 2)
    assert "unknown_use" in after["reasons"]
    assert after["status"] != "finito" and after["answer"] is None


def test_a_mixed_dose_scales_the_known_part_and_lowers_the_confidence(
    client: TestClient,
) -> None:
    _rice_bought(client)
    # For 2, planned for 4: 400 g known + a jar that does not convert.
    _plan(client, _recipe(client, "200 g di riso\n1 barattolo di riso"), MON)
    after = _product(client, "rice", TUE)
    assert after["amount"] is not None
    assert after["amount"] <= 1000 - 400 + 1e-6  # at least the known dose is gone
    assert after["confidence"] == "low"


# --- 2. free-text products -----------------------------------------------------------------


def test_a_free_text_product_does_not_stay_at_home_past_its_prudent_shelf_life(
    client: TestClient,
) -> None:
    item = _add(client, {"label": "Burrata di Andria", "quantity": {"amount": 2, "unit": "piece"}})
    key = item["item_key"]
    assert (item["ingredient_id"], item["status"], item["amount"]) == (None, "in_casa", 2)
    expired = _product(client, key, _day(MON, TEXT_PRODUCT_SHELF_LIFE_DAYS))
    assert expired["status"] == "incerto" and expired["confidence"] == "low", expired
    for days in (30, 90, 400):  # weeks and months without the app: never "finito" alone
        later = _product(client, key, _day(MON, days))
        assert later["status"] == "incerto" and later["answer"] is None, later
        assert later["amount"] is None or later["amount"] <= 2


# --- 3. a typical stock confirmed with one tap -------------------------------------------


def test_a_stock_confirmed_with_one_tap_is_not_trusted_after_weeks_without_the_app(
    client: TestClient,
) -> None:
    response = client.post(
        f"/api/pantry/stock-proposal/confirm?today={MON}", json={"ingredient_id": "salt"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["confidence"] == "medium"
    stale = _product(client, "salt", _day(MON, MEDIUM_DAYS + 1))
    assert stale["confidence"] == "low" and stale["status"] != "finito", stale
    assert "stale" in stale["reasons"]


# --- 4. "ce l'ho" again and again -----------------------------------------------------------


def test_have_tapped_many_times_on_a_zero_estimate_keeps_the_margin_at_least_one(
    client: TestClient,
) -> None:
    recipe_id = _recipe(client, "200 g di riso")
    _rice_bought(client, 400)
    _plan(client, recipe_id, MON)  # 400 g x 1.15: the estimate is at zero on Tuesday
    zero = _product(client, "rice", TUE)
    assert (zero["amount"], zero["status"], zero["confidence"]) == (0, "basso", "low")
    for _ in range(30):  # no meal until Sunday: each "ce l'ho" sees a zero estimate
        _event(client, "rice", {"type": "have"}, TUE)
    assert MARGIN_MIN <= _margin("rice") < INITIAL_MARGIN

    _rice_bought(client, 1000, today=WED)
    _plan(client, recipe_id, WED)
    after = _product(client, "rice", THU)
    assert after["amount"] is not None and after["amount"] <= 1000 - 400 + 1e-6
    assert after["status"] != "finito"


# --- 5. the recipe of a done meal edited afterwards ----------------------------------------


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


@pytest.mark.xfail(
    strict=True,
    reason=(
        "wave-6 verifier, T31: the uses of done meals are re-derived from the recipe's "
        "current lines and servings (services/pantry.py _planned_meals), so editing the "
        "recipe after the meal raises the estimate (540 g -> 770 g of rice)"
    ),
)
@pytest.mark.parametrize(
    "changes",
    [
        {"ingredients_text": "100 g di riso"},  # "next time less rice"
        {"servings": 4},  # the imported servings corrected: the same text, half the dose
    ],
    ids=["smaller-dose", "more-servings"],
)
def test_editing_the_recipe_of_a_done_meal_does_not_raise_the_estimate(
    client: TestClient, changes: dict[str, Any]
) -> None:
    recipe_id = _recipe(client, "200 g di riso")
    _rice_bought(client)
    _plan(client, recipe_id, MON)
    eaten = _product(client, "rice", TUE)["amount"]
    assert eaten == pytest.approx(1000 - 400 * INITIAL_MARGIN)

    _put_recipe(client, recipe_id, TUE, **changes)
    # Nothing came back into the pantry: Monday's dinner used what it used.
    assert _product(client, "rice", TUE)["amount"] <= eaten + 1e-6
