"""Pantry API (T31, ``docs/API.md`` "Dispensa"): page, product, events, uses of the plan.

The estimate rules are tested in ``test_pantry.py`` (pure domain); here the uses must
come from the plan as the client's ``today`` decides (done meals only: skipped meals,
leftovers and future meals excluded, deleted recipes still counted in the past) and a
product must never become "finito" without an explicit answer.
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.domain.pantry import INITIAL_MARGIN, MARGIN_UP
from app.models.pantry import PantryEvent, PantryProduct
from tests.recipes_helpers import create_recipe

MON = dt.date(2026, 12, 14)
TUE, WED, THU = (MON + dt.timedelta(days=n) for n in (1, 2, 3))
# Risotto for 2 with 200 g of rice, planned for 4: 400 g used per meal.
DOSE = 400.0


def day_after(day: dt.date, days: int = 1) -> dt.date:
    return day + dt.timedelta(days=days)


def pantry(client: TestClient, today: dt.date = MON) -> dict[str, Any]:
    response = client.get(f"/api/pantry?today={today}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def product(client: TestClient, key: str, today: dt.date, status: int = 200) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == status, response.text
    data: dict[str, Any] = response.json()
    return data


def add(client: TestClient, body: dict[str, Any], today: dt.date = MON, status: int = 201) -> Any:
    response = client.post(f"/api/pantry/products?today={today}", json=body)
    assert response.status_code == status, response.text
    return response.json()


def event(
    client: TestClient, key: str, body: dict[str, Any], today: dt.date = MON, status: int = 201
) -> Any:
    response = client.post(f"/api/pantry/product/events?today={today}&key={quote(key)}", json=body)
    assert response.status_code == status, response.text
    return response.json()


def risotto(client: TestClient) -> int:
    recipe = create_recipe(
        client,
        title="Risotto in bianco",
        servings=2,
        ingredients_text="200 g di riso\nsale q.b.\n1 l di acqua",
    )
    rice = next(line for line in recipe["ingredients"] if line["raw_text"] == "200 g di riso")
    assert rice["ingredient_id"] == "rice"
    recipe_id: int = recipe["id"]
    return recipe_id


def slot(client: TestClient, on: dt.date, meal: str = "dinner") -> dict[str, Any]:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={MON}&week={monday}").json()["slots"]
    found: dict[str, Any] = next(
        s for s in slots if s["date"] == on.isoformat() and s["meal"] == meal
    )
    return found


def plan(
    client: TestClient, recipe_id: int, on: dt.date, meal: str = "dinner", **extra: Any
) -> int:
    slot_id: int = slot(client, on, meal)["id"]
    body = {"recipe_id": recipe_id, "people": 4, "servings": 4, **extra}
    response = client.patch(f"/api/plan/slots/{slot_id}?today={MON}", json=body)
    assert response.status_code == 200, response.text
    return slot_id


def skip(client: TestClient, slot_id: int, skipped: bool, today: dt.date) -> None:
    response = client.patch(f"/api/plan/slots/{slot_id}?today={today}", json={"skipped": skipped})
    assert response.status_code == 200, response.text


def bought_rice(client: TestClient, grams: float = 1000, today: dt.date = MON) -> None:
    add(client, {"ingredient_id": "rice", "quantity": {"amount": grams, "unit": "g"}}, today)


def rice(client: TestClient, today: dt.date) -> dict[str, Any]:
    return product(client, "rice", today)


def stored_margin(key: str) -> float:
    with Session(get_engine()) as session:
        row = session.exec(select(PantryProduct).where(PantryProduct.item_key == key)).one()
        return row.margin


# --- the page ---------------------------------------------------------------------------


def test_an_empty_pantry_has_three_empty_tabs_and_proposes_the_typical_stock(
    client: TestClient,
) -> None:
    data = pantry(client)
    assert (data["fresh"], data["stock"], data["long_life"]) == ([], [], [])
    proposal = data["stock_proposal"]
    ids = [item["ingredient_id"] for item in proposal["items"]]
    assert proposal["open"] is True
    assert {"coffee", "olive_oil", "salt", "rice"} <= set(ids) and "water" not in ids
    names = [item["name_it"] for item in proposal["items"]]
    assert names == sorted(names, key=str.casefold)


def test_today_is_required(client: TestClient) -> None:
    assert client.get("/api/pantry").status_code == 422
    assert client.post("/api/pantry/products", json={"label": "pane"}).status_code == 422


def test_add_mozzarella_with_pieces_and_an_expiry_date(client: TestClient) -> None:
    expires = day_after(MON, 3)
    item = add(
        client,
        {
            "ingredient_id": "mozzarella",
            "quantity": {"amount": 2, "unit": "piece"},
            "expires_on": expires.isoformat(),
        },
    )
    assert item["item_key"] == "mozzarella" and item["tab"] == "fresh"
    assert item["amount"] == pytest.approx(250)  # 2 x 125 g, the catalog's weight per piece
    assert item["shown"]["unit"] == "g" and item["shown"]["amount"] == 250
    assert (item["status"], item["confidence"], item["level"]) == ("in_casa", "high", 1.0)
    assert (item["expires_on"], item["expiring_soon"]) == (expires.isoformat(), True)
    assert item["last_purchase_on"] == MON.isoformat()
    assert [i["item_key"] for i in pantry(client)["fresh"]] == ["mozzarella"]
    # After the expiry date the product is uncertain: in doubt, check it.
    later = product(client, "mozzarella", day_after(expires))
    assert (later["status"], later["confidence"]) == ("incerto", "low")
    assert "expired" in later["reasons"]


def test_add_by_text_creates_a_text_product_or_finds_the_catalog_entry(
    client: TestClient,
) -> None:
    text = add(client, {"label": "  Erbette   di Campo "})
    assert (text["item_key"], text["ingredient_id"], text["name_it"]) == (
        "erbette di campo",
        None,
        "erbette di campo",
    )
    assert (text["kind"], text["unit"], text["status"], text["usual_package"]) == (
        "fresh",
        "piece",
        "in_casa",
        None,
    )
    assert add(client, {"label": "Mozzarelle"})["item_key"] == "mozzarella"  # a synonym
    grams = add(client, {"label": "Farro perlato", "quantity": {"amount": 500, "unit": "g"}})
    assert (grams["unit"], grams["amount"]) == ("g", 500)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"ingredient_id": "rice", "label": "riso"},
        {"label": "   "},
        {"label": "x" * 81},
        {"ingredient_id": "rice", "quantity": {"amount": 0, "unit": "g"}},
        {"ingredient_id": "rice", "quantity": {"amount": 1, "unit": "kg"}},
        {"ingredient_id": "rice", "source": "list"},
        {"ingredient_id": "rice", "unexpected": True},
    ],
)
def test_invalid_additions_are_rejected(client: TestClient, body: dict[str, Any]) -> None:
    add(client, body, status=422)


def test_errors_of_an_addition_are_codes(client: TestClient) -> None:
    missing = add(client, {"ingredient_id": "unicorn"}, status=404)
    assert missing["detail"] == {"code": "ingredient_not_found", "params": {"id": "unicorn"}}
    packs = add(
        client,
        {"ingredient_id": "mozzarella", "quantity": {"amount": 1, "unit": "pack"}},
        status=400,
    )
    assert packs["detail"] == {
        "code": "quantity_not_convertible",
        "params": {"unit": "pack", "product_unit": "g"},
    }
    assert product(client, "mozzarella", MON, status=404)["detail"]["code"] == (
        "pantry_product_not_found"
    )


def test_usual_packs_and_purchases_without_quantity(client: TestClient) -> None:
    rice_item = add(client, {"ingredient_id": "rice", "quantity": {"amount": 2, "unit": "pack"}})
    assert rice_item["amount"] == 2000 and rice_item["tab"] == "long_life"
    coffee = add(client, {"ingredient_id": "coffee"})
    assert (coffee["amount"], coffee["confidence"]) == (250, "medium")  # the usual pack
    assert "purchased_usual_package" in coffee["reasons"]


# --- what the page shows of the estimate (FIX-20) ---------------------------------------


def shown_on_page(client: TestClient, key: str, today: dt.date) -> dict[str, Any]:
    data = pantry(client, today)
    items = data["fresh"] + data["stock"] + data["long_life"]
    found: dict[str, Any] = next(item for item in items if item["item_key"] == key)["shown"]
    return found


def test_the_page_never_shows_more_than_the_estimate(client: TestClient) -> None:
    """Final check (FIX-20): rice 136 g was "circa 140 g", broth 425 ml "circa 430 ml"."""
    recipe_id = risotto(client)
    bought_rice(client, 136 + DOSE * INITIAL_MARGIN)
    plan(client, recipe_id, MON)  # done on Tuesday: 136 g left
    assert rice(client, TUE)["amount"] == pytest.approx(136)
    assert shown_on_page(client, "rice", TUE) == {
        "amount": 130,
        "unit": "g",
        "whole": 130,
        "fraction": None,
        "exact": None,
        "below": False,
    }
    broth = add(
        client, {"ingredient_id": "vegetable_broth", "quantity": {"amount": 425, "unit": "ml"}}
    )
    assert broth["amount"] == 425 and broth["shown"]["amount"] == 420
    assert shown_on_page(client, "vegetable_broth", TUE)["amount"] == 420
    assert product(client, "vegetable_broth", TUE)["shown"]["amount"] == 420


def test_a_small_estimate_is_shown_as_less_than_the_first_step_not_as_zero(
    client: TestClient,
) -> None:
    egg = add(client, {"ingredient_id": "egg", "quantity": {"amount": 0.3, "unit": "piece"}})
    assert egg["amount"] == pytest.approx(0.3) and egg["status"] == "in_casa"
    assert egg["shown"] == {
        "amount": 0.5,
        "unit": "piece",
        "whole": 0,
        "fraction": "1/2",
        "exact": None,
        "below": True,
    }


# --- the plan's uses (the acceptance criterion and the adversarial cases) -------------------


def test_a_meal_marked_skipped_restores_the_estimate(client: TestClient) -> None:
    recipe_id = risotto(client)
    bought_rice(client)
    dinner = plan(client, recipe_id, MON)
    eaten = rice(client, TUE)
    assert eaten["amount"] == pytest.approx(1000 - DOSE * INITIAL_MARGIN)

    skip(client, dinner, True, TUE)
    restored = rice(client, TUE)
    assert restored["amount"] == pytest.approx(1000)
    assert (restored["status"], restored["confidence"]) == ("ok", "high")

    skip(client, dinner, False, TUE)  # "annulla": the meal is done again
    assert rice(client, TUE)["amount"] == pytest.approx(eaten["amount"])


def test_a_planned_meal_counts_as_done_when_its_day_passes(client: TestClient) -> None:
    recipe_id = risotto(client)
    bought_rice(client)
    plan(client, recipe_id, TUE)
    assert rice(client, TUE)["amount"] == pytest.approx(1000)  # today's dinner: not yet
    assert rice(client, WED)["amount"] == pytest.approx(1000 - DOSE * INITIAL_MARGIN)


def test_a_future_meal_never_lowers_the_estimate(client: TestClient) -> None:
    recipe_id = risotto(client)
    bought_rice(client)
    plan(client, recipe_id, THU)
    plan(client, recipe_id, WED, meal="lunch")
    assert rice(client, TUE)["amount"] == pytest.approx(1000)


def test_leftovers_do_not_use_the_products_a_second_time(client: TestClient) -> None:
    recipe_id = risotto(client)
    bought_rice(client)
    dinner = plan(client, recipe_id, MON, people=2, servings=4)
    response = client.post(f"/api/plan/slots/{dinner}/leftovers?today={MON}", json={})
    assert response.status_code == 200, response.text
    assert response.json()["slot"]["date"] == TUE.isoformat()
    # Tuesday lunch (the leftovers) is done on Wednesday: only Monday's dose is used.
    assert rice(client, WED)["amount"] == pytest.approx(1000 - DOSE * INITIAL_MARGIN)


def test_a_deleted_recipe_keeps_counting_in_its_past_meals(client: TestClient) -> None:
    recipe_id = risotto(client)
    bought_rice(client)
    plan(client, recipe_id, MON)
    plan(client, recipe_id, THU)  # future: becomes empty with the deletion
    response = client.delete(f"/api/recipes/{recipe_id}?today={TUE}")
    assert response.status_code == 204, response.text
    assert rice(client, TUE)["amount"] == pytest.approx(1000 - DOSE * INITIAL_MARGIN)
    assert rice(client, day_after(THU))["amount"] == pytest.approx(1000 - DOSE * INITIAL_MARGIN)


def test_a_purchase_after_the_meals_realigns_and_earlier_meals_are_ignored(
    client: TestClient,
) -> None:
    recipe_id = risotto(client)
    plan(client, recipe_id, MON, meal="lunch")
    bought_rice(client, 500, today=TUE)
    assert rice(client, WED)["amount"] == pytest.approx(500)


def test_events_after_the_clients_today_do_not_count(client: TestClient) -> None:
    bought_rice(client, today=THU)
    assert product(client, "rice", TUE)["status"] == "sconosciuto"
    assert pantry(client, TUE)["long_life"] == []  # nothing known on Tuesday
    assert [i["item_key"] for i in pantry(client, THU)["long_life"]] == ["rice"]


# --- never "finito" without an explicit answer ------------------------------------------------


def test_meals_that_use_up_the_estimate_never_make_it_finished(client: TestClient) -> None:
    recipe_id = risotto(client)
    bought_rice(client, 500)
    plan(client, recipe_id, MON)
    plan(client, recipe_id, TUE)
    item = rice(client, THU)
    assert item["amount"] == 0
    # D16 (a): the counted meals alone emptied it: "basso", confidence not lowered for the
    # zero alone, never "finito".
    assert (item["status"], item["confidence"], item["answer"]) == ("basso", "high", None)
    assert "estimate_zero" in item["reasons"]


@pytest.mark.parametrize(
    "body",
    [
        {"type": "have"},
        {"type": "enough"},
        {"type": "running_low"},
        {"type": "to_buy"},
        {"type": "fresh_uncertain"},
        {"type": "manual_set", "quantity": {"amount": 1, "unit": "g"}},
        {"type": "purchase"},
    ],
)
def test_no_answer_but_finished_makes_a_product_finished(
    client: TestClient, body: dict[str, Any]
) -> None:
    add(client, {"ingredient_id": "mozzarella"})
    add(client, {"ingredient_id": "rice", "quantity": {"amount": 100, "unit": "g"}})
    for key in ("mozzarella", "rice"):
        item = event(client, key, body, TUE)
        assert item["status"] != "finito" and item["stock_state"] != "finished", item


def test_finished_is_an_explicit_answer_that_removes_the_expiry_date(client: TestClient) -> None:
    add(client, {"ingredient_id": "mozzarella", "expires_on": day_after(MON, 2).isoformat()})
    add(client, {"ingredient_id": "zucchini"})
    finished = event(client, "mozzarella", {"type": "finished"}, TUE)
    assert (finished["status"], finished["answer"], finished["expires_on"]) == (
        "finito",
        "finished",
        None,
    )
    # Finished products go to the end of their tab ("mozzarella" < "zucchine" otherwise).
    assert [i["item_key"] for i in pantry(client, TUE)["fresh"]] == ["zucchini", "mozzarella"]
    back = event(client, "mozzarella", {"type": "have"}, WED)
    assert (back["status"], back["answer"]) == ("in_casa", None)


# --- answers ---------------------------------------------------------------------------------


def test_have_brings_the_need_until_sunday(client: TestClient) -> None:
    recipe_id = risotto(client)
    plan(client, recipe_id, THU)
    item = event(client, "rice", {"type": "have"}, TUE)  # a catalog id: created
    assert (item["amount"], item["confidence"], item["status"]) == (DOSE, "medium", "ok")


def test_finished_while_the_estimate_said_enough_raises_the_margin(client: TestClient) -> None:
    bought_rice(client)
    event(client, "rice", {"type": "finished"}, TUE)
    assert stored_margin("rice") == pytest.approx(INITIAL_MARGIN * MARGIN_UP)
    event(client, "rice", {"type": "have"}, WED)  # the estimate was 0 and "I have it" is right
    assert stored_margin("rice") < INITIAL_MARGIN * MARGIN_UP


def test_running_low_on_a_stock_and_manual_amounts(client: TestClient) -> None:
    add(client, {"ingredient_id": "coffee", "quantity": {"amount": 1, "unit": "pack"}})
    client.patch(f"/api/pantry/product?today={MON}&key=coffee", json={"is_stock": True})
    low = event(client, "coffee", {"type": "running_low"}, TUE)
    assert (low["tab"], low["stock_state"], low["status"]) == ("stock", "running_low", "basso")
    assert low["amount"] == pytest.approx(50)  # LOW_FRACTION of the usual 250 g pack
    about = event(
        client, "coffee", {"type": "manual_set", "quantity": {"amount": 200, "unit": "g"}}, WED
    )
    assert (about["amount"], about["stock_state"], about["confidence"]) == (200, "ok", "medium")


@pytest.mark.parametrize(
    "body",
    [
        {"type": "manual_set"},
        {"type": "have", "quantity": {"amount": 1, "unit": "g"}},
        {"type": "eaten"},
        {"type": "have", "source": "fridge"},
    ],
)
def test_invalid_events_are_rejected(client: TestClient, body: dict[str, Any]) -> None:
    event(client, "rice", body, status=422)


def test_events_on_unknown_products(client: TestClient) -> None:
    missing = event(client, "pane di ieri", {"type": "finished"}, status=404)
    assert missing["detail"] == {
        "code": "pantry_product_not_found",
        "params": {"key": "pane di ieri"},
    }
    with Session(get_engine()) as session:
        assert session.exec(select(PantryEvent)).all() == []
    egg = event(client, "egg", {"type": "running_low", "source": "question"})
    assert egg["item_key"] == "egg" and egg["unit"] == "piece"


# --- the product's sheet ---------------------------------------------------------------------


def test_patch_stock_kind_and_expiry(client: TestClient) -> None:
    add(client, {"ingredient_id": "parmigiano_reggiano"})
    url = f"/api/pantry/product?today={MON}&key=parmigiano_reggiano"
    stock = client.patch(url, json={"is_stock": True})
    assert stock.status_code == 200 and stock.json()["tab"] == "stock"
    fresh = client.patch(url, json={"is_stock": False, "kind": "fresh"}).json()
    assert (fresh["tab"], fresh["kind"]) == ("fresh", "fresh")
    dated = client.patch(url, json={"expires_on": day_after(MON, 10).isoformat()}).json()
    assert (dated["expires_on"], dated["expiring_soon"]) == (day_after(MON, 10).isoformat(), False)
    cleared = client.patch(url, json={"expires_on": None}).json()
    assert cleared["expires_on"] is None and cleared["kind"] == "fresh"


@pytest.mark.parametrize(
    "body", [{}, {"kind": None}, {"is_stock": None}, {"kind": "frozen"}, {"margin": 2}]
)
def test_invalid_patches_are_rejected(client: TestClient, body: dict[str, Any]) -> None:
    add(client, {"ingredient_id": "rice"})
    response = client.patch(f"/api/pantry/product?today={MON}&key=rice", json=body)
    assert response.status_code == 422, response.text


def test_patch_of_an_unknown_product(client: TestClient) -> None:
    response = client.patch(f"/api/pantry/product?today={MON}&key=rice", json={"is_stock": True})
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "pantry_product_not_found"


# --- the stock proposal ----------------------------------------------------------------------


def test_confirming_a_typical_stock_writes_i_have_it(client: TestClient) -> None:
    response = client.post(
        f"/api/pantry/stock-proposal/confirm?today={MON}", json={"ingredient_id": "coffee"}
    )
    assert response.status_code == 201, response.text
    coffee = response.json()
    assert (coffee["tab"], coffee["is_stock"], coffee["status"]) == ("stock", True, "ok")
    assert "answered_have" in coffee["reasons"]
    data = pantry(client)
    assert [i["item_key"] for i in data["stock"]] == ["coffee"]
    assert "coffee" not in [i["ingredient_id"] for i in data["stock_proposal"]["items"]]
    assert data["stock_proposal"]["open"] is True


def test_errors_of_the_stock_proposal(client: TestClient) -> None:
    url = f"/api/pantry/stock-proposal/confirm?today={MON}"
    missing = client.post(url, json={"ingredient_id": "unicorn"})
    assert missing.status_code == 404
    not_stock = client.post(url, json={"ingredient_id": "mozzarella"})
    assert not_stock.status_code == 400
    assert not_stock.json()["detail"] == {
        "code": "not_a_stock_candidate",
        "params": {"id": "mozzarella"},
    }


def test_closing_the_stock_proposal_is_remembered(client: TestClient) -> None:
    for _ in range(2):
        response = client.post(f"/api/pantry/stock-proposal/close?today={MON}")
        assert response.status_code == 204
    proposal = pantry(client)["stock_proposal"]
    assert proposal["open"] is False and proposal["items"]
