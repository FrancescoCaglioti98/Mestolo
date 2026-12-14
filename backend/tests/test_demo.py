"""Demo data (T53, PIANO.md §8): ``app/seed/demo.yaml``, ``POST /api/demo``, ``make seed-demo``.

- the demo file: ~18 recipes with categories (D5), tags and sections, every ingredient
  line recognized by the parser;
- the days relative to the client's ``today`` (``app.domain.demo``);
- after the load, the shopping list has items, the pantry has products with an estimate
  and "Proponimi" proposes drafts (CA);
- a second load writes nothing and changes nothing (CA), a recipe book with other
  recipes is never touched;
- ``scripts/seed_demo.py`` (``make seed-demo``) against a live instance, and the choice of
  the instance (never the container without an explicit address).
"""

from __future__ import annotations

import datetime as dt
import io
import threading
import time
from collections.abc import Iterator
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import pytest
import seed_demo
import uvicorn
from fastapi.testclient import TestClient

from app.config import get_settings
from app.domain import demo as rules
from app.domain.plan import DINNER, LUNCH, MEALS
from app.domain.recipes import RECIPE_CATEGORIES
from app.main import create_app
from app.services.demo import demo_data

MONDAY = dt.date(2027, 3, 8)
WEDNESDAY = dt.date(2027, 3, 10)
SUNDAY = dt.date(2027, 3, 14)


def _load(client: TestClient, today: dt.date) -> dict[str, int]:
    response = client.post(f"/api/demo?today={today.isoformat()}")
    assert response.status_code == 200, response.text
    report: dict[str, int] = response.json()
    return report


def _week(client: TestClient, today: dt.date, monday: dt.date) -> list[dict[str, Any]]:
    response = client.get(f"/api/plan?today={today.isoformat()}&week={monday.isoformat()}")
    slots: list[dict[str, Any]] = response.json()["slots"]
    return slots


# --- the demo file ------------------------------------------------------------------------


def test_demo_recipes_have_categories_tags_sections_and_recognized_lines(
    client: TestClient,
) -> None:
    data = demo_data()
    assert 16 <= len(data.recipes) <= 20
    assert {r.category for r in data.recipes} <= set(RECIPE_CATEGORIES)
    assert len({r.category for r in data.recipes}) >= 5
    assert all(r.tags for r in data.recipes)
    sectioned = [r for r in data.recipes if "## " in r.ingredients_text and "## " in r.steps_text]
    assert len(sectioned) >= 6
    assert any(r.to_try for r in data.recipes) and any(r.favorite for r in data.recipes)
    for recipe in data.recipes:
        lines = client.post(
            "/api/ingredients/parse", json={"text": recipe.ingredients_text}
        ).json()["lines"]
        unrecognized = [line["raw_text"] for line in lines if line["ingredient_id"] is None]
        assert unrecognized == [], recipe.title
        if "## " in recipe.ingredients_text:
            assert all(line["group"] for line in lines), recipe.title


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ({"recipes": []}, "non-empty list"),
        (
            {
                "recipes": [
                    {
                        "title": "A",
                        "category": "dinner",
                        "servings": 2,
                        "ingredients": "x",
                        "steps": "y",
                    }
                ]
            },
            "category",
        ),
    ],
)
def test_invalid_demo_files_are_refused(raw: object, message: str) -> None:
    with pytest.raises(rules.DemoDataError, match=message):
        rules.parse_demo(raw)


def _with_plan(plan: object) -> dict[str, object]:
    recipe = {"title": "A", "category": "other", "servings": 2, "ingredients": "x", "steps": "y"}
    pantry = {"stocks_day": -8, "stocks": [], "purchases": []}
    return {"recipes": [recipe], "plan": plan, "pantry": pantry}


@pytest.mark.parametrize(
    ("plan", "message"),
    [
        ({"past_week": {"monday": {"lunch": {"recipe": "B"}}}}, "unknown recipe"),
        (
            {
                "past_week": {
                    "monday": {
                        "lunch": {"leftovers_of": "monday dinner"},
                        "dinner": {"recipe": "A"},
                    }
                }
            },
            "after their meal",
        ),
        ({"past_week": {"monday": {"lunch": {"leftovers_of": "monday breakfast"}}}}, "<meal>"),
        ({"past_week": {"monday": {"lunch": {"kind": "skipped"}}}}, "kind"),
    ],
)
def test_invalid_demo_plans_are_refused(plan: object, message: str) -> None:
    with pytest.raises(rules.DemoDataError, match=message):
        rules.parse_demo(_with_plan(plan))


# --- days relative to today -----------------------------------------------------------------


