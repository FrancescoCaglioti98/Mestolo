"""Meal cards and ratings API (T50, ``docs/API.md`` "Card dei pasti e valutazioni").

The rules are tested in ``test_cards_domain.py``; here: which meals get a card with the
client's ``today``, 👍/👎 in one tap (a rating, never a pantry event), the optional
details, a fresh chip finished (an explicit ``fresh_finished`` event from the card) and
undone, the ✕, the statistics of the recipe page, and the adversarial cases: an ignored
card never makes a product "finito" nor raises the estimate.
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.models.pantry import PantryEvent, PantryProduct
from app.models.plan import MealCard, MealSlot
from app.models.recipes import Rating
from tests.recipes_helpers import create_recipe

MON = dt.date(2027, 11, 1)
TUE, WED, THU = (MON + dt.timedelta(days=n) for n in (1, 2, 3))


def lasagne(client: TestClient) -> int:
    """Lasagne for 2: basil "q.b." (a fresh chip without quantity), 250 g of ricotta
    (fresh with quantity) and 200 g of pasta (long-life)."""
    recipe = create_recipe(
        client,
        title="Lasagne della card",
        servings=2,
        ingredients_text="basilico q.b.\n250 g di ricotta\n200 g di pasta",
    )
    ids = {line["ingredient_id"] for line in recipe["ingredients"]}
    assert {"basil", "ricotta", "pasta"} <= ids, ids
    recipe_id: int = recipe["id"]
    return recipe_id


def slot_id(client: TestClient, on: dt.date, meal: str = "dinner") -> int:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={MON}&week={monday}").json()["slots"]
    found: int = next(s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == meal)
    return found


def plan(client: TestClient, recipe_id: int, on: dt.date = MON, meal: str = "dinner") -> int:
    sid = slot_id(client, on, meal)
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2}
    response = client.patch(f"/api/plan/slots/{sid}?today={MON}", json=body)
    assert response.status_code == 200, response.text
    return sid


def set_slot(sid: int, **fields: Any) -> None:
    """Write slot fields the plan API does not expose to a past day (cooked_at, kind)."""
    with Session(get_engine()) as session:
        slot = session.get(MealSlot, sid)
        assert slot is not None
        for name, value in fields.items():
            setattr(slot, name, value)
        session.add(slot)
        session.commit()


def buy(client: TestClient, key: str, amount: float | None = None, today: dt.date = MON) -> None:
    body: dict[str, Any] = {"ingredient_id": key}
    if amount is not None:
        body["quantity"] = {"amount": amount, "unit": "g"}
    response = client.post(f"/api/pantry/products?today={today}", json=body)
    assert response.status_code == 201, response.text


def product(client: TestClient, key: str, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def cards(client: TestClient, today: dt.date) -> list[dict[str, Any]]:
    response = client.get(f"/api/cards?today={today}")
    assert response.status_code == 200, response.text
    data: list[dict[str, Any]] = response.json()["cards"]
    return data


def card(client: TestClient, sid: int, today: dt.date, status: int = 200) -> dict[str, Any]:
    response = client.get(f"/api/cards/{sid}?today={today}")
    assert response.status_code == status, response.text
    data: dict[str, Any] = response.json()
    return data


def verdict(
    client: TestClient, sid: int, value: str, today: dt.date = TUE, status: int = 200
) -> Any:
    response = client.put(f"/api/cards/{sid}/verdict?today={today}", json={"verdict": value})
    assert response.status_code == status, response.text
    return response.json()


def finished(
    client: TestClient, sid: int, key: str, today: dt.date = TUE, status: int = 200
) -> Any:
    response = client.post(f"/api/cards/{sid}/fresh/finished?today={today}&key={quote(key)}")
    assert response.status_code == status, response.text
    return response.json()


def events(key: str) -> list[PantryEvent]:
    with Session(get_engine()) as session:
        statement = select(PantryEvent).where(PantryEvent.item_key == key)
        return list(session.exec(statement))


def chips(data: dict[str, Any]) -> dict[str, bool]:
    return {chip["item_key"]: chip["finished"] for chip in data["fresh"]}


@pytest.fixture
def dinner(client: TestClient) -> int:
    """Monday's dinner (lasagne) with basil bought without quantity and 250 g of ricotta."""
    sid = plan(client, lasagne(client))
    buy(client, "basil")
    buy(client, "ricotta", 250)
    buy(client, "pasta", 500)
    return sid


# --- which meals have a card -----------------------------------------------------------


def test_today_is_required(client: TestClient) -> None:
    assert client.get("/api/cards").status_code == 422
    assert client.post("/api/cards/1/dismiss").status_code == 422


