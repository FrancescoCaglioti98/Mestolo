"""Plan API (T20, ``docs/API.md`` "Piano"): slots, skipped, done, leftovers, copy of a week."""

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.recipes_helpers import TODAY, create_recipe

MON = TODAY  # 2026-12-14 is a Monday
PREV = MON - dt.timedelta(weeks=1)


def day(offset: int) -> str:
    return (TODAY + dt.timedelta(days=offset)).isoformat()


def week(client: TestClient, monday: dt.date = MON, today: dt.date = TODAY) -> list[dict[str, Any]]:
    response = client.get(f"/api/plan?today={today}&week={monday}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["week_start"] == monday.isoformat()
    slots: list[dict[str, Any]] = body["slots"]
    return slots


def slot_at(
    client: TestClient, offset: int, meal: str = "dinner", today: dt.date = TODAY
) -> dict[str, Any]:
    on = TODAY + dt.timedelta(days=offset)
    monday = on - dt.timedelta(days=on.weekday())
    found = [s for s in week(client, monday, today) if s["date"] == on.isoformat()]
    return next(s for s in found if s["meal"] == meal)


def patch(
    client: TestClient,
    slot_id: int,
    body: dict[str, Any],
    today: dt.date = TODAY,
    status: int = 200,
) -> dict[str, Any]:
    response = client.patch(f"/api/plan/slots/{slot_id}?today={today}", json=body)
    assert response.status_code == status, response.text
    data: dict[str, Any] = response.json()
    return data


def plan_recipe(
    client: TestClient, recipe_id: int, offset: int, meal: str = "dinner", **extra: Any
) -> dict[str, Any]:
    slot = slot_at(client, offset, meal)
    planned: dict[str, Any] = patch(client, slot["id"], {"recipe_id": recipe_id, **extra})["slot"]
    return planned


def put_leftovers(
    client: TestClient, origin_id: int, body: dict[str, Any] | None = None, status: int = 200
) -> dict[str, Any]:
    response = client.post(f"/api/plan/slots/{origin_id}/leftovers?today={TODAY}", json=body)
    assert response.status_code == status, response.text
    data: dict[str, Any] = response.json()
    return data


def error(data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    return data["detail"]["code"], data["detail"]["params"]


# --- slots always present ---------------------------------------------------------------


def test_reading_a_week_creates_its_14_empty_slots_with_the_household_size(
    client: TestClient,
) -> None:
    assert client.patch("/api/settings", json={"household_size": 2}).status_code == 200
    slots = week(client)
    assert [(s["date"], s["meal"]) for s in slots[:2]] == [(day(0), "lunch"), (day(0), "dinner")]
    assert len(slots) == 14 and slots[-1]["date"] == day(6)
    first = slots[0]
    assert first["kind"] == "empty" and first["recipe"] is None
    assert (first["people"], first["servings"], first["guest_names"]) == (2, 2, [])
    assert first["skipped"] is False and first["done"] is False and first["cooked_at"] is None
    assert first["leftovers"] is None and first["leftover_of"] is None
    assert first["draft_recipe_id"] is None and first["draft_reasons"] == []
    # Reading again returns the same rows.
    assert [s["id"] for s in week(client)] == [s["id"] for s in slots]


def test_the_week_defaults_to_the_week_of_today(client: TestClient) -> None:
    response = client.get(f"/api/plan?today={day(3)}")
    assert response.status_code == 200
    assert response.json()["week_start"] == MON.isoformat()


def test_week_must_be_a_monday_and_today_is_required(client: TestClient) -> None:
    response = client.get(f"/api/plan?today={TODAY}&week={day(1)}")
    assert response.status_code == 400
    assert error(response.json()) == ("week_not_monday", {"week": day(1)})
    assert client.get(f"/api/plan?week={MON}").status_code == 422
    assert client.get("/api/plan/upcoming").status_code == 422


def test_empty_slots_with_the_old_default_follow_the_household_size(client: TestClient) -> None:
    recipe = create_recipe(client)
    slots = week(client)
    planned = patch(client, slots[1]["id"], {"recipe_id": recipe["id"]})["slot"]
    named = patch(client, slots[2]["id"], {"guest_names": ["Anna"]})["slot"]
    custom = patch(client, slots[3]["id"], {"people": 3})["slot"]
    assert client.patch("/api/settings", json={"household_size": 2}).status_code == 200
    after = {s["id"]: s for s in week(client)}
    assert (after[slots[0]["id"]]["people"], after[slots[0]["id"]]["servings"]) == (2, 2)
    assert after[planned["id"]]["people"] == 1
    assert after[named["id"]]["people"] == 1
    assert after[custom["id"]]["people"] == 3


# --- the slot sheet ---------------------------------------------------------------------


def test_assigning_a_recipe_in_one_tap(client: TestClient) -> None:
    recipe = create_recipe(client, title="Risotto", prep_min=10, cook_min=20)
    slot = plan_recipe(client, recipe["id"], 1)
    assert slot["kind"] == "recipe"
    assert slot["recipe"] == {
        "id": recipe["id"],
        "title": "Risotto",
        "category": "first_course",
        "photo_url": None,
        "total_min": 30,
        "deleted": False,
    }
    assert slot["done"] is False
    # The recipe page counts it among the future meals.
    read = client.get(f"/api/recipes/{recipe['id']}?today={TODAY}").json()
    assert read["future_meals"] == 1


def test_unknown_or_deleted_recipe_and_unknown_slot(client: TestClient) -> None:
    recipe = create_recipe(client)
    assert client.delete(f"/api/recipes/{recipe['id']}?today={TODAY}").status_code == 204
    slot = slot_at(client, 0)
    data = patch(client, slot["id"], {"recipe_id": recipe["id"]}, status=404)
    assert error(data) == ("recipe_not_found", {"id": recipe["id"]})
    assert error(patch(client, 999_999, {"kind": "free"}, status=404)) == (
        "slot_not_found",
        {"id": 999_999},
    )


@pytest.mark.parametrize("kind", ["free", "out", "empty"])
def test_free_out_and_empty_drop_the_recipe(client: TestClient, kind: str) -> None:
    recipe = create_recipe(client)
    planned = plan_recipe(client, recipe["id"], -1)
    patch(client, planned["id"], {"skipped": True})
    slot = patch(client, planned["id"], {"kind": kind})["slot"]
    assert slot["kind"] == kind and slot["recipe"] is None
    assert slot["skipped"] is False and slot["leftovers"] is None


def test_people_guests_and_servings(client: TestClient) -> None:
    recipe = create_recipe(client)
    slot = plan_recipe(client, recipe["id"], 2)
    slot = patch(client, slot["id"], {"people": 4, "guest_names": [" Anna ", "Marco", "anna"]})[
        "slot"
    ]
    # Servings follow the people while they were equal (default = people).
    assert (slot["people"], slot["servings"], slot["guest_names"]) == (4, 4, ["Anna", "Marco"])
    slot = patch(client, slot["id"], {"servings": 6})["slot"]
    slot = patch(client, slot["id"], {"people": 3})["slot"]
    assert (slot["people"], slot["servings"]) == (3, 6)
    other = slot_at(client, 3, "lunch")
    patch(client, other["id"], {"guest_names": ["Marco", "Bea"]})
    names = client.get("/api/plan/guest-names").json()["items"]
    assert names == ["Marco", "Anna", "Bea"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"kind": "leftover"},
        {"kind": "breakfast"},
        {"recipe_id": None},
        {"people": 0},
        {"servings": 100},
        {"skipped": "yes"},
        {"guest_names": [f"Ospite {n}" for n in range(21)]},
        {"guest_names": ["x" * 41]},
        {"note": "no notes on slots"},
    ],
)
def test_invalid_slot_bodies_are_rejected(client: TestClient, body: dict[str, Any]) -> None:
    slot = slot_at(client, 0)
    patch(client, slot["id"], body, status=422)