@pytest.mark.parametrize("offset", range(7))
def test_two_weeks_of_plan_one_past_with_empty_lunches_from_today(offset: int) -> None:
    today = MONDAY + dt.timedelta(days=offset)
    meals = rules.planned_meals(demo_data(), today)
    past_monday = MONDAY - dt.timedelta(days=7)
    assert {m.date for m in meals} <= {past_monday + dt.timedelta(days=d) for d in range(14)}
    past = [m for m in meals if m.date < MONDAY]
    assert len(past) == 14  # the past week is planned as written, leftovers, out, free too
    assert {m.entry.kind for m in past} == {"recipe", "leftover", "out", "free"}
    planned = {(m.date, m.meal) for m in meals if m.date >= MONDAY}
    for day in (MONDAY + dt.timedelta(days=d) for d in range(7)):
        if day < today:
            assert {(day, meal) for meal in MEALS} <= planned  # before today: both meals
        else:  # from today: the dinner, while the lunch stays empty for "Proponimi"
            assert (day, DINNER) in planned and (day, LUNCH) not in planned
    assert all(m.date < today for m in rules.rated_meals(meals, today))
    leftovers = [m for m in meals if m.entry.kind == "leftover"]
    assert all(m.origin is not None and m.origin[0] <= m.date for m in leftovers)


def test_purchases_and_stocks_are_before_today_in_day_order() -> None:
    data = demo_data()
    purchases = rules.dated_purchases(data, WEDNESDAY)
    assert [p.day for p in purchases] == sorted(p.day for p in purchases)
    assert all(p.day < WEDNESDAY for p in purchases)
    assert rules.stocks_day(data, WEDNESDAY) < MONDAY - dt.timedelta(days=7)
    expiring = [p for p in purchases if p.expires_on is not None]
    assert expiring and all(
        WEDNESDAY <= p.expires_on <= WEDNESDAY + dt.timedelta(days=5)
        for p in expiring
        if p.expires_on is not None
    )


# --- after the load (CA) --------------------------------------------------------------------


@pytest.mark.parametrize("today", [MONDAY, WEDNESDAY, SUNDAY])
def test_after_the_demo_list_pantry_and_proposals_work(client: TestClient, today: dt.date) -> None:
    report = _load(client, today)
    data = demo_data()
    assert report["recipes"] == len(data.recipes)
    assert report["meals"] == len(rules.planned_meals(data, today))
    assert report["ratings"] == len(rules.rated_meals(rules.planned_meals(data, today), today))
    assert report["pantry"] > 0
    t = today.isoformat()

    recipes = client.get(f"/api/recipes?today={t}").json()["items"]
    assert {r["title"] for r in recipes} == data.titles()
    cooked = [r for r in recipes if r["times_cooked"] > 0]
    assert len(cooked) >= 10  # the past meals count as done (silently)
    lasagne = next(r for r in recipes if r["title"] == "Lasagne alla bolognese")
    stats = client.get(f"/api/recipes/{lasagne['id']}?today={t}").json()["stats"]
    assert stats["liked"] == 1 and stats["stars_avg"] == 5.0

    # The shopping list has items to buy for the dinners until Sunday.
    shopping = client.get(f"/api/shopping?today={t}").json()
    to_buy = [item for aisle in shopping["aisles"] for item in aisle["items"]]
    assert to_buy, shopping
    assert all(item["uses"] for item in to_buy)

    # The pantry is started: stocks and products with an estimate, the proposal is closed.
    pantry = client.get(f"/api/pantry?today={t}").json()
    assert {item["item_key"] for item in pantry["stock"]} >= {"salt", "olive_oil", "coffee"}
    estimated = [item for item in pantry["long_life"] if item["amount"] is not None]
    assert len(estimated) >= 8
    assert all(
        item["status"] != "finito"
        for tab in ("fresh", "stock", "long_life")
        for item in pantry[tab]
    )
    assert pantry["stock_proposal"]["open"] is False
    spaghetti = next(item for item in pantry["long_life"] if item["item_key"] == "spaghetti")
    assert spaghetti["amount"] < 1000  # the past meals with spaghetti were used

    # "Proponimi" proposes drafts for the empty lunches from today.
    proposals = client.post(f"/api/plan/proposals?today={t}").json()
    assert proposals["outcome"] == "proposed"
    drafts = [s for s in proposals["week"]["slots"] if s["draft"] is not None]
    assert drafts and all(s["meal"] == LUNCH and s["date"] >= t for s in drafts)


def test_running_the_demo_twice_duplicates_nothing(client: TestClient) -> None:
    today = WEDNESDAY
    t = today.isoformat()
    past_monday = MONDAY - dt.timedelta(days=7)

    def snapshot() -> dict[str, Any]:
        return {
            "recipes": client.get(f"/api/recipes?today={t}").json(),
            "plan": [_week(client, today, past_monday), _week(client, today, MONDAY)],
            "pantry": client.get(f"/api/pantry?today={t}").json(),
            "shopping": client.get(f"/api/shopping?today={t}").json(),
            "cards": [
                client.get(f"/api/cards?today={(today - dt.timedelta(days=d)).isoformat()}").json()
                for d in range(10)
            ],
            "tags": client.get("/api/recipes/tags").json(),
        }

    first = _load(client, today)
    assert all(first.values())
    before = snapshot()
    assert _load(client, today) == {"recipes": 0, "meals": 0, "ratings": 0, "pantry": 0}
    assert snapshot() == before