def test_the_card_of_a_done_meal_is_open_the_day_after_and_gone_after_two_days(
    client: TestClient, dinner: int
) -> None:
    assert cards(client, MON) == []  # not done yet
    [shown] = cards(client, TUE)
    assert shown["slot_id"] == dinner and shown["open"] is True
    assert (shown["date"], shown["meal"], shown["expires_on"]) == (str(MON), "dinner", str(WED))
    assert shown["recipe"]["title"] == "Lasagne della card" and shown["recipe"]["deleted"] is False
    assert shown["verdict"] is None and shown["details"] == {
        "stars": None,
        "effort": None,
        "notes": None,
        "make_again": None,
    }
    # The chips: basil (no quantity) and ricotta (250 g used of 250 g); pasta is long-life.
    assert chips(shown) == {"basil": False, "ricotta": False}
    assert [c["name_it"] for c in shown["fresh"]] == ["basilico", "ricotta"]
    assert cards(client, WED) == []
    assert card(client, dinner, WED)["open"] is False


def test_a_meal_cooked_today_has_its_card_today(client: TestClient, dinner: int) -> None:
    set_slot(dinner, cooked_at=dt.datetime(2027, 11, 1, 20, 0, tzinfo=dt.UTC))
    assert [c["slot_id"] for c in cards(client, MON)] == [dinner]


def test_the_most_recent_card_comes_first(client: TestClient, dinner: int) -> None:
    lunch = plan(client, lasagne(client), TUE, "lunch")
    supper = plan(client, lasagne(client), TUE, "dinner")
    set_slot(lunch, cooked_at=dt.datetime(2027, 11, 2, 12, 0, tzinfo=dt.UTC))
    set_slot(supper, cooked_at=dt.datetime(2027, 11, 2, 20, 0, tzinfo=dt.UTC))
    assert [c["slot_id"] for c in cards(client, TUE)] == [supper, lunch, dinner]


def test_skipped_leftover_and_future_meals_have_no_card(client: TestClient, dinner: int) -> None:
    lunch = plan(client, lasagne(client), MON, "lunch")
    set_slot(lunch, kind="leftover", leftover_of_slot_id=None)
    future = plan(client, lasagne(client), WED)
    response = client.patch(f"/api/plan/slots/{dinner}?today={TUE}", json={"skipped": True})
    assert response.status_code == 200, response.text
    assert cards(client, TUE) == []
    for sid in (dinner, lunch, future):
        error = card(client, sid, TUE, status=404)
        assert error["detail"] == {"code": "card_not_found", "params": {"slot_id": sid}}
        verdict(client, sid, "liked", status=404)
    card(client, 999_999, TUE, status=404)


# --- 👍 / 👎 and details -------------------------------------------------------------------


def test_a_verdict_is_one_tap_and_writes_no_pantry_event(client: TestClient, dinner: int) -> None:
    before = {key: len(events(key)) for key in ("basil", "ricotta", "pasta")}
    data = verdict(client, dinner, "liked")
    assert data["verdict"] == "liked" and data["open"] is True
    assert chips(data) == {"basil": False, "ricotta": False}  # untouched chips stay
    assert {key: len(events(key)) for key in before} == before
    assert product(client, "basil", TUE)["status"] == "in_casa"
    # Changing one's mind rewrites the same rating.
    assert verdict(client, dinner, "disliked")["verdict"] == "disliked"
    with Session(get_engine()) as session:
        ratings = list(session.exec(select(Rating)))
        card_row = session.exec(select(MealCard)).one()
    assert [(r.slot_id, r.verdict, r.date) for r in ratings] == [(dinner, "disliked", MON)]
    assert card_row.answered_at is not None and card_row.dismissed_at is None


def test_the_recipe_page_counts_the_card_ratings(client: TestClient, dinner: int) -> None:
    recipe_id = card(client, dinner, TUE)["recipe"]["id"]
    verdict(client, dinner, "liked")
    response = client.patch(f"/api/cards/{dinner}/details?today={TUE}", json={"stars": 4})
    assert response.status_code == 200, response.text
    stats = client.get(f"/api/recipes/{recipe_id}?today={TUE}").json()["stats"]
    assert (stats["times_cooked"], stats["liked"], stats["disliked"]) == (1, 1, 0)
    assert (stats["stars_avg"], stats["stars_count"]) == (4.0, 1)
    # The meal marked "saltato" afterwards: its rating no longer counts (and back).
    url = f"/api/plan/slots/{dinner}?today={TUE}"
    assert client.patch(url, json={"skipped": True}).status_code == 200
    stats = client.get(f"/api/recipes/{recipe_id}?today={TUE}").json()["stats"]
    assert (stats["times_cooked"], stats["liked"], stats["stars_count"]) == (0, 0, 0)
    assert client.patch(url, json={"skipped": False}).status_code == 200
    stats = client.get(f"/api/recipes/{recipe_id}?today={TUE}").json()["stats"]
    assert (stats["liked"], stats["stars_count"]) == (1, 1)


