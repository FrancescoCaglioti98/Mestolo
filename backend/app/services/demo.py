"""Load the demo data (T53, PIANO.md §8) **through the public API**.

``seed_demo(client, today)`` sends the content of ``app/seed/demo.yaml`` with the same
routes as the frontend (``docs/API.md``): recipes, plan, card verdicts, pantry. It never
writes to the database by hand. ``client`` is an ``httpx2.AsyncClient`` on the root of a
Mestolo instance:

- the "Carica dati di esempio" button calls ``POST /api/demo`` (``app/api/demo.py``),
  which runs this loader on the same application in process (``ASGITransport``);
- ``make seed-demo`` runs it over HTTP against an instance (``scripts/seed_demo.py``).

**Idempotent** (docs/DECISIONI.md): every piece is recognized by its natural key and
written only if missing, so a second run (or a run after an interrupted one) adds only
what is missing and never duplicates anything:

- a recipe by its exact title (among the recipes in the book);
- a meal by its slot: only an **empty** slot is filled (leftovers: an empty target and an
  origin that still has its demo recipe);
- a rating by its card: a verdict is written only on a card without one;
- a purchase by its product: written only if the product's last purchase is before the
  purchase day; a stock only if the product is not a stock yet.

The recipe book must be empty or hold only demo recipes: otherwise nothing is written
(``RecipeBookNotEmptyError``), so a real recipe book never receives demo data.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx2
import yaml

from app.domain import demo as rules

DEMO_PATH = Path(__file__).resolve().parent.parent / "seed" / "demo.yaml"
API_PREFIX = "/api"


class RecipeBookNotEmptyError(Exception):
    """The recipe book has recipes that are not demo recipes: nothing was written."""

    def __init__(self, recipes: int) -> None:
        super().__init__(f"the recipe book has {recipes} recipes that are not demo recipes")
        self.recipes = recipes


class DemoApiError(Exception):
    """A route of the API answered with an error while loading the demo data."""

    def __init__(self, method: str, path: str, status: int, body: str) -> None:
        super().__init__(f"{method} {path} → {status}: {body[:500]}")
        self.method = method
        self.path = path
        self.status = status


@dataclass(frozen=True)
class DemoReport:
    """What a run wrote (all zero when the demo data were already there)."""

    recipes: int = 0
    meals: int = 0
    ratings: int = 0
    pantry: int = 0


@lru_cache(maxsize=1)
def demo_data() -> rules.DemoData:
    """The validated content of ``app/seed/demo.yaml``."""
    return rules.parse_demo(yaml.safe_load(DEMO_PATH.read_text(encoding="utf-8")))


class _Api:
    """Thin JSON helper over the client: every call is a public route under ``/api``."""

    def __init__(self, client: httpx2.AsyncClient) -> None:
        self._client = client

    async def call(
        self,
        method: str,
        path: str,
        *,
        today: dt.date | None = None,
        params: dict[str, str] | None = None,
        body: object | None = None,
    ) -> Any:
        query = dict(params or {})
        if today is not None:
            query["today"] = today.isoformat()
        response = await self._client.request(
            method, API_PREFIX + path, params=query, json=body if body is not None else None
        )
        if response.status_code >= 400:
            raise DemoApiError(method, path, response.status_code, response.text)
        return response.json() if response.content else None


async def seed_demo(
    client: httpx2.AsyncClient, today: dt.date, data: rules.DemoData | None = None
) -> DemoReport:
    """Load the demo data relative to the client's ``today`` (see the module docstring)."""
    api = _Api(client)
    data = data or demo_data()
    recipe_ids, recipes = await _recipes(api, data, today)
    meals = rules.planned_meals(data, today)
    slots, planned = await _plan(api, meals, recipe_ids, today)
    ratings = await _ratings(api, meals, slots, recipe_ids, today)
    pantry = await _pantry(api, data, today)
    return DemoReport(recipes=recipes, meals=planned, ratings=ratings, pantry=pantry)


async def _recipes(api: _Api, data: rules.DemoData, today: dt.date) -> tuple[dict[str, int], int]:
    book = (await api.call("GET", "/recipes", today=today))["items"]
    titles = data.titles()
    others = [r for r in book if r["title"] not in titles]
    if others:
        raise RecipeBookNotEmptyError(len(others))
    by_title = {r["title"]: r for r in book}
    created = 0
    for recipe in data.recipes:
        if recipe.title in by_title:
            continue
        saved = await api.call("POST", "/recipes", today=today, body=recipe.body())
        flags = {
            key: wanted
            for key, wanted in (("is_favorite", recipe.favorite), ("to_try", recipe.to_try))
            if wanted
        }
        if flags:
            saved = await api.call("PATCH", f"/recipes/{saved['id']}", today=today, body=flags)
        by_title[recipe.title] = saved
        created += 1
    return {title: int(r["id"]) for title, r in by_title.items()}, created


