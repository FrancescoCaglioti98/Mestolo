"""Wishes API (T23, ``docs/API.md`` "Voglie", PIANO.md §4.4).

The wishes chosen by hand (tags, words, ingredients to use) are stored per week; the
ingredients to use from the pantry are derived at every read with the client's
``today`` and never stored: a product that is about to expire appears and disappears
with the client's day, without any write.
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.domain.proposals import IngredientToUse
from app.models.plan import WeekWishes
from app.services.wishes import proposal_wishes

MON = dt.date(2027, 9, 6)
NEXT_MON = MON + dt.timedelta(days=7)


def day(offset: int) -> dt.date:
    return MON + dt.timedelta(days=offset)


def get(client: TestClient, today: dt.date, week: dt.date | None = MON) -> dict[str, Any]:
    query = f"today={today}" + ("" if week is None else f"&week={week}")
    response = client.get(f"/api/wishes?{query}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def put(
    client: TestClient,
    body: dict[str, Any],
    today: dt.date = MON,
    week: dt.date = MON,
    status: int = 200,
) -> Any:
    full = {"tags": [], "words": [], "ingredients": [], **body}
    response = client.put(f"/api/wishes?today={today}&week={week}", json=full)
    assert response.status_code == status, response.text
    return response.json()


def add_product(client: TestClient, body: dict[str, Any], today: dt.date = MON) -> None:
    response = client.post(f"/api/pantry/products?today={today}", json=body)
    assert response.status_code == 201, response.text


def pantry_keys(data: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [(i["key"], i["reason"], i["until"]) for i in data["from_pantry"]]


def test_a_week_never_touched_has_no_wishes(client: TestClient) -> None:
    data = get(client, MON, week=None)
    assert data == {
        "week_start": MON.isoformat(),
        "tags": [],
        "words": [],
        "ingredients": [],
        "from_pantry": [],
    }


def test_today_is_required_and_the_week_must_be_a_monday(client: TestClient) -> None:
    assert client.get(f"/api/wishes?week={MON}").status_code == 422
    response = client.get(f"/api/wishes?today={MON}&week={day(1)}")
    assert response.status_code == 400
    assert response.json()["detail"] == {
        "code": "week_not_monday",
        "params": {"week": day(1).isoformat()},
    }
    response = client.put(f"/api/wishes?today={MON}&week={day(1)}", json={})
    assert response.status_code in (400, 422)


def test_put_cleans_and_stores_the_wishes_of_the_week(client: TestClient) -> None:
    body = {
        "tags": [" Pesce ", "pesce", "Forno"],
        "words": ["al  forno, qualcosa di fresco", "AL FORNO"],
        "ingredients": [
            {"ingredient_id": "zucchini"},
            {"text": "  Erbette   di campo "},
            {"text": "fior di latte"},  # a synonym of the catalog → mozzarella
            {"text": "Zucchine"},  # same product as the first one
        ],
    }
    saved = put(client, body)
    assert saved["tags"] == ["pesce", "forno"]
    assert saved["words"] == ["al forno", "qualcosa di fresco"]
    assert saved["ingredients"] == [
        {
            "key": "zucchini",
            "ingredient_id": "zucchini",
            "text": "",
            "name_it": "zucchina",
            "name_en": "zucchini",
        },
        {
            "key": "erbette di campo",
            "ingredient_id": None,
            "text": "Erbette di campo",
            "name_it": "Erbette di campo",
            "name_en": "Erbette di campo",
        },
        {
            "key": "mozzarella",
            "ingredient_id": "mozzarella",
            "text": "",
            "name_it": "mozzarella",
            "name_en": "mozzarella",
        },
    ]
    assert get(client, MON) == saved
    # The wishes belong to their week only; an empty PUT removes them.
    assert get(client, MON, NEXT_MON)["tags"] == []
    assert put(client, {})["ingredients"] == []
    assert get(client, MON)["words"] == []


def test_put_rejects_wrong_bodies(client: TestClient) -> None:
    response = client.put(
        f"/api/wishes?today={MON}&week={MON}",
        json={"tags": [], "words": [], "ingredients": [{"ingredient_id": "unicorn_meat"}]},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == {
        "code": "ingredient_not_found",
        "params": {"id": "unicorn_meat"},
    }
    response = client.put(f"/api/wishes?today={MON}&week={MON}", json={"tags": []})
    assert response.status_code == 422, response.text  # every key is required
    wrong: list[dict[str, Any]] = [
        {"ingredients": [{"ingredient_id": "zucchini", "text": "zucchine"}]},
        {"ingredients": [{}]},
        {"ingredients": [{"text": "   "}]},
        {"ingredients": [{"text": "x" * 81}]},
        {"words": [f"parola{n}" for n in range(11)]},
        {"words": ["x" * 41]},
        {"tags": [f"tag{n}" for n in range(21)]},
        {"color": "red"},
    ]
    for body in wrong:
        full = {"tags": [], "words": [], "ingredients": [], **body}
        response = client.put(f"/api/wishes?today={MON}&week={MON}", json=full)
        assert response.status_code == 422, (body, response.text)
    assert get(client, MON)["ingredients"] == []


def test_a_product_about_to_expire_is_to_use_with_the_client_today_only(
    client: TestClient, session: Session
) -> None:
    """CA: it appears with the client's ``today`` and disappears when no longer expiring."""
    expiry = day(9)  # Wednesday of the next week
    add_product(client, {"label": "Burrata E2E", "expires_on": expiry.isoformat()})
    add_product(client, {"ingredient_id": "rice", "expires_on": day(60).isoformat()})

    # Six days before: not yet "in scadenza" (D4: 5 days).
    assert get(client, day(3), NEXT_MON)["from_pantry"] == []
    # Five days before (Friday): to use in the week of the expiry, not in a past week.
    expected = [("burrata e2e", "expiring_soon", expiry.isoformat())]
    assert pantry_keys(get(client, day(4), NEXT_MON)) == expected
    assert pantry_keys(get(client, day(4), MON)) == expected  # the week of today too
    assert get(client, day(4), NEXT_MON + dt.timedelta(days=7))["from_pantry"] == []
    item = get(client, day(9), NEXT_MON)["from_pantry"][0]
    assert item["ingredient_id"] is None and item["name_it"] == "burrata e2e"
    # Expired: no longer "to use"; nothing was stored, so it is back with an earlier day.
    assert get(client, day(10), NEXT_MON)["from_pantry"] == []
    assert session.exec(select(WeekWishes)).all() == []
    assert pantry_keys(get(client, day(4), NEXT_MON)) == expected