def test_details_are_optional_and_need_a_verdict(client: TestClient, dinner: int) -> None:
    url = f"/api/cards/{dinner}/details?today={TUE}"
    response = client.patch(url, json={"stars": 5})
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == {"code": "card_not_answered", "params": {"slot_id": dinner}}
    verdict(client, dinner, "liked")
    body = {"stars": 5, "effort": "too_complex", "notes": "  Più besciamella ", "make_again": True}
    data = client.patch(url, json=body).json()
    assert data["details"] == {
        "stars": 5,
        "effort": "too_complex",
        "notes": "Più besciamella",
        "make_again": True,
    }
    # One key at a time; null removes it; the others stay.
    data = client.patch(url, json={"notes": "", "stars": None}).json()
    assert data["details"] == {
        "stars": None,
        "effort": "too_complex",
        "notes": None,
        "make_again": True,
    }
    for bad in ({}, {"stars": 6}, {"effort": "hard"}, {"other": 1}, {"notes": "x" * 1001}):
        assert client.patch(url, json=bad).status_code == 422, bad


def test_a_closed_card_takes_no_answer(client: TestClient, dinner: int) -> None:
    error = verdict(client, dinner, "liked", today=WED, status=409)
    assert error["detail"] == {"code": "card_closed", "params": {"slot_id": dinner}}
    finished(client, dinner, "basil", today=WED, status=409)
    assert client.post(f"/api/cards/{dinner}/dismiss?today={TUE}").status_code == 204
    verdict(client, dinner, "liked", today=TUE, status=409)
    with Session(get_engine()) as session:
        assert list(session.exec(select(Rating))) == []


# --- fresh products finished from the card -------------------------------------------------


def test_a_fresh_chip_tapped_is_an_explicit_finished_event_from_the_card(
    client: TestClient, dinner: int
) -> None:
    data = finished(client, dinner, "basil")
    assert chips(data) == {"basil": True, "ricotta": False}
    [row] = [e for e in events("basil") if e.type != "purchase"]
    assert (row.type, row.source) == ("fresh_finished", "card")
    assert product(client, "basil", TUE)["status"] == "finito"
    # Already finished, or not a chip of this card: refused.
    error = finished(client, dinner, "basil", status=400)
    assert error["detail"] == {"code": "card_fresh_not_on_card", "params": {"key": "basil"}}
    finished(client, dinner, "pasta", status=400)


def test_a_fresh_chip_tap_can_be_undone(client: TestClient, dinner: int) -> None:
    finished(client, dinner, "ricotta")
    url = f"/api/cards/{dinner}/fresh/finished?today={TUE}&key=ricotta"
    response = client.delete(url)
    assert response.status_code == 200, response.text
    assert chips(response.json()) == {"basil": False, "ricotta": False}
    assert [e.type for e in events("ricotta")] == ["purchase"]
    assert product(client, "ricotta", TUE)["status"] != "finito"
    again = client.delete(url)
    assert again.status_code == 400
    assert again.json()["detail"]["code"] == "card_fresh_not_finished"


def stored(key: str) -> tuple[float, dt.date | None]:
    """The fields of the product row an answer may change: margin and expiry date."""
    with Session(get_engine()) as session:
        row = session.exec(select(PantryProduct).where(PantryProduct.item_key == key)).one()
        return row.margin, row.expires_on


def expire(client: TestClient, key: str, on: dt.date | None, today: dt.date = MON) -> None:
    url = f"/api/pantry/product?today={today}&key={quote(key)}"
    response = client.patch(url, json={"expires_on": None if on is None else on.isoformat()})
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("expires_on", [THU, None], ids=["with-expiry", "without-expiry"])
@pytest.mark.parametrize("key", ["ricotta", "basil"], ids=["with-amount", "without-amount"])
def test_an_undone_tap_leaves_the_product_exactly_as_it_was(
    client: TestClient, dinner: int, key: str, expires_on: dt.date | None
) -> None:
    """FIX-14: the tap clears the expiry date and may calibrate the margin (the ricotta's
    estimate is above zero); "Annulla" puts both back, so the estimate of every later
    day is the one of the product never tapped."""
    if key == "ricotta":
        buy(client, "ricotta", 50)  # 300 g: a little is left after the dinner, still a chip
        assert product(client, "ricotta", TUE)["amount"] > 0
        assert "ricotta" in chips(card(client, dinner, TUE))
    expire(client, key, expires_on)
    before = stored(key)
    days = (TUE, WED, THU + dt.timedelta(days=1))
    seen = [product(client, key, day) for day in days]

    finished(client, dinner, key)
    assert stored(key)[1] is None
    if key == "ricotta":
        assert stored(key)[0] > before[0]  # the tap did calibrate: the undo must restore it
    response = client.delete(f"/api/cards/{dinner}/fresh/finished?today={TUE}&key={key}")
    assert response.status_code == 200, response.text

    assert stored(key) == before
    assert [product(client, key, day) for day in days] == seen