def test_a_deleted_demo_recipe_comes_back_once(client: TestClient) -> None:
    t = WEDNESDAY.isoformat()
    _load(client, WEDNESDAY)
    recipes = client.get(f"/api/recipes?today={t}").json()["items"]
    tiramisu = next(r for r in recipes if r["title"] == "Tiramisù")
    assert client.delete(f"/api/recipes/{tiramisu['id']}?today={t}").status_code == 204

    report = _load(client, WEDNESDAY)
    assert report == {"recipes": 1, "meals": 0, "ratings": 0, "pantry": 0}
    titles = [r["title"] for r in client.get(f"/api/recipes?today={t}").json()["items"]]
    assert titles.count("Tiramisù") == 1 and len(titles) == len(demo_data().recipes)


def test_a_recipe_book_with_other_recipes_is_never_touched(client: TestClient) -> None:
    t = WEDNESDAY.isoformat()
    own = {"title": "La mia pasta", "category": "first_course", "servings": 2}
    assert client.post(f"/api/recipes?today={t}", json=own).status_code == 201

    response = client.post(f"/api/demo?today={t}")
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "recipe_book_not_empty",
        "params": {"recipes": 1},
    }
    assert [r["title"] for r in client.get(f"/api/recipes?today={t}").json()["items"]] == [
        "La mia pasta"
    ]
    assert all(s["kind"] == "empty" for s in _week(client, WEDNESDAY, MONDAY))
    pantry = client.get(f"/api/pantry?today={t}").json()
    assert pantry["fresh"] == pantry["stock"] == pantry["long_life"] == []
    assert client.post("/api/demo").status_code == 422  # "today" comes from the client


# --- make seed-demo ---------------------------------------------------------------------------


@pytest.fixture
def live_instance(data_dir: Path) -> Iterator[str]:
    """The real app (startup hooks included) served by uvicorn on a port chosen by the OS."""
    del data_dir
    get_settings.cache_clear()
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=0, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start"
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def _seed(env: dict[str, str]) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        code = seed_demo.main([], env)
    return code, out.getvalue()


def test_make_seed_demo_loads_an_instance_once(live_instance: str) -> None:
    env = {"MESTOLO_SEED_URL": live_instance, "MESTOLO_SEED_TODAY": WEDNESDAY.isoformat()}
    code, output = _seed(env)
    assert code == 0, output
    assert f"{len(demo_data().recipes)} recipes" in output

    code, output = _seed(env)
    assert code == 0, output
    assert "0 recipes, 0 meals, 0 ratings, 0 pantry events" in output


def test_make_seed_demo_never_writes_into_a_real_recipe_book(live_instance: str) -> None:
    with TestClient(create_app()) as client:  # same data folder as the live instance
        own = {"title": "La mia pasta", "category": "first_course", "servings": 2}
        assert client.post("/api/recipes?today=2027-03-10", json=own).status_code == 201
    code, output = _seed({"MESTOLO_SEED_URL": live_instance})
    assert code == 1 and "not demo recipes" in output


def test_make_seed_demo_targets_make_dev_and_never_the_container_by_default() -> None:
    assert seed_demo.target_url({}) == "http://127.0.0.1:8000"
    assert seed_demo.target_url({"MESTOLO_DEV_API_PORT": "18100"}) == "http://127.0.0.1:18100"
    explicit = {"MESTOLO_SEED_URL": "http://nas.local:8080/", "MESTOLO_DEV_API_PORT": "18100"}
    assert seed_demo.target_url(explicit) == "http://nas.local:8080"
    with pytest.raises(seed_demo.SeedSetupError, match="MESTOLO_SEED_URL"):
        seed_demo.target_url({"MESTOLO_DEV_API_PORT": "8080"})
    with pytest.raises(seed_demo.SeedSetupError, match="MESTOLO_SEED_URL"):
        seed_demo.target_url({"MESTOLO_DEV_API_PORT": "18104", "MESTOLO_HOST_PORT": "18104"})
    code, output = _seed({"MESTOLO_DEV_API_PORT": "8080"})
    assert code == 2 and "MESTOLO_SEED_URL" in output


def test_make_seed_demo_uses_the_client_date() -> None:
    now = dt.datetime(2027, 3, 10, 0, 30, tzinfo=dt.timezone(dt.timedelta(hours=1)))
    assert seed_demo.seed_today({}, now) == WEDNESDAY
    assert seed_demo.seed_today({"MESTOLO_SEED_TODAY": "2027-03-14"}) == SUNDAY
    with pytest.raises(seed_demo.SeedSetupError):
        seed_demo.seed_today({"MESTOLO_SEED_TODAY": "14/03/2027"})


def test_make_seed_demo_reports_an_unreachable_instance() -> None:
    # Port 9 (discard) on loopback: nothing listens, nothing leaves the machine.
    code, output = _seed({"MESTOLO_SEED_URL": "http://127.0.0.1:9"})
    assert code == 1 and "cannot reach" in output
