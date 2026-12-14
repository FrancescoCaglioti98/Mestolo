"""Proponimi API (T25, ``docs/API.md`` "Proponimi (T25)", PIANO.md §4.5).

The service only builds the inputs of the pure domain (T24) and stores its results: these
tests check what the owner sees through the API — drafts only on the empty slots from
today, never on free, out, leftover, planned or past slots; "cambia" never proposes a
recipe rejected in this round; "Accetta tutto" turns the drafts into meals (and the
shopping list follows); "Scarta le proposte" removes them; the reasons come from the
wishes of the week and from the pantry.
"""

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db import get_engine
from app.domain.recipes import RECIPE_CATEGORIES
from app.models.plan import MealSlot
from app.services import proposals as service
from tests.recipes_helpers import Q, create_recipe

MON = dt.date(2026, 12, 14)
THU = MON + dt.timedelta(days=3)  # "today" of most tests: Monday to Wednesday are past
NEXT_MON = MON + dt.timedelta(days=7)
DRAFT_FIELDS = ("draft_recipe_id", "draft_reasons", "draft")


def day(offset: int) -> str:
    return (MON + dt.timedelta(days=offset)).isoformat()


def week(client: TestClient, today: dt.date = THU, monday: dt.date = MON) -> list[dict[str, Any]]:
    response = client.get(f"/api/plan?today={today}&week={monday}")
    assert response.status_code == 200, response.text
    slots: list[dict[str, Any]] = response.json()["slots"]
    return slots


def at(slots: list[dict[str, Any]], offset: int, meal: str) -> dict[str, Any]:
    return next(s for s in slots if s["date"] == day(offset) and s["meal"] == meal)