def test_an_expiry_written_after_the_tap_is_kept_by_the_undo(
    client: TestClient, dinner: int
) -> None:
    expire(client, "basil", WED)
    finished(client, dinner, "basil")
    expire(client, "basil", THU, today=TUE)  # a new date written by hand after the tap
    response = client.delete(f"/api/cards/{dinner}/fresh/finished?today={TUE}&key=basil")
    assert response.status_code == 200, response.text
    assert product(client, "basil", TUE)["expires_on"] == THU.isoformat()


def test_a_product_finished_from_the_pantry_page_is_not_the_card_s_to_undo(
    client: TestClient, dinner: int
) -> None:
    response = client.post(
        f"/api/pantry/product/events?today={TUE}&key=basil", json={"type": "finished"}
    )
    assert response.status_code == 201
    assert "basil" not in chips(card(client, dinner, TUE))
    response = client.delete(f"/api/cards/{dinner}/fresh/finished?today={TUE}&key=basil")
    assert response.status_code == 400


# --- ignored cards (adversarial, PIANO.md §4.8) --------------------------------------------


def test_an_ignored_card_makes_its_fresh_uncertain_after_two_days_never_finished(
    client: TestClient, dinner: int
) -> None:
    tuesday = {key: product(client, key, TUE) for key in ("basil", "ricotta", "pasta")}
    assert tuesday["basil"]["status"] == "in_casa"
    for today in (WED, THU, MON + dt.timedelta(days=4)):
        later = {key: product(client, key, today) for key in tuesday}
        for key in ("basil", "ricotta"):
            assert later[key]["status"] == "incerto", (key, today)
            assert later[key]["confidence"] == "low"
            assert "card_ignored" in later[key]["reasons"]
        for key, state in later.items():
            assert state["status"] != "finito"
            if tuesday[key]["amount"] is None:
                assert state["amount"] is None
            else:
                assert state["amount"] is not None and state["amount"] <= tuesday[key]["amount"]
        assert "card_ignored" not in later["pasta"]["reasons"]  # long-life: not a chip
    # Nothing was written: the ignored card is only a reading.
    assert [e.type for e in events("basil")] == ["purchase"]
    with Session(get_engine()) as session:
        assert list(session.exec(select(MealCard))) == []


def test_a_card_with_a_verdict_and_untouched_chips_leaves_the_pantry_as_it_was(
    client: TestClient, dinner: int
) -> None:
    verdict(client, dinner, "liked")
    state = product(client, "basil", THU)
    assert state["status"] == "in_casa" and "card_ignored" not in state["reasons"]
    assert [e.type for e in events("basil")] == ["purchase"]


def test_a_card_closed_without_verdict_counts_as_ignored_from_that_day(
    client: TestClient, dinner: int
) -> None:
    assert client.post(f"/api/cards/{dinner}/dismiss?today={TUE}").status_code == 204
    assert client.post(f"/api/cards/{dinner}/dismiss?today={TUE}").status_code == 204
    assert cards(client, TUE) == []
    state = product(client, "basil", TUE)
    assert (state["status"], state["confidence"]) == ("incerto", "low")
    assert client.post(f"/api/cards/999999/dismiss?today={TUE}").status_code == 404


def test_a_purchase_after_an_ignored_card_brings_the_product_back(
    client: TestClient, dinner: int
) -> None:
    buy(client, "basil", today=THU)
    state = product(client, "basil", THU)
    assert state["status"] == "in_casa" and "card_ignored" not in state["reasons"]


def test_an_ignored_card_of_a_skipped_meal_changes_nothing(client: TestClient, dinner: int) -> None:
    response = client.patch(f"/api/plan/slots/{dinner}?today={TUE}", json={"skipped": True})
    assert response.status_code == 200
    state = product(client, "basil", THU)
    assert state["status"] == "in_casa" and "card_ignored" not in state["reasons"]


def test_a_have_answer_after_an_ignored_card_realigns_the_product(
    client: TestClient, dinner: int
) -> None:
    # "Ce l'ho" on an uncertain fresh product: a new alignment, the uncertainty is gone.
    response = client.post(
        f"/api/pantry/product/events?today={THU}&key=basil", json={"type": "have"}
    )
    assert response.status_code == 201
    assert response.json()["status"] == "in_casa"
