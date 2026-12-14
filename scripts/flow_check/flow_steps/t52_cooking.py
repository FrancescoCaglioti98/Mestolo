"""Step 10 (T52, API): the cooking mode with the servings changed → the final card.

- A meal of the plan (Monday dinner of ``FLOW_WEEK``, 2 servings) is cooked from the
  cooking mode for 4: at the end it is "fatto" on the day itself (``cooked_at``), with
  the 4 servings cooked (D13), and the answer is its final card (the home's card): open,
  with the fresh product it used as a chip; 👍 in one tap.
- A "Cucina ora" outside the plan records a use: the pantry estimate of the product
  goes down by at least the dose cooked (servings changed) and never more than the
  margin allows; the recipe counts one cooking. Before "Fine" nothing is written.

Own week (2092) and own recipes (tag ``FLOW_TAG``, recreated at every run) and products
(chives, oats: their events fall in 2092+, the owner's pantry of today never sees
them). A cooking outside the plan cannot be removed, so every run cooks the oats on a
day of its own: the day after the last purchase of oats of an earlier run.
"""

import datetime as dt
import urllib.parse
from typing import Any

from flowlib import Check, FlowContext

from app.domain.pantry import MARGIN_MAX

#: Monday of the week of the meal of the plan (nobody plans meals in 2092).
FLOW_WEEK = dt.date(2092, 3, 3)
#: First day of the cookings outside the plan (one day per run from here on).
OFF_PLAN_START = dt.date(2093, 1, 5)
#: A "today" after every run, to read the last purchase of oats.
FAR_TODAY = dt.date(2199, 1, 1)
FLOW_TAG = "flowcheck-t52"
PLAN_RECIPE = "Flow T52 polenta con erba cipollina"
OFF_PLAN_RECIPE = "Flow T52 porridge"
FRESH = "chives"
LONG_LIFE = "oats"


def _real_today() -> str:
    """The client's local date for the recipe book (flow_check is the client)."""
    return dt.date.today().isoformat()  # noqa: DTZ011 - the client's local date, on purpose


def _remove_previous_runs(ctx: FlowContext) -> None:
    query = urllib.parse.urlencode({"today": _real_today(), "q": FLOW_TAG})
    for item in ctx.get_json(f"/api/recipes?{query}")["items"]:
        if FLOW_TAG in item["tags"]:
            resp = ctx.delete(f"/api/recipes/{item['id']}?today={_real_today()}")
            ctx.expect_status(resp, 204, "DELETE /api/recipes/{id}")


def _create(ctx: FlowContext, title: str, ingredients: str) -> int:
    body = {
        "title": title,
        "category": "other",
        "tags": [FLOW_TAG],
        "servings": 2,
        "ingredients_text": ingredients,
        "steps_text": "## Base\nCuocete 10 minuti.\n## Finitura\nLasciate riposare 2 minuti.",
    }
    resp = ctx.post(f"/api/recipes?today={_real_today()}", body)
    ctx.expect_status(resp, 201, "POST /api/recipes")
    recipe_id: int = resp.json()["id"]
    return recipe_id


def _finish(ctx: FlowContext, today: dt.date, body: dict[str, Any]) -> dict[str, Any]:
    resp = ctx.post(f"/api/cooking/finish?today={today}", body)
    ctx.expect_status(resp, 200, "fine della cottura")
    card: dict[str, Any] = resp.json()
    return card


def _product(ctx: FlowContext, key: str, today: dt.date) -> dict[str, Any]:
    data: dict[str, Any] = ctx.get_json(f"/api/pantry/product?today={today}&key={key}")
    return data