def patch(client: TestClient, slot_id: int, body: dict[str, Any], today: dt.date = THU) -> Any:
    response = client.patch(f"/api/plan/slots/{slot_id}?today={today}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def propose(client: TestClient, today: dt.date = THU, monday: dt.date | None = MON) -> Any:
    query = f"today={today}" + ("" if monday is None else f"&week={monday}")
    response = client.post(f"/api/plan/proposals?{query}")
    assert response.status_code == 200, response.text
    return response.json()


def change(client: TestClient, slot_id: int, today: dt.date = THU, status: int = 200) -> Any:
    response = client.post(f"/api/plan/proposals/slots/{slot_id}/change?today={today}")
    assert response.status_code == status, response.text
    return response.json()


def accept(client: TestClient, today: dt.date = THU) -> Any:
    response = client.post(f"/api/plan/proposals/accept?today={today}&week={MON}")
    assert response.status_code == 200, response.text
    return response.json()


def discard(client: TestClient, today: dt.date = THU) -> Any:
    response = client.delete(f"/api/plan/proposals?today={today}&week={MON}")
    assert response.status_code == 200, response.text
    return response.json()


def recipe(client: TestClient, title: str, **extra: Any) -> int:
    return int(create_recipe(client, title=title, **{"tags": [], **extra})["id"])


def zucchini_uses(client: TestClient, today: dt.date = THU) -> list[tuple[str, str]]:
    """The meals that need zucchini in the shopping list ("a cosa serve")."""
    response = client.get(f"/api/shopping?today={today}")
    assert response.status_code == 200, response.text
    data = response.json()
    items = [i for g in data["aisles"] for i in g["items"]] + data["check"]
    found = [i for i in items if i["key"] == "zucchini"]
    return [(u["date"], u["meal"]) for i in found for u in i["uses"]]


def flag(client: TestClient, recipe_id: int, **flags: bool) -> None:
    response = client.patch(f"/api/recipes/{recipe_id}?{Q}", json=flags)
    assert response.status_code == 200, response.text


def set_draft(slot_id: int, recipe_id: int) -> None:
    """A draft left by an earlier round (e.g. on a day that is now past)."""
    with Session(get_engine()) as session:
        slot = session.get(MealSlot, slot_id)
        assert slot is not None
        slot.draft_recipe_id = recipe_id
        slot.draft_reasons = [{"code": "to_try", "params": {}}]
        slot.draft_rejected = [recipe_id]
        session.add(slot)
        session.commit()


def drafts(slots: list[dict[str, Any]]) -> dict[tuple[str, str], int]:
    return {(s["date"], s["meal"]): s["draft"]["recipe"]["id"] for s in slots if s["draft"]}


def without_drafts(slot: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in slot.items() if k not in DRAFT_FIELDS}


@pytest.fixture
def full_week(client: TestClient) -> dict[str, int]:
    """Thursday: lunch free, dinner planned for 2 (its leftovers on Friday lunch); Friday
    dinner out; a stale draft on Tuesday (past). Saturday and Sunday are empty."""
    ids = {name: recipe(client, name) for name in ("Pasta", "Risotto", "Zuppa", "Torta")}
    slots = week(client)
    patch(client, at(slots, 3, "lunch")["id"], {"kind": "free"})
    dinner = patch(client, at(slots, 3, "dinner")["id"], {"recipe_id": ids["Pasta"]})["slot"]
    patch(client, dinner["id"], {"people": 1, "servings": 2})
    response = client.post(f"/api/plan/slots/{dinner['id']}/leftovers?today={THU}", json={})
    assert response.status_code == 200, response.text
    assert response.json()["slot"]["date"] == day(4)
    patch(client, at(slots, 4, "dinner")["id"], {"kind": "out"})
    set_draft(at(slots, 1, "dinner")["id"], ids["Zuppa"])
    return ids


# --- Proponimi ------------------------------------------------------------------------------


def test_proponimi_fills_only_the_empty_slots_from_today(
    client: TestClient, full_week: dict[str, int]
) -> None:
    before = week(client)
    assert at(before, 1, "dinner")["draft"] is None  # a past draft is never shown
    data = propose(client)
    assert (data["outcome"], data["proposed"]) == ("proposed", 4)
    after = data["week"]["slots"]
    assert data["week"]["week_start"] == MON.isoformat()
    weekend = [(day(d), m) for d in (5, 6) for m in ("lunch", "dinner")]
    assert sorted(drafts(after)) == sorted(weekend)
    assert set(drafts(after).values()) <= set(full_week.values())
    # Past, free, out, leftover and planned slots are not touched in any other field.
    for old, new in zip(before, after, strict=True):
        assert without_drafts(old) == without_drafts(new)
        if (new["date"], new["meal"]) not in weekend:
            assert (new["draft_recipe_id"], new["draft_reasons"], new["draft"]) == (None, [], None)
    # The stale draft of Tuesday is gone from the database too.
    assert at(week(client, MON), 1, "dinner")["draft_recipe_id"] is None
    # A draft is not a meal: the slot stays empty.
    assert {s["kind"] for s in after if s["draft"]} == {"empty"}


def test_a_draft_shows_the_recipe_and_only_positive_reasons(client: TestClient) -> None:
    fish = recipe(client, "Orata al forno", tags=["pesce"], ingredients_text="2 zucchine\n1 orata")
    flag(client, fish, to_try=True)
    response = client.put(
        f"/api/wishes?today={THU}&week={MON}",
        json={"tags": ["pesce"], "words": [], "ingredients": [{"ingredient_id": "zucchini"}]},
    )
    assert response.status_code == 200, response.text
    slots = propose(client, today=day_date(6))["week"]["slots"]
    draft = at(slots, 6, "lunch")["draft"]
    assert draft["recipe"]["id"] == fish and draft["recipe"]["title"] == "Orata al forno"
    assert draft["reasons"] == [
        {"code": "to_try", "params": {}},
        {"code": "wish", "params": {"wish": "pesce"}},
    ]
    # "Da provare" is taken: the next draft (variety) shows the ingredient with its names.
    flag(client, fish, to_try=False)
    slots = propose(client, today=day_date(6))["week"]["slots"]
    reasons = at(slots, 6, "lunch")["draft"]["reasons"]
    assert reasons[1] == {
        "code": "uses_ingredient",
        "params": {"ingredient_id": "zucchini", "name_it": "zucchina", "name_en": "zucchini"},
    }


def day_date(offset: int) -> dt.date:
    return MON + dt.timedelta(days=offset)


def test_an_expiring_product_of_the_pantry_steers_the_proposal(client: TestClient) -> None:
    plain = recipe(client, "Riso in bianco", ingredients_text="200 g di riso")
    caprese = recipe(client, "Caprese", ingredients_text="1 mozzarella\n2 pomodori")
    response = client.post(
        f"/api/pantry/products?today={THU}",
        json={"ingredient_id": "mozzarella", "expires_on": day(6)},
    )
    assert response.status_code == 201, response.text
    slots = propose(client, today=day_date(6))["week"]["slots"]
    lunch = at(slots, 6, "lunch")["draft"]
    assert lunch["recipe"]["id"] == caprese
    assert {"code": "uses_ingredient", "params": {
        "ingredient_id": "mozzarella", "name_it": "mozzarella", "name_en": "mozzarella"
    }} in lunch["reasons"]  # fmt: skip
    assert at(slots, 6, "dinner")["draft"]["recipe"]["id"] == plain  # variety


def test_proponimi_never_drafts_an_appetizer_a_side_dish_or_a_dessert(client: TestClient) -> None:
    """D14 (a): with a recipe of every category — the excluded ones favorite, to try and
    wished for — the drafts and "cambia" give only primo, secondo, piatto unico, altro;
    an excluded recipe stays assignable by hand."""
    ids = {c: recipe(client, f"Tiramisù {c}", category=c) for c in RECIPE_CATEGORIES}
    excluded = {"appetizer", "side_dish", "dessert"}
    for category in excluded:
        flag(client, ids[category], is_favorite=True, to_try=True)
    response = client.put(
        f"/api/wishes?today={THU}&week={MON}",
        json={"tags": [], "words": [f"tiramisù {c}" for c in excluded], "ingredients": []},
    )
    assert response.status_code == 200, response.text
    data = propose(client)
    drafted = [s for s in data["week"]["slots"] if s["draft"]]
    assert data["proposed"] == len(drafted) == 8  # Thursday to Sunday
    proposable = set(RECIPE_CATEGORIES) - excluded
    assert {s["draft"]["recipe"]["category"] for s in drafted} == proposable
    slot = at(data["week"]["slots"], 6, "dinner")
    seen = {slot["draft"]["recipe"]["category"]}
    while (result := change(client, slot["id"]))["outcome"] == "proposed":
        seen.add(result["slot"]["draft"]["recipe"]["category"])
    assert seen == proposable
    # By hand (the slot sheet, "Aggiungi al piano") a dessert is still a meal.
    meal = patch(client, slot["id"], {"recipe_id": ids["dessert"]})["slot"]
    assert (meal["kind"], meal["recipe"]["category"]) == ("recipe", "dessert")


def test_every_press_of_proponimi_uses_a_new_seed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe(client, "Pasta")
    seeds: list[int] = []

    def fake_seed() -> int:
        seeds.append(len(seeds) + 1)
        return seeds[-1]

    monkeypatch.setattr(service, "new_seed", fake_seed)
    propose(client)
    propose(client)
    assert seeds == [1, 2]


def test_proponimi_outcomes_and_errors(client: TestClient) -> None:
    assert propose(client) == {**propose(client), "outcome": "no_recipes", "proposed": 0}
    recipe(client, "Pasta")
    past = propose(client, today=NEXT_MON, monday=MON)
    assert (past["outcome"], past["proposed"], drafts(past["week"]["slots"])) == (
        "no_empty_slots",
        0,
        {},
    )
    # Default week: the week of today.
    assert propose(client, today=THU, monday=None)["week"]["week_start"] == MON.isoformat()
    response = client.post(f"/api/plan/proposals?today={THU}&week={THU}")
    assert response.status_code == 400
    assert response.json()["detail"] == {"code": "week_not_monday", "params": {"week": str(THU)}}
    assert client.post("/api/plan/proposals").status_code == 422


# --- "cambia" -------------------------------------------------------------------------------


def test_cambia_never_proposes_a_recipe_rejected_in_this_round(client: TestClient) -> None:
    ids = {recipe(client, name) for name in ("Pasta", "Risotto", "Zuppa")}
    sunday = day_date(6)
    slots = propose(client, today=sunday)["week"]["slots"]
    slot = at(slots, 6, "dinner")
    seen = [slot["draft"]["recipe"]["id"]]
    for _ in range(2):
        data = change(client, slot["id"], today=sunday)
        assert data["outcome"] == "proposed"
        seen.append(data["slot"]["draft"]["recipe"]["id"])
    assert sorted(seen) == sorted(ids)  # every "no" counts until the round ends
    last = change(client, slot["id"], today=sunday)
    assert last["outcome"] == "no_other_proposal"
    assert last["slot"]["kind"] == "empty" and last["slot"]["draft"] is None
    # The lunch draft is not touched; a new Proponimi forgets the rejected ones.
    assert at(week(client, sunday), 6, "lunch")["draft"] is not None
    assert at(propose(client, today=sunday)["week"]["slots"], 6, "dinner")["draft"] is not None


def test_cambia_only_on_an_empty_slot_from_today(client: TestClient) -> None:
    rid = recipe(client, "Pasta")
    slots = week(client)
    planned = patch(client, at(slots, 4, "lunch")["id"], {"recipe_id": rid})["slot"]
    for slot_id in (planned["id"], at(slots, 2, "lunch")["id"]):
        data = change(client, slot_id, status=400)
        assert data["detail"] == {"code": "slot_not_proposable", "params": {"id": slot_id}}
    missing = change(client, 999_999, status=404)
    assert missing["detail"]["code"] == "slot_not_found"


# --- "Accetta tutto", "Scarta le proposte", a tap -------------------------------------------


def test_accept_all_turns_the_drafts_into_meals_and_the_list_follows(
    client: TestClient, full_week: dict[str, int]
) -> None:
    patch(client, at(week(client), 5, "dinner")["id"], {"people": 3})
    proposed = drafts(propose(client)["week"]["slots"])
    # A draft is not a meal: only Thursday's planned dinner needs zucchini so far.
    assert zucchini_uses(client) == [(day(3), "dinner")]
    data = accept(client)
    assert data["accepted"] == 4
    slots = data["week"]["slots"]
    for (on, meal), recipe_id in proposed.items():
        slot = next(s for s in slots if (s["date"], s["meal"]) == (on, meal))
        assert slot["kind"] == "recipe" and slot["recipe"]["id"] == recipe_id
        assert slot["draft"] is None and slot["draft_reasons"] == []
    assert at(slots, 5, "dinner")["people"] == 3  # people and servings stay
    assert at(slots, 1, "dinner")["kind"] == "empty"  # past: never planned
    assert accept(client)["accepted"] == 0
    # Every recipe of the test uses zucchini: the list follows the accepted meals.
    in_plan_order = sorted(proposed, key=lambda key: (key[0], key[1] == "dinner"))
    assert zucchini_uses(client) == [(day(3), "dinner"), *in_plan_order]


def test_a_draft_of_a_deleted_recipe_is_never_accepted(client: TestClient) -> None:
    rid = recipe(client, "Pasta")
    sunday = day_date(6)
    propose(client, today=sunday)
    assert client.delete(f"/api/recipes/{rid}?today={sunday}").status_code == 204
    data = accept(client, today=sunday)
    assert data["accepted"] == 0
    assert {s["kind"] for s in data["week"]["slots"]} == {"empty"}


def test_discard_removes_the_drafts_and_nothing_else(
    client: TestClient, full_week: dict[str, int]
) -> None:
    before = propose(client)["week"]["slots"]
    data = discard(client)
    assert data["discarded"] == 4
    after = data["week"]["slots"]
    assert drafts(after) == {}
    for old, new in zip(before, after, strict=True):
        assert without_drafts(old) == without_drafts(new)
    assert discard(client)["discarded"] == 0


def test_a_tap_accepts_one_draft_and_emptying_a_draft_slot_removes_it(client: TestClient) -> None:
    recipe(client, "Pasta")
    recipe(client, "Risotto")
    sunday = day_date(6)
    slots = propose(client, today=sunday)["week"]["slots"]
    lunch, dinner = at(slots, 6, "lunch"), at(slots, 6, "dinner")
    accepted = patch(client, lunch["id"], {"recipe_id": lunch["draft"]["recipe"]["id"]}, sunday)
    assert accepted["slot"]["kind"] == "recipe" and accepted["slot"]["draft"] is None
    # A draft dragged elsewhere: the origin is emptied on purpose and loses its draft.
    emptied = patch(client, dinner["id"], {"kind": "empty", "people": 1}, sunday)["slot"]
    assert emptied["draft"] is None and emptied["draft_recipe_id"] is None
    # Changing only the people of a slot keeps its draft.
    slots = propose(client, today=day_date(5))["week"]["slots"]
    saturday = at(slots, 5, "lunch")
    kept = patch(client, saturday["id"], {"people": 2}, day_date(5))["slot"]
    assert kept["draft"] == saturday["draft"]
