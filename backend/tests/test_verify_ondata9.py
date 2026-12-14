"""Wave-9 verifier (CLAUDE.md, "Verifica di fine ondata", point 7): adversarial tests on
the pantry **through the home "Oggi"** (T51), with the real API and the client's ``today``.

PIANO.md §1 and §4.8: "in doubt the estimate is lower, never higher"; a product never
becomes "finito" without an explicit answer; every question of the home can be ignored
and ignoring it changes nothing (rule 12). Each test tries to make the home trust a
product more than is safe, or to finish one silently, or to keep asking after an answer:

1. reading the home (and its cards) every day for three weeks while ignoring every
   question writes no pantry event, never shows more than 2 questions, never turns a
   product "finito" and never raises an estimate or a confidence;
2. "Sta finendo" from a question (a long-life product and a fresh one with a quantity,
   both needed today) and "Aggiungi alla spesa" from the stock row never raise the
   estimate and never make the product "finito"; the list still has the products;
3. "Abbastanza" from a question covers at most the need until Sunday: after today's meal
   the product is in "Controlla prima di uscire" again for Saturday's meal;
4. (xfail) "Abbastanza" on a stock whose purchase rhythm is due: the same question comes
   back the next day, and every day until a purchase.

Week of the tests: Monday 4 to Sunday 10 September 2028.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, func, select

from app.db import get_engine
from app.models.pantry import PantryEvent
from tests.recipes_helpers import create_recipe

MON = dt.date(2028, 9, 4)
WED = MON + dt.timedelta(days=2)
THU = MON + dt.timedelta(days=3)
SAT = MON + dt.timedelta(days=5)

CONFIDENCE_RANK = {"low": 0, "medium": 1, "high": 2}


# --- helpers -----------------------------------------------------------------------------


def home(client: TestClient, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/home?today={today}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def plan(client: TestClient, recipe_id: int, on: dt.date, meal: str = "dinner") -> int:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={MON}&week={monday}").json()["slots"]
    sid: int = next(s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == meal)
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2}
    response = client.patch(f"/api/plan/slots/{sid}?today={MON}", json=body)
    assert response.status_code == 200, response.text
    return sid


def buy(client: TestClient, key: str, today: dt.date, **extra: Any) -> None:
    response = client.post(
        f"/api/pantry/products?today={today}", json={"ingredient_id": key, **extra}
    )
    assert response.status_code == 201, response.text


def answer(client: TestClient, key: str, today: dt.date, **body: Any) -> dict[str, Any]:
    response = client.post(f"/api/pantry/product/events?today={today}&key={quote(key)}", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def pantry_items(client: TestClient, today: dt.date) -> dict[str, dict[str, Any]]:
    data = client.get(f"/api/pantry?today={today}").json()
    return {item["item_key"]: item for tab in ("fresh", "stock", "long_life") for item in data[tab]}


def list_sections(client: TestClient, today: dt.date) -> dict[str, str]:
    """``key`` → ``"check"`` (Controlla prima di uscire) or ``"buy"`` (to buy)."""
    data = client.get(f"/api/shopping?today={today}").json()
    found = {item["key"]: "check" for item in data["check"]}
    for aisle in data["aisles"]:
        for item in aisle["items"]:
            found.setdefault(item["key"], "buy")
    return found


def event_count() -> int:
    with Session(get_engine()) as session:
        return int(session.exec(select(func.count()).select_from(PantryEvent)).one())


def confirm_stock(client: TestClient, key: str, today: dt.date) -> None:
    response = client.post(
        f"/api/pantry/stock-proposal/confirm?today={today}", json={"ingredient_id": key}
    )
    assert response.status_code == 201, response.text


# --- 1. ignoring the home ------------------------------------------------------------------


def test_ignoring_the_home_for_three_weeks_writes_nothing_and_never_finishes(
    client: TestClient,
) -> None:
    # Products needed by meals with too little at home (questions), a fresh product used
    # without a quantity (an ignored card), a stock with a purchase rhythm, an expiry.
    lines = "300 g di riso\n200 g di miele\nerba cipollina q.b."
    recipe = create_recipe(client, title="Riso al miele", servings=2, ingredients_text=lines)
    for day in (MON, WED, SAT, MON + dt.timedelta(days=9)):
        plan(client, recipe["id"], day)
    buy(client, "rice", MON, quantity={"amount": 100, "unit": "g"})
    buy(client, "honey", MON, quantity={"amount": 50, "unit": "g"})
    buy(client, "chives", MON)
    buy(client, "mozzarella", MON, expires_on=(MON + dt.timedelta(days=4)).isoformat())
    confirm_stock(client, "coffee", MON - dt.timedelta(days=30))
    for days_before in (28, 14):
        buy(client, "coffee", MON - dt.timedelta(days=days_before))

    events = event_count()
    previous: dict[str, dict[str, Any]] | None = None
    asked = 0
    for n in range(21):
        today = MON + dt.timedelta(days=n)
        questions = home(client, today)["questions"]
        assert client.get(f"/api/cards?today={today}").status_code == 200
        assert len(questions) <= 2, (today, questions)
        asked += len(questions)
        items = pantry_items(client, today)
        for key, item in items.items():
            assert item["status"] != "finito", (today, key, item)
            assert item["answer"] is None, (today, key, item)
            if previous is not None and key in previous:
                before = previous[key]
                if before["amount"] is not None and item["amount"] is not None:
                    assert item["amount"] <= before["amount"] + 1e-9, (today, key)
                assert CONFIDENCE_RANK[item["confidence"]] <= CONFIDENCE_RANK[before["confidence"]]
        previous = items
    assert asked > 0  # the home did ask (and was ignored)
    assert event_count() == events  # reading the home and its cards wrote nothing


# --- 2. "Sta finendo" and "Aggiungi alla spesa" ----------------------------------------------


def test_running_low_from_the_home_never_raises_the_estimate_nor_finishes(
    client: TestClient,
) -> None:
    lines = "500 g di riso\n600 g di zucchine"
    recipe = create_recipe(client, title="Riso e zucchine", servings=2, ingredients_text=lines)
    plan(client, recipe["id"], WED)
    buy(client, "rice", MON, quantity={"amount": 200, "unit": "g"})
    buy(client, "zucchini", MON, quantity={"amount": 300, "unit": "g"})
    confirm_stock(client, "coffee", MON)
    buy(client, "coffee", MON, quantity={"amount": 250, "unit": "g"})

    questions = {q["item_key"] for q in home(client, WED)["questions"]}
    assert questions == {"rice", "zucchini"}, questions
    before = pantry_items(client, WED)

    for key in ("rice", "zucchini"):
        after = answer(client, key, WED, type="running_low", source="question")
        assert after["status"] != "finito" and after["answer"] is None, after
        assert after["amount"] is None or after["amount"] <= before[key]["amount"] + 1e-9
    # The stock row: "Aggiungi alla spesa" = running_low.
    coffee = answer(client, "coffee", WED, type="running_low")
    assert coffee["status"] != "finito" and coffee["stock_state"] == "running_low", coffee
    assert coffee["amount"] is not None and coffee["amount"] <= before["coffee"]["amount"]

    sections = list_sections(client, WED)
    assert {"rice", "zucchini", "coffee"} <= set(sections), sections
    # Nothing becomes "finito" in the following weeks without an answer.
    for n in range(1, 30):
        items = pantry_items(client, WED + dt.timedelta(days=n))
        assert all(items[key]["status"] != "finito" for key in ("rice", "zucchini", "coffee"))


# --- 3. "Abbastanza" ---------------------------------------------------------------------------


def test_enough_from_the_home_covers_at_most_the_need_until_sunday(client: TestClient) -> None:
    recipe = create_recipe(client, title="Risotto", servings=2, ingredients_text="500 g di riso")
    plan(client, recipe["id"], WED)
    plan(client, recipe["id"], SAT)
    buy(client, "rice", MON, quantity={"amount": 100, "unit": "g"})
    assert [q["item_key"] for q in home(client, WED)["questions"]] == ["rice"]

    after = answer(client, "rice", WED, type="enough", source="question")
    # At most the need from today to Sunday (Wednesday + Saturday), never more.
    assert after["amount"] is not None and after["amount"] <= 1000 + 1e-9, after
    assert "rice" not in list_sections(client, WED)
    # Thursday: Wednesday's risotto was eaten with the margin (≥ 1): what is left is less
    # than Saturday's 500 g, so the rice is checked again before shopping.
    thursday = pantry_items(client, THU)["rice"]
    assert thursday["amount"] is not None and thursday["amount"] < 500, thursday
    assert list_sections(client, THU).get("rice") == "check"


# --- 4. a question answered keeps coming back -------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason=(
        "T51 (+ T30 rule 6): 'Abbastanza' on a stock whose purchase rhythm is due does not "
        "silence the question: rhythm_due is measured from the last purchase only, so the "
        "home asks the same question again the next day and every day until a purchase "
        "(the toast said 'va bene così')"
    ),
)
def test_enough_on_a_rhythm_question_does_not_come_back_the_next_day(client: TestClient) -> None:
    confirm_stock(client, "coffee", MON - dt.timedelta(days=30))
    for days_before in (28, 14, 0):
        buy(client, "coffee", MON - dt.timedelta(days=days_before))
    # Rhythm 14 days: due from day 13 (0.9 x 14).
    due = MON + dt.timedelta(days=13)
    assert [(q["item_key"], q["reason"]) for q in home(client, due)["questions"]] == [
        ("coffee", "rhythm_due")
    ]
    answer(client, "coffee", due, type="enough", source="question")
    assert home(client, due)["questions"] == []
    next_day = due + dt.timedelta(days=1)
    assert home(client, next_day)["questions"] == []