def plan_meal_cooked_with_more_servings(ctx: FlowContext) -> None:
    _remove_previous_runs(ctx)
    recipe_id = _create(ctx, PLAN_RECIPE, "160 g di farina di mais\nerba cipollina q.b.")
    resp = ctx.post(f"/api/pantry/products?today={FLOW_WEEK}", {"ingredient_id": FRESH})
    ctx.expect_status(resp, 201, f"compro {FRESH}")
    slots = ctx.get_json(f"/api/plan?today={FLOW_WEEK}&week={FLOW_WEEK}")["slots"]
    dinner = next(s for s in slots if s["date"] == FLOW_WEEK.isoformat() and s["meal"] == "dinner")
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2, "skipped": False}
    resp = ctx.patch(f"/api/plan/slots/{dinner['id']}?today={FLOW_WEEK}", body)
    ctx.expect_status(resp, 200, "cena di lunedì nel piano")

    # "Cucina ora" from the recipe page: the cooking belongs to today's dinner.
    found = ctx.get_json(f"/api/cooking/plan-meal?today={FLOW_WEEK}&recipe_id={recipe_id}")
    ctx.expect(
        found["slot"] is not None and found["slot"]["id"] == dinner["id"],
        f"pasto del piano: {found!r}",
    )
    card = _finish(ctx, FLOW_WEEK, {"recipe_id": recipe_id, "servings": 4, "slot_id": dinner["id"]})
    ctx.expect(card["slot_id"] == dinner["id"] and card["open"], f"card finale: {card!r}")
    ctx.expect(card["verdict"] is None, "la card finale ha già una risposta")
    ctx.expect(
        FRESH in {chip["item_key"] for chip in card["fresh"]}, f"chip della card: {card['fresh']!r}"
    )
    slots = ctx.get_json(f"/api/plan?today={FLOW_WEEK}&week={FLOW_WEEK}")["slots"]
    cooked = next(s for s in slots if s["id"] == dinner["id"])
    ctx.expect(
        cooked["done"] and cooked["cooked_at"] and cooked["servings"] == 4,
        f"pasto cucinato oggi con 4 porzioni: {cooked!r}",
    )
    resp = ctx.put(f"/api/cards/{dinner['id']}/verdict?today={FLOW_WEEK}", {"verdict": "liked"})
    ctx.expect_status(resp, 200, "👍 dalla card finale")
    ctx.expect(resp.json()["verdict"] == "liked", "verdetto non salvato")


def off_plan_cooking_records_a_use(ctx: FlowContext) -> None:
    recipe_id = _create(ctx, OFF_PLAN_RECIPE, "80 g di avena")
    last = _product(ctx, LONG_LIFE, FAR_TODAY)["last_purchase_on"] if _known(ctx) else None
    day = OFF_PLAN_START
    if last is not None and dt.date.fromisoformat(last) >= day:
        day = dt.date.fromisoformat(last) + dt.timedelta(days=1)
    resp = ctx.post(
        f"/api/pantry/products?today={day}",
        {"ingredient_id": LONG_LIFE, "quantity": {"amount": 1000, "unit": "g"}},
    )
    ctx.expect_status(resp, 201, f"compro 1 kg di {LONG_LIFE}")
    before = _product(ctx, LONG_LIFE, day)["amount"]
    # Before "Fine" nothing is written: not in the plan, never cooked.
    found = ctx.get_json(f"/api/cooking/plan-meal?today={day}&recipe_id={recipe_id}")
    ctx.expect(found == {"slot": None}, f"la ricetta non è nel piano: {found!r}")
    ctx.expect(_product(ctx, LONG_LIFE, day)["amount"] == before, "stima cambiata prima di «Fine»")

    card = _finish(ctx, day, {"recipe_id": recipe_id, "servings": 3})  # 120 g instead of 80
    ctx.expect(card["session_id"] is not None and card["slot_id"] is None, f"card: {card!r}")
    after = _product(ctx, LONG_LIFE, day)
    dose = 120.0
    ctx.expect(
        after["amount"] is not None
        and before - dose * MARGIN_MAX - 1e-6 <= after["amount"] <= before - dose + 1e-6,
        f"{LONG_LIFE}: {before} → {after['amount']} g, dose {dose} g",
    )
    ctx.expect(after["status"] != "finito", "un uso ha reso il prodotto finito")
    stats = ctx.get_json(f"/api/recipes/{recipe_id}?today={day}")["stats"]
    ctx.expect(stats["times_cooked"] == 1, f"statistiche della scheda: {stats!r}")


def _known(ctx: FlowContext) -> bool:
    """Whether the pantry knows the oats (a product never seen answers 404)."""
    resp = ctx.get(f"/api/pantry/product?today={FAR_TODAY}&key={LONG_LIFE}")
    return resp.status == 200


CHECKS = [
    Check(
        step=10,
        task="T52",
        name="pasto del piano cucinato con porzioni cambiate → card finale (API)",
        run=plan_meal_cooked_with_more_servings,
        order=10,
    ),
    Check(
        step=10,
        task="T52",
        name="«Cucina ora» fuori piano: la dispensa scala la dose cucinata (API)",
        run=off_plan_cooking_records_a_use,
        order=11,
    ),
]