Slots = dict[tuple[dt.date, str], dict[str, Any]]


async def _plan(
    api: _Api, meals: list[rules.PlannedMeal], recipe_ids: dict[str, int], today: dt.date
) -> tuple[Slots, int]:
    household = int((await api.call("GET", "/settings"))["household_size"])
    slots: Slots = {}
    for week in rules.WEEKS:
        monday = rules.week_monday(week, today)
        shown = await api.call("GET", "/plan", today=today, params={"week": monday.isoformat()})
        for slot in shown["slots"]:
            slots[(dt.date.fromisoformat(slot["date"]), slot["meal"])] = slot
    by_key = {(m.date, m.meal): m for m in meals}
    planned = 0
    for meal in meals:  # in date order: an origin always comes before its leftovers
        slot = slots[(meal.date, meal.meal)]
        if slot["kind"] != "empty":
            continue
        entry = meal.entry
        if entry.kind == "leftover":
            assert meal.origin is not None
            origin = slots[meal.origin]
            origin_recipe = by_key[meal.origin].entry.recipe
            if origin["kind"] != "recipe" or (origin["recipe"] or {}).get("id") != recipe_ids.get(
                origin_recipe or ""
            ):
                continue  # the origin is not the demo meal any more
            answer = await api.call(
                "POST",
                f"/plan/slots/{origin['id']}/leftovers",
                today=today,
                body={"target_slot_id": slot["id"]},
            )
            slots[meal.origin] = answer["origin"]
        else:
            body: dict[str, object] = {"kind": entry.kind}
            if entry.kind == "recipe":
                assert entry.recipe is not None
                body = {
                    "recipe_id": recipe_ids[entry.recipe],
                    "people": meal.people(household),
                    "servings": meal.servings(household),
                }
                if entry.guests:
                    body["guest_names"] = list(entry.guests)
            answer = await api.call("PATCH", f"/plan/slots/{slot['id']}", today=today, body=body)
        slots[(meal.date, meal.meal)] = answer["slot"]
        planned += 1
    return slots, planned


async def _ratings(
    api: _Api,
    meals: list[rules.PlannedMeal],
    slots: Slots,
    recipe_ids: dict[str, int],
    today: dt.date,
) -> int:
    written = 0
    for meal in rules.rated_meals(meals, today):
        rating = meal.entry.rating
        assert rating is not None and meal.entry.recipe is not None
        slot = slots[(meal.date, meal.meal)]
        wanted = recipe_ids[meal.entry.recipe]
        recipe = slot["recipe"] or {}
        if slot["kind"] != "recipe" or slot["skipped"] or recipe.get("id") != wanted:
            continue  # the meal is not the demo one any more: its card is not ours
        day = rules.card_day(meal)
        card = await api.call("GET", f"/cards/{slot['id']}", today=day)
        if card["verdict"] is not None or not card["open"]:
            continue  # already answered (by a previous run or by the user)
        path = f"/cards/{slot['id']}"
        await api.call("PUT", f"{path}/verdict", today=day, body={"verdict": rating.verdict})
        details = rating.details()
        if details:
            await api.call("PATCH", f"{path}/details", today=day, body=details)
        written += 1
    return written


async def _pantry(api: _Api, data: rules.DemoData, today: dt.date) -> int:
    shown = await api.call("GET", "/pantry", today=today)
    items: dict[str, dict[str, Any]] = {
        item["item_key"]: item for tab in ("fresh", "stock", "long_life") for item in shown[tab]
    }
    written = 0
    stocks_day = rules.stocks_day(data, today)
    for product in data.stocks:
        current = items.get(product)
        if current is not None and current["is_stock"]:
            continue
        items[product] = await api.call(
            "POST",
            "/pantry/stock-proposal/confirm",
            today=stocks_day,
            body={"ingredient_id": product},
        )
        written += 1
    for purchase in rules.dated_purchases(data, today):
        current = items.get(purchase.product)
        last = current["last_purchase_on"] if current is not None else None
        if last is None or dt.date.fromisoformat(last) < purchase.day:
            current = await api.call(
                "POST", "/pantry/products", today=purchase.day, body=purchase.body()
            )
            items[purchase.product] = current
            written += 1
        if purchase.stock and current is not None and not current["is_stock"]:
            items[purchase.product] = await api.call(
                "PATCH",
                "/pantry/product",
                today=today,
                params={"key": purchase.product},
                body={"is_stock": True},
            )
    if shown["stock_proposal"]["open"]:
        # The pantry is "already started": the first-use proposal of the stocks is done.
        await api.call("POST", "/pantry/stock-proposal/close", today=today)
    return written