def test_recipe_kind_needs_a_recipe(client: TestClient) -> None:
    recipe = create_recipe(client)
    slot = slot_at(client, 0)
    data = patch(client, slot["id"], {"kind": "recipe"}, status=400)
    assert error(data) == ("recipe_required", {})
    data = patch(client, slot["id"], {"kind": "out", "recipe_id": recipe["id"]}, status=400)
    assert error(data) == ("recipe_needs_recipe_kind", {})
    assert patch(client, slot["id"], {"kind": "recipe", "recipe_id": recipe["id"]})["slot"][
        "kind"
    ] == ("recipe")


def test_filling_a_slot_clears_the_draft_of_proponimi(client: TestClient) -> None:
    from tests.recipes_helpers import add_slot, get_slot

    recipe = create_recipe(client)
    slot_id = add_slot(None, 5, kind="empty", draft_recipe_id=recipe["id"], draft_rejected=[3])
    shown = slot_at(client, 5)
    assert shown["id"] == slot_id
    assert shown["draft_recipe_id"] == recipe["id"] and shown["draft_reasons"] == [
        {"code": "to_try"}
    ]
    patch(client, slot_id, {"kind": "out"})
    saved = get_slot(slot_id)
    assert (saved.draft_recipe_id, saved.draft_reasons, saved.draft_rejected) == (None, [], [])