def test_a_product_answered_finished_leaves_the_ingredients_to_use(client: TestClient) -> None:
    add_product(client, {"ingredient_id": "mozzarella", "expires_on": day(3).isoformat()})
    data = get(client, day(1))
    assert pantry_keys(data) == [("mozzarella", "expiring_soon", day(3).isoformat())]
    assert data["from_pantry"][0]["name_it"] == "mozzarella"
    response = client.post(
        f"/api/pantry/product/events?today={day(2)}&key={quote('mozzarella')}",
        json={"type": "finished"},
    )
    assert response.status_code == 201, response.text
    assert get(client, day(2))["from_pantry"] == []


def test_a_fresh_product_near_the_end_of_its_shelf_life_is_to_use(client: TestClient) -> None:
    add_product(client, {"ingredient_id": "spinach"})  # fresh, 4 days
    assert get(client, day(1))["from_pantry"] == []
    assert pantry_keys(get(client, day(2))) == [("spinach", "fresh_near_end", day(4).isoformat())]
    assert get(client, day(4))["from_pantry"] == []  # "incerto": the pantry will ask


def test_a_chosen_ingredient_is_not_repeated_among_the_automatic_ones(client: TestClient) -> None:
    add_product(client, {"ingredient_id": "mozzarella", "expires_on": day(3).isoformat()})
    saved = put(client, {"ingredients": [{"text": "mozzarelle"}]}, today=day(1))
    assert [i["key"] for i in saved["ingredients"]] == ["mozzarella"]
    assert saved["from_pantry"] == []


def test_proposal_wishes_give_proponimi_the_chosen_and_the_automatic_ingredients(
    client: TestClient, session: Session
) -> None:
    add_product(client, {"label": "Burrata E2E", "expires_on": day(3).isoformat()})
    add_product(client, {"ingredient_id": "mozzarella", "expires_on": day(4).isoformat()})
    put(
        client,
        {
            "tags": ["pesce"],
            "words": ["al forno"],
            "ingredients": [{"ingredient_id": "zucchini"}, {"text": "Erbette di campo"}],
        },
    )
    wishes = proposal_wishes(session, day(1), MON)
    assert wishes.tags == ("pesce",)
    assert wishes.words == ("al forno",)
    assert wishes.ingredients_to_use == (
        IngredientToUse(ingredient_id="zucchini"),
        IngredientToUse(text="Erbette di campo"),
        IngredientToUse(text="burrata e2e"),
        IngredientToUse(ingredient_id="mozzarella"),
    )
    # Only the choices of the user are stored.
    row = session.exec(select(WeekWishes).where(WeekWishes.week_start == MON)).one()
    assert row.ingredients_to_use == [
        {"ingredient_id": "zucchini", "text": ""},
        {"ingredient_id": None, "text": "Erbette di campo"},
    ]
    assert (
        proposal_wishes(session, day(1), NEXT_MON + dt.timedelta(days=7)).ingredients_to_use == ()
    )
