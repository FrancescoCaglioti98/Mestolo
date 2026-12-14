"""Cooking mode API (T52, ``docs/API.md`` "Modalità cottura (T52)").

The end of a cooking: a meal of the plan gets ``cooked_at`` (and the servings cooked,
D13); a "Cucina ora" outside the plan records a use for the pantry with the servings
cooked and the recipe's dose of that moment (D11) and counts in the statistics. The
adversarial side (PIANO.md §4.8): the estimate goes down by at least the dose cooked,
never up; leaving the cooking mode before the end writes nothing; an ignored final card
never makes a product "finito".
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.domain.pantry import INITIAL_MARGIN, MARGIN_MAX
from app.models.cooking import CookingSession
from app.models.pantry import PantryEvent
from app.models.plan import MealSlot
from app.models.recipes import Rating
from tests.recipes_helpers import create_recipe

MON = dt.date(2028, 4, 3)
TUE, WED = MON + dt.timedelta(days=1), MON + dt.timedelta(days=2)


def tabbouleh(client: TestClient) -> dict[str, Any]:
    """For 2: 100 g of bulgur (long-life, with quantity) and sage "q.b." (fresh chip)."""
    recipe = create_recipe(
        client,
        title="Tabbouleh",
        servings=2,
        ingredients_text="100 g di bulgur\nsalvia q.b.",
        steps_text="Cuocete il bulgur 10 minuti.",
    )
    assert {line["ingredient_id"] for line in recipe["ingredients"]} == {"bulgur", "sage"}
    return recipe


def buy(client: TestClient, key: str, grams: float | None = None, today: dt.date = MON) -> None:
    body: dict[str, Any] = {"ingredient_id": key}
    if grams is not None:
        body["quantity"] = {"amount": grams, "unit": "g"}
    response = client.post(f"/api/pantry/products?today={today}", json=body)
    assert response.status_code == 201, response.text


def product(client: TestClient, key: str, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def finish(
    client: TestClient,
    recipe_id: int,
    servings: int,
    *,
    slot_id: int | None = None,
    today: dt.date = MON,
    status: int = 200,
) -> Any:
    body: dict[str, Any] = {"recipe_id": recipe_id, "servings": servings}
    if slot_id is not None:
        body["slot_id"] = slot_id
    response = client.post(f"/api/cooking/finish?today={today}", json=body)
    assert response.status_code == status, response.text
    return response.json()


def stats(client: TestClient, recipe_id: int, today: dt.date = MON) -> dict[str, Any]:
    data: dict[str, Any] = client.get(f"/api/recipes/{recipe_id}?today={today}").json()["stats"]
    return data


def slot(client: TestClient, on: dt.date, meal: str = "dinner") -> dict[str, Any]:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={on}&week={monday}").json()["slots"]
    found: dict[str, Any] = next(
        s for s in slots if s["date"] == on.isoformat() and s["meal"] == meal
    )
    return found


def plan(client: TestClient, recipe_id: int, on: dt.date = MON, meal: str = "dinner") -> int:
    sid: int = slot(client, on, meal)["id"]
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2}
    response = client.patch(f"/api/plan/slots/{sid}?today={MON}", json=body)
    assert response.status_code == 200, response.text
    return sid


def sessions() -> list[CookingSession]:
    with Session(get_engine()) as session:
        return list(session.exec(select(CookingSession)))


def chips(card: dict[str, Any]) -> dict[str, bool]:
    return {chip["item_key"]: chip["finished"] for chip in card["fresh"]}


# --- outside the plan: a use for the pantry ---------------------------------------------


def test_off_plan_cooking_lowers_the_estimate_by_the_dose_cooked(client: TestClient) -> None:
    recipe = tabbouleh(client)
    buy(client, "bulgur", 500)
    before = product(client, "bulgur", MON)["amount"]
    assert before == 500

    card = finish(client, recipe["id"], 4)  # cooked for 4 instead of 2: 200 g of bulgur

    assert card["slot_id"] is None and card["session_id"] is not None
    assert card["meal"] is None and card["date"] == MON.isoformat() and card["open"] is True
    after = product(client, "bulgur", MON)
    dose = 200.0
    # Down by at least the dose (margin ≥ 1), never more than the margin allows.
    assert before - dose * MARGIN_MAX <= after["amount"] <= before - dose
    assert after["amount"] == before - dose * INITIAL_MARGIN
    assert after["status"] != "finito"
    # A use, not an event: the pantry has only the purchase.
    assert [e.type for e in _events("bulgur")] == ["purchase"]
    # The next days keep the use.
    assert product(client, "bulgur", TUE)["amount"] == after["amount"]


def test_off_plan_cooking_counts_in_the_statistics(client: TestClient) -> None:
    recipe = tabbouleh(client)
    assert stats(client, recipe["id"])["times_cooked"] == 0
    never = client.get(f"/api/recipes?today={MON}&never_cooked=true").json()["items"]
    assert [item["id"] for item in never] == [recipe["id"]]

    finish(client, recipe["id"], 2)

    data = stats(client, recipe["id"])
    assert (data["times_cooked"], data["last_cooked_on"]) == (1, MON.isoformat())
    assert client.get(f"/api/recipes?today={MON}&never_cooked=true").json()["items"] == []


def test_leaving_the_cooking_mode_before_the_end_writes_nothing(client: TestClient) -> None:
    """The cooking mode reads the recipe and the plan meal; only "Fine" writes."""
    recipe = tabbouleh(client)
    buy(client, "bulgur", 500)
    plan(client, recipe["id"], MON + dt.timedelta(days=3))  # Thursday, not today
    before = product(client, "bulgur", MON)

    meal = client.get(f"/api/cooking/plan-meal?today={MON}&recipe_id={recipe['id']}")
    assert meal.status_code == 200 and meal.json() == {"slot": None}
    assert client.get(f"/api/recipes/{recipe['id']}?today={MON}&servings=6").status_code == 200

    assert sessions() == []
    assert slot(client, MON + dt.timedelta(days=3))["cooked_at"] is None
    assert product(client, "bulgur", MON) == before
    assert product(client, "bulgur", TUE)["amount"] == before["amount"]
    assert stats(client, recipe["id"])["times_cooked"] == 0


def test_off_plan_cooking_keeps_the_dose_of_that_moment(client: TestClient) -> None:
    """D11 (a): editing the recipe afterwards does not change what the cooking used."""
    recipe = tabbouleh(client)
    buy(client, "bulgur", 500)
    finish(client, recipe["id"], 2)
    after = product(client, "bulgur", MON)["amount"]

    for text in ("300 g di bulgur\nsalvia q.b.", "50 g di bulgur\nsalvia q.b."):
        body = {
            "title": "Tabbouleh",
            "category": "other",
            "servings": 2,
            "ingredients_text": text,
        }
        response = client.put(f"/api/recipes/{recipe['id']}?today={TUE}", json=body)
        assert response.status_code == 200, response.text
        assert product(client, "bulgur", TUE)["amount"] == after


def test_off_plan_cooking_of_a_missing_recipe(client: TestClient) -> None:
    error = finish(client, 999, 2, status=404)
    assert error["detail"] == {"code": "recipe_not_found", "params": {"id": 999}}
    response = client.post(f"/api/cooking/finish?today={MON}", json={"recipe_id": 1, "servings": 0})
    assert response.status_code == 422
    assert sessions() == []


# --- a meal of the plan: cooked_at -------------------------------------------------------


def test_plan_meal_of_today(client: TestClient) -> None:
    recipe = tabbouleh(client)
    lunch = plan(client, recipe["id"], MON, "lunch")
    dinner = plan(client, recipe["id"], MON, "dinner")
    url = f"/api/cooking/plan-meal?today={MON}&recipe_id={recipe['id']}"
    assert client.get(url).json() == {
        "slot": {"id": lunch, "date": MON.isoformat(), "meal": "lunch", "servings": 2}
    }
    finish(client, recipe["id"], 2, slot_id=lunch)
    assert client.get(url).json()["slot"]["id"] == dinner
    finish(client, recipe["id"], 2, slot_id=dinner)
    assert client.get(url).json() == {"slot": None}


def test_cooking_a_meal_of_the_plan_makes_it_done_today_with_the_servings_cooked(
    client: TestClient,
) -> None:
    recipe = tabbouleh(client)
    buy(client, "bulgur", 500)
    buy(client, "sage")
    sid = plan(client, recipe["id"])
    assert slot(client, MON)["done"] is False
    assert product(client, "bulgur", MON)["amount"] == 500

    card = finish(client, recipe["id"], 3, slot_id=sid)

    # The final card is the card of the meal (T50), open on the day itself.
    assert card["slot_id"] == sid and card["session_id"] is None
    assert card["meal"] == "dinner" and card["open"] is True and card["verdict"] is None
    assert chips(card) == {"sage": False}
    meal = slot(client, MON)
    assert meal["done"] is True and meal["cooked_at"] is not None
    assert meal["servings"] == 3  # D13 (b)
    # The pantry counts the 3 servings cooked today: 150 g times the margin.
    assert product(client, "bulgur", MON)["amount"] == 500 - 150 * INITIAL_MARGIN
    assert sessions() == []  # not a cooking outside the plan
    assert stats(client, recipe["id"])["times_cooked"] == 1
    # The card is the home's: 👍 from the home routes works on it.
    response = client.put(f"/api/cards/{sid}/verdict?today={MON}", json={"verdict": "liked"})
    assert response.status_code == 200, response.text

    # Finishing again does not move the time of the cooking.
    cooked_at = meal["cooked_at"]
    finish(client, recipe["id"], 3, slot_id=sid)
    assert slot(client, MON)["cooked_at"] == cooked_at


def test_cooking_a_skipped_meal_is_no_longer_skipped(client: TestClient) -> None:
    recipe = tabbouleh(client)
    sid = plan(client, recipe["id"])
    response = client.patch(f"/api/plan/slots/{sid}?today={MON}", json={"skipped": True})
    assert response.status_code == 200
    finish(client, recipe["id"], 2, slot_id=sid)
    meal = slot(client, MON)
    assert meal["skipped"] is False and meal["done"] is True


def test_finishing_a_meal_that_changed_or_is_in_the_future(client: TestClient) -> None:
    recipe = tabbouleh(client)
    other = create_recipe(client, title="Altro")
    sid = plan(client, other["id"])
    error = finish(client, recipe["id"], 2, slot_id=sid, status=409)
    assert error["detail"] == {"code": "cooking_slot_changed", "params": {"slot_id": sid}}
    later = plan(client, recipe["id"], TUE)
    error = finish(client, recipe["id"], 2, slot_id=later, status=400)
    assert error["detail"] == {"code": "cooking_slot_in_future", "params": {"slot_id": later}}
    error = finish(client, recipe["id"], 2, slot_id=99_999, status=404)
    assert error["detail"]["code"] == "slot_not_found"
    with Session(get_engine()) as session:
        assert all(s.cooked_at is None for s in session.exec(select(MealSlot)))
    assert sessions() == []


# --- the final card of a cooking outside the plan ----------------------------------------


def _card_url(session_id: int, path: str = "") -> str:
    return f"/api/cooking/sessions/{session_id}/card{path}"


def _events(key: str) -> list[PantryEvent]:
    with Session(get_engine()) as session:
        return list(session.exec(select(PantryEvent).where(PantryEvent.item_key == key)))


def test_final_card_of_an_off_plan_cooking(client: TestClient) -> None:
    recipe = tabbouleh(client)
    buy(client, "sage")
    card = finish(client, recipe["id"], 2)
    session_id = card["session_id"]
    assert chips(card) == {"sage": False}
    assert client.get(f"{_card_url(session_id)}?today={MON}").json() == card

    # 👍: a rating without slot, counted by the statistics; no pantry event.
    response = client.put(
        f"{_card_url(session_id, '/verdict')}?today={MON}", json={"verdict": "liked"}
    )
    assert response.status_code == 200 and response.json()["verdict"] == "liked"
    with Session(get_engine()) as session:
        ratings = list(session.exec(select(Rating)))
    assert [(r.slot_id, r.verdict, r.date) for r in ratings] == [(None, "liked", MON)]
    assert stats(client, recipe["id"])["liked"] == 1
    assert [e.type for e in _events("sage")] == ["purchase"]
    # 👎 rewrites the same rating.
    client.put(f"{_card_url(session_id, '/verdict')}?today={MON}", json={"verdict": "disliked"})
    data = stats(client, recipe["id"])
    assert (data["liked"], data["disliked"]) == (0, 1)

    response = client.patch(f"{_card_url(session_id, '/details')}?today={MON}", json={"stars": 4})
    assert response.status_code == 200 and response.json()["details"]["stars"] == 4

    # A fresh chip "finito": an explicit answer from the card; undone exactly.
    url = f"{_card_url(session_id, '/fresh/finished')}?today={MON}&key=sage"
    response = client.post(url)
    assert response.status_code == 200 and chips(response.json()) == {"sage": True}
    assert product(client, "sage", MON)["status"] == "finito"
    response = client.delete(url)
    assert response.status_code == 200 and chips(response.json()) == {"sage": False}
    assert product(client, "sage", MON)["status"] == "in_casa"
    assert (
        client.post(
            f"{_card_url(session_id, '/fresh/finished')}?today={MON}&key=bulgur"
        ).status_code
        == 400
    )

    # The ✕ closes it: no more answers.
    assert client.post(f"{_card_url(session_id, '/dismiss')}?today={MON}").status_code == 204
    closed = client.get(f"{_card_url(session_id)}?today={MON}").json()
    assert closed["open"] is False
    response = client.put(
        f"{_card_url(session_id, '/verdict')}?today={MON}", json={"verdict": "liked"}
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "card_closed"
    missing = client.get(f"{_card_url(99_999)}?today={MON}")
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "card_not_found"


def test_details_need_a_verdict(client: TestClient) -> None:
    recipe = tabbouleh(client)
    session_id = finish(client, recipe["id"], 2)["session_id"]
    response = client.patch(f"{_card_url(session_id, '/details')}?today={MON}", json={"stars": 4})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "card_not_answered"


def test_ignored_final_card_makes_the_fresh_uncertain_never_finished(client: TestClient) -> None:
    """Rule 8 of §4.8 for a cooking outside the plan: a final card left without a verdict
    makes its fresh products "incerto" two days later; never "finito", never more."""
    recipe = tabbouleh(client)
    buy(client, "sage")
    buy(client, "bulgur", 500)
    finish(client, recipe["id"], 2)
    bulgur = product(client, "bulgur", TUE)["amount"]

    assert product(client, "sage", TUE)["status"] == "in_casa"
    sage = product(client, "sage", WED)
    assert sage["status"] == "incerto" and "card_ignored" in sage["reasons"]
    assert sage["answer"] is None and sage["status"] != "finito"
    assert product(client, "bulgur", WED)["amount"] == bulgur  # long-life: untouched


def test_answered_final_card_leaves_the_fresh_as_they_were(client: TestClient) -> None:
    recipe = tabbouleh(client)
    buy(client, "sage")
    session_id = finish(client, recipe["id"], 2)["session_id"]
    client.put(f"{_card_url(session_id, '/verdict')}?today={MON}", json={"verdict": "liked"})
    assert product(client, "sage", WED)["status"] == "in_casa"


def test_closed_final_card_without_verdict_is_ignored_from_the_next_day(
    client: TestClient,
) -> None:
    recipe = tabbouleh(client)
    buy(client, "sage")
    session_id = finish(client, recipe["id"], 2)["session_id"]
    assert client.post(f"{_card_url(session_id, '/dismiss')}?today={MON}").status_code == 204
    assert product(client, "sage", MON)["status"] == "in_casa"
    assert product(client, "sage", TUE)["status"] == "incerto"