# --- done and skipped -------------------------------------------------------------------


def test_a_past_meal_counts_as_done_a_skipped_one_does_not(client: TestClient) -> None:
    recipe = create_recipe(client)
    past = plan_recipe(client, recipe["id"], -2)
    today_meal = plan_recipe(client, recipe["id"], 0)
    assert past["done"] is True
    assert today_meal["done"] is False
    skipped = patch(client, past["id"], {"skipped": True})["slot"]
    assert skipped["skipped"] is True and skipped["done"] is False
    # Undo: done again, and the recipe statistics follow (nothing stored but "skipped").
    assert patch(client, past["id"], {"skipped": False})["slot"]["done"] is True
    stats = client.get(f"/api/recipes/{recipe['id']}?today={TODAY}").json()["stats"]
    assert stats["times_cooked"] == 1
    # Tomorrow, today's meal is done too: "today" is the client's.
    tomorrow = TODAY + dt.timedelta(days=1)
    assert slot_at(client, 0, today=tomorrow)["done"] is True


@pytest.mark.parametrize("offset", [0, -1, -7])
def test_skipped_is_allowed_for_today_and_the_7_days_before(
    client: TestClient, offset: int
) -> None:
    recipe = create_recipe(client)
    slot = plan_recipe(client, recipe["id"], offset)
    assert slot["can_skip"] is True
    assert patch(client, slot["id"], {"skipped": True})["slot"]["skipped"] is True


@pytest.mark.parametrize("offset", [1, -8])
def test_skipped_is_refused_for_a_future_meal_or_one_older_than_7_days(
    client: TestClient, offset: int
) -> None:
    recipe = create_recipe(client)
    slot = plan_recipe(client, recipe["id"], offset)
    assert slot["can_skip"] is False
    data = patch(client, slot["id"], {"skipped": True}, status=400)
    assert error(data) == (
        "skip_out_of_range",
        {"date": day(offset), "from": day(-7), "to": day(0)},
    )
    assert slot_at(client, offset)["skipped"] is False


def test_only_a_meal_with_a_recipe_can_be_skipped(client: TestClient) -> None:
    slot = slot_at(client, 0)
    assert slot["can_skip"] is False
    data = patch(client, slot["id"], {"skipped": True}, status=400)
    assert error(data) == ("slot_not_skippable", {"kind": "empty"})


def test_skipped_can_be_undone_after_the_window(client: TestClient) -> None:
    recipe = create_recipe(client)
    slot = plan_recipe(client, recipe["id"], -3)
    patch(client, slot["id"], {"skipped": True})
    later = TODAY + dt.timedelta(days=10)
    undone = patch(client, slot["id"], {"skipped": False}, today=later)["slot"]
    assert undone["skipped"] is False and undone["done"] is True


def test_a_new_recipe_on_a_skipped_meal_is_not_skipped(client: TestClient) -> None:
    first, second = create_recipe(client), create_recipe(client, title="Altro")
    slot = plan_recipe(client, first["id"], -1)
    patch(client, slot["id"], {"skipped": True})
    changed = patch(client, slot["id"], {"recipe_id": second["id"]})["slot"]
    assert changed["skipped"] is False and changed["done"] is True


