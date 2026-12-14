"""Home "Oggi" API (T51, ``docs/API.md`` "Home Oggi", PIANO.md §4.9).

The rules are tested in ``test_home_domain.py``; here on the database, with the client's
``today``: the first launch shows nothing (and the read writes nothing), today's meals
with "Cucina ora", **at most 2 urgent questions** with many candidates (also after
answering them with the pantry route), the expiry window, the stocks and "aggiungi alla
spesa" (a ``running_low`` event: the stock goes in the list, it does not leave the pantry).
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.models.plan import MealSlot
from tests.recipes_helpers import create_recipe

MON = dt.date(2028, 6, 5)
WED = MON + dt.timedelta(days=2)
THU = MON + dt.timedelta(days=3)


def home(client: TestClient, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/home?today={today}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def plan(client: TestClient, recipe_id: int, on: dt.date, meal: str) -> int:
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


def event(client: TestClient, key: str, today: dt.date, **body: Any) -> dict[str, Any]:
    response = client.post(f"/api/pantry/product/events?today={today}&key={quote(key)}", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def test_the_first_launch_shows_no_section_and_no_question(client: TestClient) -> None:
    assert home(client, WED) == {
        "meals": [],
        "questions": [],
        "expiring": [],
        "proposal_week": MON.isoformat(),
        "stock": [],
    }
    # Reading the home writes nothing (no plan slots created).
    with Session(get_engine()) as session:
        assert session.exec(select(MealSlot)).all() == []
    assert client.get("/api/cards", params={"today": WED.isoformat()}).json() == {"cards": []}


def test_today_meals_lunch_then_dinner_with_cook_now(client: TestClient) -> None:
    lasagne = create_recipe(client, title="Lasagne")["id"]
    soup = create_recipe(client, title="Minestra")["id"]
    dinner = plan(client, lasagne, WED, "dinner")
    lunch = plan(client, soup, WED, "lunch")
    plan(client, soup, THU, "lunch")  # tomorrow: not today
    meals = home(client, WED)["meals"]
    assert [(m["slot_id"], m["meal"], m["recipe"]["title"], m["can_cook"]) for m in meals] == [
        (lunch, "lunch", "Minestra", True),
        (dinner, "dinner", "Lasagne", True),
    ]
    # A skipped lunch is not cooked today.
    response = client.patch(f"/api/plan/slots/{lunch}?today={WED}", json={"skipped": True})
    assert response.status_code == 200, response.text
    assert [m["slot_id"] for m in home(client, WED)["meals"]] == [dinner]


def test_never_more_than_two_urgent_questions_even_after_answering(client: TestClient) -> None:
    # Four products needed by today's dinner, each with less than the recipe asks.
    lines = "\n".join(f"500 g di {name}" for name in ("riso", "farina", "zucchero", "lenticchie"))
    recipe = create_recipe(client, title="Tanta roba", servings=2, ingredients_text=lines)
    keys = {line["ingredient_id"] for line in recipe["ingredients"]}
    assert keys == {"rice", "flour", "sugar", "lentils"}, keys
    plan(client, recipe["id"], WED, "dinner")
    for key in sorted(keys):
        buy(client, key, MON, quantity={"amount": 100, "unit": "g"})

    questions = home(client, WED)["questions"]
    assert len(questions) == 2
    assert [(q["item_key"], q["reason"]) for q in questions] == [
        ("flour", "needed_soon"),
        ("lentils", "needed_soon"),
    ]
    assert questions[0]["name_it"] == "farina 00"

    # "Abbastanza" from the home: the answered question takes one of the two places.
    item = event(client, "flour", WED, type="enough", source="question")
    assert item["status"] != "finito"
    assert [q["item_key"] for q in home(client, WED)["questions"]] == ["lentils"]
    event(client, "lentils", WED, type="finished", source="question")
    assert home(client, WED)["questions"] == []
    # Ignoring the others changes nothing: the next day they are asked again, at most 2.
    assert len(home(client, THU)["questions"]) <= 2


def test_expiring_products_and_the_week_proponimi_opens(client: TestClient) -> None:
    buy(client, "mozzarella", MON, expires_on=(WED + dt.timedelta(days=1)).isoformat())
    buy(client, "ricotta", MON, expires_on=MON.isoformat())  # expired on Wednesday
    buy(client, "yogurt", MON, expires_on=(WED + dt.timedelta(days=9)).isoformat())
    data = home(client, WED)
    assert [(i["item_key"], i["expires_on"]) for i in data["expiring"]] == [
        ("mozzarella", (WED + dt.timedelta(days=1)).isoformat())
    ]
    assert data["proposal_week"] == MON.isoformat()
    # The products to use are already in the wishes of the week: nothing to write.
    wishes = client.get(f"/api/wishes?today={WED}&week={MON}").json()
    assert [i["key"] for i in wishes["from_pantry"]] == ["mozzarella"]


def test_the_stock_row_and_add_to_the_list(client: TestClient) -> None:
    for key in ("coffee", "salt"):
        confirm = client.post(
            f"/api/pantry/stock-proposal/confirm?today={MON}", json={"ingredient_id": key}
        )
        assert confirm.status_code == 201, confirm.text
    buy(client, "coffee", MON)
    stock = home(client, WED)["stock"]
    # Never bought first, then the one bought longest ago.
    assert [(s["item_key"], s["last_purchase_on"], s["in_list"]) for s in stock] == [
        ("salt", None, False),
        ("coffee", MON.isoformat(), False),
    ]
    # "Aggiungi alla spesa" = "sta finendo": in the list, still in the pantry.
    item = event(client, "salt", WED, type="running_low")
    assert (item["stock_state"], item["status"]) == ("running_low", "basso")
    assert [s["in_list"] for s in home(client, WED)["stock"]] == [True, False]
    shopping = client.get(f"/api/shopping?today={WED}").json()
    keys = {i["key"] for aisle in shopping["aisles"] for i in aisle["items"]}
    assert "salt" in keys
