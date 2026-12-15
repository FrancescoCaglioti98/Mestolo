"""Wave-8 verifier (CLAUDE.md, "Verifica di fine ondata", point 7): adversarial tests on
the pantry **through the real API** of the wave (T52 cooking mode, T32 barcode) and of
FIX-14 (an undone "finito" puts the product back as it was).

PIANO.md §1 and §4.8: "in doubt the estimate is lower, never higher", and a product never
becomes "finito" without an explicit answer. Each test tries to make the pantry trust a
product more than is safe, passing only through ``/api/recipes``, ``/api/plan``,
``/api/cooking``, ``/api/barcodes``, ``/api/pantry`` and ``/api/shopping`` with the
client's ``today`` (Open Food Facts is a fake client, never the network):

1. a meal of the plan cooked with the cooking mode for more servings (D13) counts once,
   with the servings cooked, on the day and on the next days; a second "Cucina ora" of
   the same recipe that day is a second use, never attached to the cooked meal again;
2. a cooking left before "Fine" does not stop the planned meal from counting by itself
   when its day passes;
3. the final card of a cooking outside the plan: a fresh product added with the barcode
   (package and expiry date), tapped "finito" and undone, is exactly as before the tap —
   expiry date included (FIX-14 on the T52 card) — and is never "finito";
4. a code recognized on the wrong catalog entry ("Riso soffiato" → rice) and corrected
   once by the user never feeds the rice again: the code stays associated with the
   user's choice; reading the same code twice never estimates more than the packages.

Week of the tests: Monday 1 to Sunday 7 May 2028.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Mapping
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.api.barcode import off_client_dependency
from app.domain.pantry import MARGIN_MAX
from app.main import create_app
from tests.recipes_helpers import create_recipe

MON = dt.date(2028, 5, 1)
TUE, WED, THU, FRI = (MON + dt.timedelta(days=n) for n in (1, 2, 3, 4))

MOZZARELLA_CODE = "2000320000085"
PUFFED_RICE_CODE = "2000320000092"


class FakeOff:
    """Open Food Facts answering from a dict (never the network); records the codes asked."""

    PRODUCTS: Mapping[str, Mapping[str, object]] = {
        MOZZARELLA_CODE: {"product_name_it": "Mozzarella", "quantity": "125 g"},
        PUFFED_RICE_CODE: {"product_name_it": "Riso soffiato", "quantity": "375 g"},
    }

    def __init__(self) -> None:
        self.asked: list[str] = []

    def fetch(self, barcode: str) -> Mapping[str, object] | None:
        self.asked.append(barcode)
        product = self.PRODUCTS.get(barcode)
        return None if product is None else {"status": 1, "product": dict(product)}


@pytest.fixture
def off() -> FakeOff:
    return FakeOff()


@pytest.fixture
def api(off: FakeOff) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[off_client_dependency] = lambda: off
    with TestClient(app) as test_client:
        yield test_client


# --- helpers -----------------------------------------------------------------------------


def _recipe(client: TestClient, title: str, ingredients: str) -> int:
    recipe = create_recipe(client, title=title, servings=2, ingredients_text=ingredients)
    recipe_id: int = recipe["id"]
    return recipe_id


def _slot(client: TestClient, on: dt.date, meal: str = "dinner") -> dict[str, Any]:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={on}&week={monday}").json()["slots"]
    found: dict[str, Any] = next(
        s for s in slots if s["date"] == on.isoformat() and s["meal"] == meal
    )
    return found


def _plan(client: TestClient, recipe_id: int, on: dt.date, servings: int = 2) -> int:
    slot_id: int = _slot(client, on)["id"]
    body = {"recipe_id": recipe_id, "people": 2, "servings": servings}
    response = client.patch(f"/api/plan/slots/{slot_id}?today={MON}", json=body)
    assert response.status_code == 200, response.text
    return slot_id


def _buy(client: TestClient, key: str, grams: float, today: dt.date = MON) -> None:
    body = {"ingredient_id": key, "quantity": {"amount": grams, "unit": "g"}}
    response = client.post(f"/api/pantry/products?today={today}", json=body)
    assert response.status_code == 201, response.text


def _product(client: TestClient, key: str, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _amount(client: TestClient, key: str, today: dt.date) -> float:
    state = _product(client, key, today)
    _not_finished(state)
    assert state["amount"] is not None, state
    return float(state["amount"])


def _not_finished(state: dict[str, Any]) -> None:
    assert state["status"] != "finito" and state["answer"] is None, state


def _plan_meal(client: TestClient, recipe_id: int, today: dt.date) -> Any:
    response = client.get(f"/api/cooking/plan-meal?today={today}&recipe_id={recipe_id}")
    assert response.status_code == 200, response.text
    return response.json()["slot"]


def _finish(
    client: TestClient, recipe_id: int, servings: int, today: dt.date, slot_id: int | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {"recipe_id": recipe_id, "servings": servings}
    if slot_id is not None:
        body["slot_id"] = slot_id
    response = client.post(f"/api/cooking/finish?today={today}", json=body)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _list_keys(client: TestClient, today: dt.date) -> set[str]:
    """The keys of "Controlla prima di uscire" and of the items to buy."""
    response = client.get(f"/api/shopping?today={today}")
    assert response.status_code == 200, response.text
    data = response.json()
    buy = {item["key"] for aisle in data["aisles"] for item in aisle["items"]}
    return {item["key"] for item in data["check"]} | buy


def _lookup(client: TestClient, code: str) -> dict[str, Any]:
    response = client.get(f"/api/barcodes/{code}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _scan_add(client: TestClient, code: str, body: dict[str, Any], today: dt.date) -> None:
    response = client.post(f"/api/barcodes/{code}/pantry?today={today}", json=body)
    assert response.status_code == 201, response.text


# --- 1. a plan meal cooked for more servings, then the same recipe again -------------------


def test_a_cooked_plan_meal_counts_once_with_the_servings_cooked(api: TestClient) -> None:
    risotto = _recipe(api, "Risotto della verifica 8", "200 g di riso\nprezzemolo q.b.")
    _buy(api, "rice", 1000)
    dinner = _plan(api, risotto, MON)

    # "Cucina ora" from the recipe page belongs to today's dinner; one guest more: 3.
    assert _plan_meal(api, risotto, MON)["id"] == dinner
    card = _finish(api, risotto, 3, MON, slot_id=dinner)
    assert card["slot_id"] == dinner and card["session_id"] is None
    monday = _amount(api, "rice", MON)
    # The dose cooked (300 g), never the planned one (200 g): margin ≥ 1, ≤ MARGIN_MAX.
    assert 1000 - 300 * MARGIN_MAX <= monday <= 1000 - 300

    # The next days: the same single use (cooked_at and "the day has passed" are one meal).
    for today in (TUE, WED):
        assert _amount(api, "rice", today) == monday, today

    # The same evening a second "Cucina ora" of the recipe: the dinner is cooked, so it is
    # a cooking outside the plan, and a second use (never folded into the dinner).
    assert _plan_meal(api, risotto, MON) is None
    second = _finish(api, risotto, 2, MON)
    assert second["slot_id"] is None and second["session_id"] is not None
    again = _amount(api, "rice", MON)
    assert again <= monday - 200
    assert _amount(api, "rice", TUE) == again
    assert _slot(api, MON)["servings"] == 3


# --- 2. a cooking left before "Fine" -----------------------------------------------------


def test_an_abandoned_cooking_does_not_stop_the_planned_meal_from_counting(
    api: TestClient,
) -> None:
    risotto = _recipe(api, "Risotto abbandonato della verifica 8", "200 g di riso")
    _buy(api, "rice", 1000)
    dinner = _plan(api, risotto, MON)

    # The cooking mode is opened (it reads the plan meal and the scaled recipe) and left.
    assert _plan_meal(api, risotto, MON)["id"] == dinner
    response = api.get(f"/api/recipes/{risotto}?today={MON}&servings=4")
    assert response.status_code == 200, response.text
    assert _slot(api, MON)["cooked_at"] is None
    assert _amount(api, "rice", MON) == 1000

    # Tuesday: the dinner counts by itself, with its planned servings.
    assert _amount(api, "rice", TUE) <= 1000 - 200


# --- 3. FIX-14 on the final card of a cooking outside the plan ---------------------------


def test_a_finished_tap_undone_on_an_off_plan_card_keeps_the_barcode_expiry(
    api: TestClient,
) -> None:
    caprese = _recipe(api, "Caprese fuori piano della verifica 8", "125 g di mozzarella")
    friday = _recipe(api, "Pizza del venerdì della verifica 8", "125 g di mozzarella")
    _plan(api, friday, FRI)

    # Monday: a mozzarella bought outside the list, read with the barcode: 125 g (the
    # package proposed by OFF) expiring on Wednesday.
    found = _lookup(api, MOZZARELLA_CODE)
    assert found["ingredient"]["id"] == "mozzarella"
    assert found["quantity"] == {"amount": 125, "unit": "g"}
    body = {
        "ingredient_id": "mozzarella",
        "quantity": found["quantity"],
        "expires_on": WED.isoformat(),
    }
    _scan_add(api, MOZZARELLA_CODE, body, MON)

    # Monday evening: "Cucina ora" of a recipe not in the plan, for 2.
    assert _plan_meal(api, caprese, MON) is None
    card = _finish(api, caprese, 2, MON)
    session_id = card["session_id"]
    assert session_id is not None
    assert "mozzarella" in {chip["item_key"] for chip in card["fresh"]}, card["fresh"]
    base = f"/api/cooking/sessions/{session_id}/card"
    assert api.put(f"{base}/verdict?today={MON}", json={"verdict": "liked"}).status_code == 200
    before = _product(api, "mozzarella", MON)
    assert before["expires_on"] == WED.isoformat()

    # A tap on the chip by mistake, then "Annulla".
    url = f"{base}/fresh/finished?today={MON}&key=mozzarella"
    assert api.post(url).status_code == 200
    assert api.delete(url).status_code == 200

    after = _product(api, "mozzarella", MON)
    keys = ("amount", "status", "confidence", "reasons", "expires_on", "answer")
    assert {k: after[k] for k in keys} == {k: before[k] for k in keys}
    # Thursday: expired (Wednesday), never "finito", and checked before Friday's pizza.
    thursday = _product(api, "mozzarella", THU)
    _not_finished(thursday)
    assert thursday["expires_on"] == WED.isoformat()
    assert thursday["status"] not in ("in_casa", "ok"), thursday
    # In the list before Friday's pizza: emptied by the counted caprese (and past its
    # expiry date) it is to buy (D16 and D17 (a)); without D16 it is in "Controlla".
    assert "mozzarella" in _list_keys(api, THU)


# --- 4. a code on the wrong catalog entry, corrected once; the same code twice -----------


def test_a_wrong_recognition_corrected_once_never_feeds_the_catalog_product_again(
    api: TestClient, off: FakeOff
) -> None:
    _buy(api, "rice", 1000)
    rice = _amount(api, "rice", MON)

    # The parser puts "Riso soffiato" (a breakfast cereal) on the rice: the user sees
    # "Riso" in the sheet and taps "Cambia", adding it with its own name.
    first = _lookup(api, PUFFED_RICE_CODE)
    assert first["name"] == "Riso soffiato"
    label = {"label": "Riso soffiato", "quantity": {"amount": 375, "unit": "g"}}
    _scan_add(api, PUFFED_RICE_CODE, label, MON)
    assert _amount(api, "rice", MON) == rice

    # Tuesday: the same code again. The choice of Monday comes back without OFF.
    second = _lookup(api, PUFFED_RICE_CODE)
    assert second["ingredient"] is None and second["name"] == "Riso soffiato", second
    assert off.asked == [PUFFED_RICE_CODE]
    _scan_add(api, PUFFED_RICE_CODE, label, TUE)
    assert _amount(api, "rice", TUE) == rice
    # Two packages read: never more than the two packages (P5).
    assert _amount(api, "riso soffiato", TUE) <= 2 * 375