def test_a_deleted_recipe_stays_on_past_meals(client: TestClient) -> None:
    recipe = create_recipe(client, title="Vecchia")
    past = plan_recipe(client, recipe["id"], -1)
    future = plan_recipe(client, recipe["id"], 1)
    assert client.delete(f"/api/recipes/{recipe['id']}?today={TODAY}").status_code == 204
    shown = slot_at(client, -1)
    assert shown["id"] == past["id"] and shown["done"] is True
    assert shown["recipe"]["title"] == "Vecchia" and shown["recipe"]["deleted"] is True
    assert slot_at(client, 1)["kind"] == "empty" and future["id"] == slot_at(client, 1)["id"]


# --- "Aggiungi al piano" ----------------------------------------------------------------


def test_upcoming_lists_the_next_14_meals_with_their_state(client: TestClient) -> None:
    recipe = create_recipe(client)
    today = TODAY + dt.timedelta(days=4)  # Friday: the list goes into next week
    response = client.get(f"/api/plan/upcoming?today={today}")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 14
    assert (items[0]["date"], items[0]["meal"]) == (today.isoformat(), "lunch")
    assert items[-1]["date"] == (today + dt.timedelta(days=6)).isoformat()
    patch(client, items[3]["id"], {"recipe_id": recipe["id"]}, today=today)
    again = client.get(f"/api/plan/upcoming?today={today}").json()["items"]
    assert again[3]["kind"] == "recipe" and again[3]["recipe"]["id"] == recipe["id"]
    assert [s["id"] for s in again] == [s["id"] for s in items]


# --- leftovers --------------------------------------------------------------------------


def test_spare_servings_and_put_leftovers_in_the_first_empty_slot(client: TestClient) -> None:
    recipe = create_recipe(client)  # leftover_days = 2
    lunch = slot_at(client, 1, "lunch")
    origin = plan_recipe(client, recipe["id"], 0, "dinner", people=2, servings=4)
    leftovers = origin["leftovers"]
    assert leftovers["spare_servings"] == 2 and leftovers["until"] == day(2)
    assert leftovers["target"] == {"date": day(1), "meal": "lunch"}
    assert leftovers["slot_ids"] == []

    data = put_leftovers(client, origin["id"])
    slot = data["slot"]
    assert slot["id"] == lunch["id"] and slot["kind"] == "leftover"
    assert slot["recipe"]["id"] == recipe["id"]
    assert slot["leftover_of"] == {"slot_id": origin["id"], "date": day(0), "meal": "dinner"}
    assert slot["leftover_issue"] is None and slot["done"] is False
    assert data["origin"]["leftovers"]["spare_servings"] == 1
    assert data["origin"]["leftovers"]["slot_ids"] == [lunch["id"]]
    assert data["origin"]["leftovers"]["target"] == {"date": day(1), "meal": "dinner"}


def test_put_leftovers_in_a_chosen_slot(client: TestClient) -> None:
    recipe = create_recipe(client)
    origin = plan_recipe(client, recipe["id"], 0, "lunch", servings=3)
    chosen = slot_at(client, 2, "dinner")
    data = put_leftovers(client, origin["id"], {"target_slot_id": chosen["id"]})
    assert data["slot"]["id"] == chosen["id"] and data["slot"]["kind"] == "leftover"


def test_leftovers_go_into_the_next_week(client: TestClient) -> None:
    recipe = create_recipe(client)
    origin = plan_recipe(client, recipe["id"], 6, "dinner", servings=2)  # Sunday dinner
    assert origin["leftovers"]["target"] == {"date": day(7), "meal": "lunch"}
    slot = put_leftovers(client, origin["id"])["slot"]
    assert slot["date"] == day(7)
    next_week = week(client, MON + dt.timedelta(weeks=1))
    assert next_week[0]["kind"] == "leftover"
    assert next_week[0]["leftover_of"]["slot_id"] == origin["id"]


