"""Shopping list API (T41, ``docs/API.md`` "Lista della spesa (T41)").

The rules of the list are tested on the pure domain (``test_shopping_list.py``, T40);
here the list must be built from the real plan, pantry and saved choices, follow them
by itself (no "genera"), and every action must reach the pantry with the rules of
PIANO.md §4.6-§4.8: a tick never makes the pantry estimate more than what was bought,
"Ho fatto la spesa" never makes anything "finito", an unrecognized item bought and
then used by a done meal goes back to "Controlla" (D10).
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.domain.shopping import UNRECOGNIZED_RULE
from app.models.pantry import PantryEvent, PantryProduct
from app.models.shopping import DEFAULT_AISLES
from tests.recipes_helpers import create_recipe

MON = dt.date(2026, 12, 14)
TUE, WED, THU, FRI = (MON + dt.timedelta(days=n) for n in (1, 2, 3, 4))
NEXT_MON = MON + dt.timedelta(days=7)


# --- helpers ---------------------------------------------------------------------------


def shopping(client: TestClient, today: dt.date = MON) -> dict[str, Any]:
    response = client.get(f"/api/shopping?today={today}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def send(
    client: TestClient,
    method: str,
    path: str,
    body: Any = None,
    *,
    today: dt.date = MON,
    status: int = 201,
) -> Any:
    response = client.request(method, f"/api/shopping{path}?today={today}", json=body)
    assert response.status_code == status, response.text
    return response.json()


def to_buy(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for group in data["aisles"] for item in group["items"]}


def check(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in data["check"]}


def cart(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in data["cart"]}


def every_key(data: dict[str, Any]) -> set[str]:
    return set(to_buy(data)) | set(check(data)) | set(cart(data))


def slot_id(client: TestClient, on: dt.date, meal: str = "dinner") -> int:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={MON}&week={monday}").json()["slots"]
    found: int = next(s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == meal)
    return found


def plan(client: TestClient, recipe_id: int, on: dt.date, servings: int = 2) -> int:
    sid = slot_id(client, on)
    body = {"recipe_id": recipe_id, "people": servings, "servings": servings}
    response = client.patch(f"/api/plan/slots/{sid}?today={MON}", json=body)
    assert response.status_code == 200, response.text
    return sid


def unplan(client: TestClient, sid: int) -> None:
    response = client.patch(f"/api/plan/slots/{sid}?today={MON}", json={"kind": "empty"})
    assert response.status_code == 200, response.text


def pantry_item(client: TestClient, key: str, today: dt.date, status: int = 200) -> Any:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == status, response.text
    return response.json()


def pantry_event(client: TestClient, key: str, body: dict[str, Any], today: dt.date = MON) -> None:
    response = client.post(f"/api/pantry/product/events?today={today}&key={quote(key)}", json=body)
    assert response.status_code == 201, response.text


def zucchini_risotto(client: TestClient) -> int:
    """For 2: 600 g of zucchini (fresh, 150 g a piece), 300 g of rice, salt q.b."""
    recipe = create_recipe(
        client,
        title="Risotto alle zucchine",
        servings=2,
        ingredients_text="600 g di zucchine\n300 g di riso\nsale q.b.\n1 l di acqua",
    )
    recipe_id: int = recipe["id"]
    return recipe_id


def purchases(key: str) -> list[PantryEvent]:
    with Session(get_engine()) as session:
        statement = select(PantryEvent).where(
            PantryEvent.item_key == key, PantryEvent.type == "purchase"
        )
        return list(session.exec(statement))


# --- the list follows the plan by itself ------------------------------------------------


def test_a_recipe_added_to_the_plan_fills_the_list_and_removed_empties_it(
    client: TestClient,
) -> None:
    assert every_key(shopping(client)) == set()
    sid = plan(client, zucchini_risotto(client), WED)

    data = shopping(client)
    zucchini = to_buy(data)["zucchini"]  # fresh, never seen: to buy (D3)
    assert zucchini["section"] == "buy" and zucchini["aisle"] == "produce"
    assert (zucchini["quantity"][0]["kind"], zucchini["quantity"][0]["display"]["amount"]) == (
        "about",
        600.0,
    )  # "circa 600 g"
    prefill = zucchini["prefill"]  # the tick proposes 4 zucchine = 600 g
    assert (prefill["shown"]["kind"], prefill["shown"]["display"]["amount"]) == ("count", 4)
    assert (prefill["amount"], prefill["unit"]) == (600.0, "g")
    assert zucchini["units"] == ["g", "piece"]
    assert [(u["slot_id"], u["date"], u["meal"]) for u in zucchini["uses"]] == [
        (sid, WED.isoformat(), "dinner")
    ]
    assert zucchini["uses"][0]["recipe_title"] == "Risotto alle zucchine"
    assert check(data)["rice"]["needed"][0]["display"] == {
        "amount": 300.0,
        "unit": "g",
        "whole": 300,
        "fraction": None,
        "exact": None,
    }  # long-life never seen: "Controlla" (D3), with what the meals need
    assert "water" not in every_key(data)
    assert data["bulk_purchase"] is True

    unplan(client, sid)
    assert every_key(shopping(client)) == set()


def test_the_list_reads_the_plan_from_the_clients_day(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), WED)
    assert "zucchini" in to_buy(shopping(client, MON))
    assert "zucchini" not in every_key(shopping(client, THU))  # the meal is done
    assert "zucchini" not in every_key(shopping(client, NEXT_MON))


def test_today_is_required(client: TestClient) -> None:
    assert client.get("/api/shopping").status_code == 422


def test_a_brise_pastry_line_asks_for_the_pastry_not_for_dry_pasta(client: TestClient) -> None:
    # FIX-18: "pasta brisé" (one "e") was read as "pasta": dry pasta on the list and
    # the stock of pasta lowered by a meal that does not use it. Real catalog.
    recipe = create_recipe(
        client,
        title="Torta salata agli spinaci",
        servings=4,
        ingredients_text="1 rotolo di pasta brisé\n250 g di ricotta\n300 g di spinaci",
    )
    line = next(i for i in recipe["ingredients"] if i["raw_text"] == "1 rotolo di pasta brisé")
    assert line["ingredient_id"] == "brisee_pastry"
    response = client.post(
        f"/api/pantry/products?today={MON}",
        json={"ingredient_id": "pasta", "quantity": {"amount": 1000, "unit": "g"}},
    )
    assert response.status_code == 201, response.text
    plan(client, recipe["id"], MON, servings=4)

    data = shopping(client)
    assert "brisee_pastry" in every_key(data)
    assert "pasta" not in every_key(data)
    # Monday's dinner is done on Tuesday: the pasta is untouched.
    pasta = pantry_item(client, "pasta", TUE)
    assert (pasta["amount"], pasta["confidence"]) == (1000, "high")


# --- "Controlla prima di uscire" ---------------------------------------------------------


def test_check_have_removes_the_item_to_buy_moves_it_and_no_answer_still_buys(
    client: TestClient,
) -> None:
    recipe = create_recipe(
        client, title="Pasta al burro", servings=2, ingredients_text="200 g di pasta\n50 g di burro"
    )
    plan(client, recipe["id"], WED)
    data = shopping(client)
    assert set(check(data)) == {"pasta", "butter"}

    data = send(client, "POST", "/check", {"key": "pasta", "answer": "have"})
    assert "pasta" not in every_key(data)
    pasta = pantry_item(client, "pasta", MON)
    assert pasta["amount"] == 200.0 and pasta["status"] != "finito"

    data = send(client, "POST", "/check", {"key": "butter", "answer": "to_buy"})
    assert "butter" in to_buy(data) and "butter" not in check(data)

    send(client, "POST", "/check", {"key": "butter", "answer": "have"}, status=409)
    send(client, "POST", "/check", {"key": "pasta", "answer": "finished"}, status=422)


def test_unanswered_check_items_are_offered_by_the_bulk_purchase(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), WED)
    data = send(client, "POST", "/bulk-purchase", {"items": [{"key": "rice"}]})
    assert "rice" in cart(data)  # "Controlla" without an answer is bought (§4.7)


# --- tick ------------------------------------------------------------------------------


def test_a_tick_buys_the_prefilled_quantity_and_never_estimates_more(
    client: TestClient,
) -> None:
    plan(client, zucchini_risotto(client), FRI)
    data = send(client, "POST", "/cart", {"key": "zucchini"})

    item = cart(data)["zucchini"]
    assert item["section"] == "cart"
    purchase = item["purchase"]
    assert purchase["amount"] == 600.0 and purchase["unit"] == "g" and purchase["tracked"]
    assert purchase["shown"]["display"]["amount"] == 4 and purchase["shown"]["kind"] == "count"
    assert [(e.amount, e.source) for e in purchases("zucchini")] == [(600.0, "list")]
    # The pantry holds what was bought, not more (P5 with no earlier estimate).
    assert pantry_item(client, "zucchini", MON)["amount"] == 600.0
    send(client, "POST", "/cart", {"key": "zucchini"}, status=409)
    send(client, "POST", "/cart", {"key": "never-in-the-list"}, status=409)


def test_a_tick_after_a_trusted_estimate_adds_at_most_what_was_bought(
    client: TestClient,
) -> None:
    plan(client, zucchini_risotto(client), FRI)
    pantry_event(client, "rice", {"type": "manual_set", "quantity": {"amount": 100, "unit": "g"}})
    assert "rice" in check(shopping(client))  # 100 g < 300 g
    before = pantry_item(client, "rice", MON)["amount"]
    send(client, "POST", "/cart", {"key": "rice"})
    after = pantry_item(client, "rice", MON)["amount"]
    bought = purchases("rice")[0].amount
    assert bought == 1000.0  # one usual package
    assert bought <= after <= bought + before


def test_a_tick_with_a_typed_quantity_is_converted_to_the_product_unit(
    client: TestClient,
) -> None:
    recipe = create_recipe(
        client, title="Frittata", servings=2, ingredients_text="4 uova\n2 zucchine"
    )
    plan(client, recipe["id"], FRI)
    data = shopping(client)
    assert to_buy(data)["egg"]["units"] == ["piece", "pack"]

    send(client, "POST", "/cart", {"key": "zucchini", "quantity": {"amount": 5, "unit": "piece"}})
    assert purchases("zucchini")[0].amount == 750.0  # 5 pieces of 150 g
    body = {"key": "egg", "quantity": {"amount": 2, "unit": "pack", "pack_size": 10}}
    send(client, "POST", "/cart", body)
    assert purchases("egg")[0].amount == 20.0
    response = client.post(
        f"/api/shopping/cart?today={MON}",
        json={"key": "egg", "quantity": {"amount": 1, "unit": "ml"}},
    )
    assert response.status_code == 409  # already in the cart


def test_an_unconvertible_quantity_writes_nothing(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), FRI)
    body = {"key": "zucchini", "quantity": {"amount": 1, "unit": "ml"}}
    response = client.post(f"/api/shopping/cart?today={MON}", json=body)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "quantity_not_convertible"
    assert purchases("zucchini") == []
    assert "zucchini" in to_buy(shopping(client))


def test_the_bought_quantity_can_be_changed_or_emptied(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), FRI)
    data = send(client, "POST", "/cart", {"key": "zucchini"})
    cart_id = cart(data)["zucchini"]["purchase"]["cart_id"]

    body = {"quantity": {"amount": 2, "unit": "piece"}}
    data = send(client, "PATCH", f"/cart/{cart_id}", body, status=200)
    assert cart(data)["zucchini"]["purchase"]["amount"] == 300.0
    assert pantry_item(client, "zucchini", MON)["amount"] == 300.0

    data = send(client, "PATCH", f"/cart/{cart_id}", {"quantity": None}, status=200)
    assert cart(data)["zucchini"]["purchase"]["amount"] is None
    zucchini = pantry_item(client, "zucchini", MON)
    assert zucchini["amount"] is None and zucchini["status"] == "in_casa"
    assert len(purchases("zucchini")) == 1  # the same event, no new one

    send(client, "PATCH", f"/cart/{cart_id}", body, today=TUE, status=404)


def test_undo_removes_the_purchase_and_brings_the_item_back(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), FRI)
    pantry_event(client, "rice", {"type": "manual_set", "quantity": {"amount": 100, "unit": "g"}})
    before = pantry_item(client, "rice", MON)
    data = send(client, "POST", "/cart", {"key": "rice"})
    cart_id = cart(data)["rice"]["purchase"]["cart_id"]

    data = send(client, "DELETE", f"/cart/{cart_id}", status=200)
    assert "rice" in check(data) and "rice" not in cart(data)
    assert purchases("rice") == []
    after = pantry_item(client, "rice", MON)
    assert (after["amount"], after["status"]) == (before["amount"], before["status"])
    send(client, "DELETE", f"/cart/{cart_id}", status=404)


def test_an_undone_tick_leaves_the_pantry_and_the_list_as_they_were(client: TestClient) -> None:
    """FIX-14: after "Annulla" nothing of the tick is left, neither on a product the
    pantry knew (expiry date, margin, estimate of the next days) nor on one it had never
    seen (no product row: still unknown to the pantry, "mai visto" for the list)."""
    plan(client, zucchini_risotto(client), FRI)
    pantry_event(client, "rice", {"type": "manual_set", "quantity": {"amount": 100, "unit": "g"}})
    response = client.patch(
        f"/api/pantry/product?today={MON}&key=rice", json={"expires_on": str(THU)}
    )
    assert response.status_code == 200, response.text
    days = (MON, WED, FRI)

    def pantry() -> tuple[Any, ...]:
        with Session(get_engine()) as session:
            rows = session.exec(select(PantryProduct).order_by(PantryProduct.item_key))
            stored = [
                (r.item_key, r.kind, r.unit, r.is_stock, r.margin, r.expires_on) for r in rows
            ]
        return (stored, [pantry_item(client, "rice", day) for day in days])

    before, lists = pantry(), [shopping(client, day) for day in days]
    for key in ("rice", "zucchini"):
        data = send(client, "POST", "/cart", {"key": key})
        data = send(client, "DELETE", f"/cart/{cart(data)[key]['purchase']['cart_id']}", status=200)
    assert pantry() == before
    pantry_item(client, "zucchini", MON, status=404)
    assert [shopping(client, day) for day in days] == lists


def test_the_cart_lasts_until_the_end_of_the_day(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), FRI)
    data = send(client, "POST", "/cart", {"key": "zucchini"})
    cart_id = cart(data)["zucchini"]["purchase"]["cart_id"]
    tuesday = shopping(client, TUE)
    assert tuesday["cart"] == [] and "zucchini" not in every_key(tuesday)  # in the pantry now
    send(client, "DELETE", f"/cart/{cart_id}", today=TUE, status=404)


# --- manual items ----------------------------------------------------------------------


def test_a_manual_item_takes_the_aisle_of_the_recognized_ingredient(client: TestClient) -> None:
    data = send(client, "POST", "/manual", {"label": "  2 litri di latte "})
    milk = to_buy(data)["milk"]
    # The typed text stays (with its quantity); the parser gives the product and aisle.
    assert (milk["label"], milk["aisle"], milk["name_en"]) == ("2 litri di latte", "dairy", "milk")
    assert len(milk["manual_ids"]) == 1

    data = send(client, "POST", "/manual", {"label": "Detersivo piatti"})
    soap = to_buy(data)["detersivo piatti"]
    assert (soap["label"], soap["aisle"], soap["ingredient_id"]) == (
        "Detersivo piatti",
        "other",
        None,
    )
    send(client, "POST", "/manual", {"label": "   "}, status=422)
    send(client, "POST", "/manual", {"label": "x" * 81}, status=422)


def test_a_manual_item_joins_the_planned_item_and_can_be_removed(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), FRI)
    data = send(client, "POST", "/manual", {"label": "riso"})
    rice = to_buy(data)["rice"]  # it was in "Controlla": a manual item buys it
    assert "rice" not in check(data) and rice["uses"] and rice["manual_ids"]

    data = send(client, "DELETE", f"/manual/{rice['manual_ids'][0]}", status=200)
    assert "rice" in check(data)
    send(client, "DELETE", f"/manual/{rice['manual_ids'][0]}", status=404)


def test_a_free_text_manual_item_goes_to_the_cart_but_not_to_the_pantry(
    client: TestClient,
) -> None:
    send(client, "POST", "/manual", {"label": "Detersivo piatti"})
    data = send(client, "POST", "/cart", {"key": "detersivo piatti"})
    item = cart(data)["detersivo piatti"]
    assert item["purchase"]["tracked"] is False
    pantry_item(client, "detersivo piatti", MON, status=404)
    send(client, "PATCH", f"/cart/{item['purchase']['cart_id']}", {"quantity": None}, status=409)
    assert shopping(client, TUE)["aisles"] == []  # closed: not to buy again tomorrow

    data = send(client, "DELETE", f"/cart/{item['purchase']['cart_id']}", status=200)
    assert "detersivo piatti" in to_buy(data)  # "annulla" reopens it


def test_an_item_added_again_by_hand_after_the_tick_is_to_buy_again(client: TestClient) -> None:
    send(client, "POST", "/manual", {"label": "latte"})
    send(client, "POST", "/cart", {"key": "milk"})
    data = send(client, "POST", "/manual", {"label": "latte"})
    assert "milk" in to_buy(data) and "milk" not in cart(data)


# --- "Ho fatto la spesa" (D1) ------------------------------------------------------------


def test_bulk_purchase_buys_the_selected_items_and_leaves_the_others(client: TestClient) -> None:
    recipe = create_recipe(
        client,
        title="Pasta e zucchine",
        servings=2,
        ingredients_text="600 g di zucchine\n200 g di pasta\n50 g di burro\nbasilico q.b.",
    )
    plan(client, recipe["id"], FRI)
    pantry_event(client, "pasta", {"type": "finished"})
    before = shopping(client)
    offered = set(to_buy(before)) | set(check(before))
    assert {"zucchini", "pasta", "butter", "basil"} <= offered
    left_out = "basil"  # not found at the supermarket

    body = {
        "items": [
            {"key": "zucchini"},
            {"key": "pasta", "quantity": {"amount": 2, "unit": "pack"}},
            {"key": "butter"},
        ]
    }
    data = send(client, "POST", "/bulk-purchase", body)
    assert set(cart(data)) == {"zucchini", "pasta", "butter"}
    assert left_out in to_buy(data)
    assert {e.source for e in purchases("pasta")} == {"bulk"}
    assert purchases("pasta")[0].amount == 1000.0
    # Nothing became "finito" (only the explicit answer before), nothing left out changed.
    for key in ("zucchini", "pasta", "butter"):
        assert pantry_item(client, key, MON)["status"] != "finito"
    pantry_item(client, left_out, MON, status=404)


def test_bulk_purchase_never_makes_anything_finished(client: TestClient) -> None:
    recipe = create_recipe(
        client, title="Uova al burro", servings=2, ingredients_text="4 uova\n50 g di burro"
    )
    plan(client, recipe["id"], FRI)
    pantry_event(client, "butter", {"type": "manual_set", "quantity": {"amount": 10, "unit": "g"}})
    send(client, "POST", "/bulk-purchase", {"items": [{"key": "egg"}]})  # butter left out
    with Session(get_engine()) as session:
        types = {e.type for e in session.exec(select(PantryEvent))}
    assert "finished" not in types and "fresh_finished" not in types
    butter = pantry_item(client, "butter", MON)
    assert butter["status"] != "finito" and butter["amount"] == 10.0
    assert "butter" in check(shopping(client))


def test_bulk_purchase_is_all_or_nothing(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), FRI)
    send(client, "POST", "/bulk-purchase", {"items": []}, status=422)
    send(
        client,
        "POST",
        "/bulk-purchase",
        {"items": [{"key": "zucchini"}, {"key": "zucchini"}]},
        status=422,
    )
    response = client.post(
        f"/api/shopping/bulk-purchase?today={MON}",
        json={"items": [{"key": "zucchini"}, {"key": "unknown"}]},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": "item_not_in_list", "params": {"key": "unknown"}}
    assert purchases("zucchini") == [] and shopping(client)["cart"] == []


# --- unrecognized lines (D10) ------------------------------------------------------------


@pytest.mark.skipif(UNRECOGNIZED_RULE != "until_used_check", reason="D10 (c) only")
def test_an_unrecognized_item_bought_then_used_by_a_done_meal_goes_back_to_check(
    client: TestClient,
) -> None:
    recipe = create_recipe(
        client, title="Frittata di campo", servings=2, ingredients_text="erbette di campo q.b."
    )
    plan(client, recipe["id"], WED)
    assert "erbette di campo" in to_buy(shopping(client))

    send(client, "POST", "/cart", {"key": "erbette di campo"})
    product = pantry_item(client, "erbette di campo", MON)
    assert product["ingredient_id"] is None and product["status"] == "in_casa"
    assert "erbette di campo" not in every_key(shopping(client, TUE))  # bought, not used yet

    thursday = shopping(client, THU)  # Wednesday's dinner used it
    assert "erbette di campo" not in every_key(thursday)  # no meal needs it any more
    plan(client, recipe["id"], FRI)
    assert "erbette di campo" in check(shopping(client, THU))  # used up: "Controlla", not "ok"


def test_the_service_never_writes_finished(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), FRI)
    data = send(client, "POST", "/cart", {"key": "zucchini"})
    cart_id = cart(data)["zucchini"]["purchase"]["cart_id"]
    send(client, "PATCH", f"/cart/{cart_id}", {"quantity": None}, status=200)
    send(client, "DELETE", f"/cart/{cart_id}", status=200)
    send(client, "POST", "/check", {"key": "rice", "answer": "to_buy"})
    with Session(get_engine()) as session:
        types = {e.type for e in session.exec(select(PantryEvent))}
        products = list(session.exec(select(PantryProduct)))
    assert types <= {"to_buy"}
    assert all(p.stock_state == "ok" for p in products)


# --- aisles ----------------------------------------------------------------------------


def test_an_item_moved_to_another_aisle_stays_there(client: TestClient) -> None:
    plan(client, zucchini_risotto(client), FRI)
    data = send(
        client, "PUT", "/aisle-overrides", {"key": "zucchini", "aisle": "frozen"}, status=200
    )
    assert [g["aisle"] for g in data["aisles"]] == ["frozen"]
    assert to_buy(shopping(client, TUE))["zucchini"]["aisle"] == "frozen"
    body = {"key": "zucchini", "aisle": "nowhere"}
    send(client, "PUT", "/aisle-overrides", body, status=404)


def test_the_aisles_can_be_reordered(client: TestClient) -> None:
    assert client.get("/api/shopping/aisles").json() == {"aisles": list(DEFAULT_AISLES)}
    send(client, "POST", "/manual", {"label": "latte"})
    send(client, "POST", "/manual", {"label": "zucchine"})
    assert [g["aisle"] for g in shopping(client)["aisles"]] == ["produce", "dairy"]

    order = ["dairy", *[a for a in DEFAULT_AISLES if a != "dairy"]]
    response = client.put("/api/shopping/aisles", json={"order": order})
    assert response.status_code == 200 and response.json() == {"aisles": order}
    assert [g["aisle"] for g in shopping(client)["aisles"]] == ["dairy", "produce"]

    for bad in (order[:-1], [*order, "dairy"], [*order[:-1], "nowhere"]):
        response = client.put("/api/shopping/aisles", json={"order": bad})
        assert response.status_code == 400
        assert response.json()["detail"]["code"] == "aisle_order_invalid"
    assert client.get("/api/shopping/aisles").json() == {"aisles": order}
