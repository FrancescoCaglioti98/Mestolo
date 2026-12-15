"""FIX-25 through the product's sheet (``PATCH /api/pantry/product``, ``docs/API.md``).

Garlic bought without a quantity, used by a dinner whose card is ignored: "incerto". The
sheet's "Lunga conservazione" is not an answer: the garlic stays "Da controllare" (``low``
confidence, a ``fresh_uncertain`` event stored with the change) and in "Controlla prima
di uscire" until an answer or a purchase. The rule is tested in
``test_pantry_attribute_change.py``.
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.models.pantry import PantryEvent
from tests.recipes_helpers import create_recipe

MON = dt.date(2028, 12, 11)
WED, THU = MON + dt.timedelta(days=2), MON + dt.timedelta(days=3)


def plan_dinner(client: TestClient, recipe_id: int, on: dt.date) -> None:
    slots = client.get(f"/api/plan?today={MON}&week={MON}").json()["slots"]
    sid = next(s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == "dinner")
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2}
    response = client.patch(f"/api/plan/slots/{sid}?today={MON}", json=body)
    assert response.status_code == 200, response.text


def garlic(client: TestClient, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key=garlic")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def set_kind(client: TestClient, kind: str, today: dt.date) -> dict[str, Any]:
    response = client.patch(
        f"/api/pantry/product?today={today}&key={quote('garlic')}", json={"kind": kind}
    )
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def garlic_events() -> list[tuple[str, str]]:
    with Session(get_engine()) as session:
        rows = session.exec(select(PantryEvent).where(PantryEvent.item_key == "garlic"))
        return [(row.type, row.source) for row in rows]


def in_check(client: TestClient, today: dt.date) -> bool:
    response = client.get(f"/api/shopping?today={today}")
    assert response.status_code == 200, response.text
    return any(item["key"] == "garlic" for item in response.json()["check"])


def setup_garlic(client: TestClient) -> None:
    recipe = create_recipe(
        client,
        title="Spaghetti aglio e olio della dispensa",
        ingredients_text="2 spicchi d'aglio\n200 g di spaghetti",
    )
    assert "garlic" in {line["ingredient_id"] for line in recipe["ingredients"]}
    plan_dinner(client, recipe["id"], MON)
    plan_dinner(client, recipe["id"], THU)
    response = client.post(f"/api/pantry/products?today={MON}", json={"ingredient_id": "garlic"})
    assert response.status_code == 201, response.text


def test_long_life_from_the_sheet_does_not_clear_the_doubt_of_an_ignored_card(
    client: TestClient,
) -> None:
    setup_garlic(client)
    state = garlic(client, WED)  # Monday's card expired without an answer
    assert (state["status"], state["confidence"]) == ("incerto", "low")
    assert in_check(client, WED)

    changed = set_kind(client, "long_life", WED)
    assert changed["kind"] == "long_life"
    assert changed["confidence"] == "low" and "doubt_kept" in changed["reasons"]
    assert in_check(client, WED)
    later = garlic(client, THU)
    assert later["confidence"] == "low" and in_check(client, THU)
    # Back to fresh: still "incerto"; a second change stores nothing more.
    back = set_kind(client, "fresh", THU)
    assert (back["status"], back["confidence"]) == ("incerto", "low")
    assert garlic_events() == [("purchase", "manual"), ("fresh_uncertain", "manual")]

    # "Ce l'ho" is the answer that clears it.
    response = client.post(
        f"/api/pantry/product/events?today={THU}&key=garlic", json={"type": "have"}
    )
    assert response.status_code == 201, response.text
    answered = response.json()
    assert answered["status"] == "in_casa" and answered["confidence"] != "low"


def test_changing_the_kind_of_a_product_not_in_doubt_stores_nothing(client: TestClient) -> None:
    setup_garlic(client)
    changed = set_kind(client, "long_life", MON)
    assert changed["kind"] == "long_life" and changed["confidence"] == "medium"
    assert garlic_events() == [("purchase", "manual")]