def test_leftover_rules_are_enforced(client: TestClient) -> None:
    recipe = create_recipe(client)
    other = create_recipe(client, title="Altro")
    origin = plan_recipe(client, recipe["id"], 0, "lunch", servings=2)  # 1 spare
    busy = plan_recipe(client, other["id"], 0, "dinner")
    far = slot_at(client, 3, "lunch")
    crowded = patch(client, slot_at(client, 1, "lunch")["id"], {"people": 2})["slot"]

    def refused(body: dict[str, Any] | None, origin_id: int = origin["id"]) -> tuple[str, Any]:
        return error(put_leftovers(client, origin_id, body, status=400))

    assert refused({"target_slot_id": busy["id"]}) == ("target_not_empty", {})
    assert refused({"target_slot_id": far["id"]}) == ("target_out_of_range", {"until": day(2)})
    assert refused({"target_slot_id": crowded["id"]}) == (
        "not_enough_servings",
        {"spare": 1, "people": 2},
    )
    leftover = put_leftovers(client, origin["id"])["slot"]
    # No leftovers of leftovers; nothing left to give.
    assert refused(None, leftover["id"]) == ("no_leftovers_of_leftovers", {})
    assert refused(None) == ("no_slot_for_leftovers", {"until": day(2)})
    assert refused(None, slot_at(client, 4)["id"]) == ("leftovers_need_recipe", {"kind": "empty"})
    response = client.post(f"/api/plan/slots/999999/leftovers?today={TODAY}")
    assert response.status_code == 404


def test_origin_changing_recipe_flags_its_leftovers_never_empties_them(
    client: TestClient,
) -> None:
    recipe, other = create_recipe(client), create_recipe(client, title="Altro")
    origin = plan_recipe(client, recipe["id"], 1, "lunch", servings=3)
    leftover = put_leftovers(client, origin["id"])["slot"]

    data = patch(client, origin["id"], {"recipe_id": other["id"]})
    assert [s["id"] for s in data["flagged_leftovers"]] == [leftover["id"]]
    assert data["flagged_leftovers"][0]["leftover_issue"] == "origin_changed"
    shown = slot_at(client, 1, "dinner")
    assert shown["kind"] == "leftover" and shown["recipe"]["id"] == recipe["id"]
    assert shown["leftover_issue"] == "origin_changed"

    # Back to the same recipe: no issue any more.
    data = patch(client, origin["id"], {"recipe_id": recipe["id"]})
    assert data["flagged_leftovers"] == []
    assert slot_at(client, 1, "dinner")["leftover_issue"] is None


@pytest.mark.parametrize(
    ("body", "issue"),
    [
        ({"kind": "empty"}, "origin_changed"),
        ({"kind": "out"}, "origin_changed"),
        ({"servings": 1}, "not_enough_servings"),
    ],
)
def test_origin_back_to_empty_or_with_fewer_servings_flags_its_leftovers(
    client: TestClient, body: dict[str, Any], issue: str
) -> None:
    recipe = create_recipe(client)
    origin = plan_recipe(client, recipe["id"], 1, "lunch", servings=3)
    leftover = put_leftovers(client, origin["id"])["slot"]
    data = patch(client, origin["id"], body)
    assert [(s["id"], s["leftover_issue"]) for s in data["flagged_leftovers"]] == [
        (leftover["id"], issue)
    ]
    assert slot_at(client, 1, "dinner")["kind"] == "leftover"


def test_skipped_origin_flags_its_leftovers(client: TestClient) -> None:
    recipe = create_recipe(client)
    origin = plan_recipe(client, recipe["id"], 0, "lunch", servings=3)
    put_leftovers(client, origin["id"])
    data = patch(client, origin["id"], {"skipped": True})
    assert data["flagged_leftovers"][0]["leftover_issue"] == "origin_skipped"


def test_deleting_the_recipe_of_a_future_origin_flags_its_leftovers(client: TestClient) -> None:
    """FIX-8: the future origin becomes empty; its leftover stays and is flagged."""
    recipe = create_recipe(client)
    origin = plan_recipe(client, recipe["id"], 2, "lunch", servings=3)
    put_leftovers(client, origin["id"])
    assert client.delete(f"/api/recipes/{recipe['id']}?today={TODAY}").status_code == 204
    assert slot_at(client, 2, "lunch")["kind"] == "empty"
    shown = slot_at(client, 2, "dinner")
    assert shown["kind"] == "leftover" and shown["leftover_issue"] == "origin_changed"
    assert shown["recipe"]["deleted"] is True


def test_removing_leftovers_frees_the_servings(client: TestClient) -> None:
    recipe = create_recipe(client)
    origin = plan_recipe(client, recipe["id"], 0, "lunch", servings=3)
    data = put_leftovers(client, origin["id"])
    assert data["origin"]["leftovers"]["spare_servings"] == 1  # 3 servings, 1 + 1 people
    emptied = patch(client, data["slot"]["id"], {"kind": "empty"})["slot"]
    assert emptied["kind"] == "empty" and emptied["leftover_of"] is None
    assert slot_at(client, 0, "lunch")["leftovers"]["spare_servings"] == 2


# --- "Ripeti una settimana passata" -----------------------------------------------------


def test_past_weeks_list_the_last_8_weeks_with_meals(client: TestClient) -> None:
    pasta = create_recipe(client, title="Pasta")
    soup = create_recipe(client, title="Zuppa")
    gone = create_recipe(client, title="Eliminata")
    plan_recipe(client, pasta["id"], -7, "lunch")
    plan_recipe(client, soup["id"], -6, "dinner")
    plan_recipe(client, pasta["id"], -5, "dinner")
    plan_recipe(client, gone["id"], -21, "lunch")
    plan_recipe(client, soup["id"], -63, "lunch")  # 9 weeks ago: too old
    assert client.delete(f"/api/recipes/{gone['id']}?today={TODAY}").status_code == 204
    response = client.get(f"/api/plan/past-weeks?today={day(2)}")
    assert response.status_code == 200
    assert response.json()["items"] == [
        {"week_start": PREV.isoformat(), "meals": 3, "titles": ["Pasta", "Zuppa"]}
    ]


def test_repeat_copies_meals_into_the_empty_slots_only(client: TestClient) -> None:
    pasta = create_recipe(client, title="Pasta")
    soup = create_recipe(client, title="Zuppa")
    fish = create_recipe(client, title="Pesce")
    plan_recipe(client, pasta["id"], -7, "lunch")  # → Monday lunch: before today, untouched
    origin = plan_recipe(client, soup["id"], -6, "lunch", people=2, servings=5)
    patch(client, origin["id"], {"guest_names": ["Anna"]})
    put_leftovers(client, origin["id"], {"target_slot_id": slot_at(client, -6, "dinner")["id"]})
    plan_recipe(client, fish["id"], -4, "dinner")  # → Thursday dinner, already planned
    planned = plan_recipe(client, pasta["id"], 3, "dinner")
    free = patch(client, slot_at(client, 2, "lunch")["id"], {"kind": "free"})["slot"]

    today = TODAY + dt.timedelta(days=1)
    response = client.post(
        f"/api/plan/repeat?today={today}",
        json={"source_week": PREV.isoformat(), "target_week": MON.isoformat()},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert (data["copied"], data["leftovers_copied"]) == (1, 1)
    slots = {(s["date"], s["meal"]): s for s in data["week"]["slots"]}
    assert slots[(day(0), "lunch")]["kind"] == "empty"
    tuesday = slots[(day(1), "lunch")]
    assert tuesday["recipe"]["id"] == soup["id"]
    assert (tuesday["people"], tuesday["servings"], tuesday["guest_names"]) == (2, 5, [])
    copied_leftover = slots[(day(1), "dinner")]
    assert copied_leftover["kind"] == "leftover"
    assert copied_leftover["leftover_of"]["slot_id"] == tuesday["id"]
    assert copied_leftover["leftover_issue"] is None
    assert slots[(day(3), "dinner")]["recipe"]["id"] == pasta["id"] == planned["recipe"]["id"]
    assert slots[(day(2), "lunch")]["kind"] == "free" == free["kind"]

    # Repeating again changes nothing: the slots are no longer empty.
    again = client.post(
        f"/api/plan/repeat?today={today}",
        json={"source_week": PREV.isoformat(), "target_week": MON.isoformat()},
    ).json()
    assert (again["copied"], again["leftovers_copied"]) == (0, 0)


@pytest.mark.parametrize(
    ("source", "target", "expected"),
    [
        (PREV, PREV, ("same_week", {})),
        (PREV + dt.timedelta(days=1), MON, ("week_not_monday", {"week": day(-6)})),
        (PREV, MON + dt.timedelta(days=2), ("week_not_monday", {"week": day(2)})),
    ],
)
def test_repeat_refuses_wrong_weeks(
    client: TestClient, source: dt.date, target: dt.date, expected: tuple[str, Any]
) -> None:
    response = client.post(
        f"/api/plan/repeat?today={TODAY}",
        json={"source_week": source.isoformat(), "target_week": target.isoformat()},
    )
    assert response.status_code == 400
    assert error(response.json()) == expected
