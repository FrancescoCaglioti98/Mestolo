"""Step 8 (T50, API): the cards of the meals just done.

- A day passes: Monday's dinner has its card on Tuesday; 👍 in one tap (no pantry event:
  the fresh product stays "in casa") and a fresh chip "finito" (the product becomes
  "finito" from an explicit answer); the recipe page counts the 👍.
- The card of Monday's lunch is ignored: on Wednesday (two days after the meal) it is
  gone and its fresh product is "incerto" (``card_ignored``), never "finito", and it is
  in "Controlla prima di uscire" (the lunch comes back on Thursday).

The checks use **their own week** (``FLOW_WEEK``, 2090) with their own "today", and their
own recipes (tag ``FLOW_TAG``, recreated at every run) and products (marjoram, dill,
whose events fall in 2090: the owner's pantry of today never sees them). A "finito"
left by an earlier run is undone with the card's own "annulla", so the checks are
repeatable.
"""

import datetime as dt
import urllib.parse
from typing import Any

from flowlib import Check, FlowContext

#: Monday of the week of these checks (nobody plans meals in 2090; not the T20 weeks).
FLOW_WEEK = dt.date(2090, 6, 5)
TUESDAY = FLOW_WEEK + dt.timedelta(days=1)
WEDNESDAY = FLOW_WEEK + dt.timedelta(days=2)
FLOW_TAG = "flowcheck-t50"
DINNER = "Flow T50 frittata alle erbe"
LUNCH = "Flow T50 insalata dimenticata"
DINNER_FRESH = "marjoram"
LUNCH_FRESH = "dill"


def _real_today() -> str:
    """The client's local date for the recipe book (flow_check is the client)."""
    return dt.date.today().isoformat()  # noqa: DTZ011 - the client's local date, on purpose


def _create(ctx: FlowContext, title: str, line: str) -> int:
    body = {
        "title": title,
        "category": "other",
        "tags": [FLOW_TAG],
        "servings": 2,
        "ingredients_text": line,
    }
    resp = ctx.post(f"/api/recipes?today={_real_today()}", body)
    ctx.expect_status(resp, 201, "POST /api/recipes")
    recipe_id: int = resp.json()["id"]
    return recipe_id


def _remove_previous_runs(ctx: FlowContext) -> None:
    query = urllib.parse.urlencode({"today": _real_today(), "q": FLOW_TAG})
    for item in ctx.get_json(f"/api/recipes?{query}")["items"]:
        if FLOW_TAG in item["tags"]:
            resp = ctx.delete(f"/api/recipes/{item['id']}?today={_real_today()}")
            ctx.expect_status(resp, 204, "DELETE /api/recipes/{id}")


def _plan(ctx: FlowContext, recipe_id: int, meal: str, day: dt.date = FLOW_WEEK) -> int:
    slots = ctx.get_json(f"/api/plan?today={FLOW_WEEK}&week={FLOW_WEEK}")["slots"]
    slot = next(s for s in slots if s["date"] == day.isoformat() and s["meal"] == meal)
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2, "skipped": False}
    resp = ctx.patch(f"/api/plan/slots/{slot['id']}?today={FLOW_WEEK}", body)
    ctx.expect_status(resp, 200, f"PATCH /api/plan/slots/{slot['id']}")
    slot_id: int = slot["id"]
    return slot_id


def _product(ctx: FlowContext, key: str, today: dt.date) -> dict[str, Any]:
    data: dict[str, Any] = ctx.get_json(f"/api/pantry/product?today={today}&key={key}")
    return data


def _set_up(ctx: FlowContext) -> tuple[int, int]:
    """Monday: dinner with marjoram "q.b.", lunch with dill "q.b.", both bought on Monday;
    the lunch comes back on Thursday (the shopping list needs the dill)."""
    _remove_previous_runs(ctx)
    dinner = _plan(ctx, _create(ctx, DINNER, "maggiorana q.b."), "dinner")
    lunch_recipe = _create(ctx, LUNCH, "aneto q.b.")
    lunch = _plan(ctx, lunch_recipe, "lunch")
    _plan(ctx, lunch_recipe, "lunch", FLOW_WEEK + dt.timedelta(days=3))
    for key in (DINNER_FRESH, LUNCH_FRESH):
        resp = ctx.post(f"/api/pantry/products?today={FLOW_WEEK}", {"ingredient_id": key})
        ctx.expect_status(resp, 201, f"compro {key}")
    ctx.state["cards.dinner_slot"], ctx.state["cards.lunch_slot"] = dinner, lunch
    return dinner, lunch


def thumbs_up_and_a_fresh_finished(ctx: FlowContext) -> None:
    dinner, lunch = _set_up(ctx)
    ctx.expect(
        ctx.get_json(f"/api/cards?today={FLOW_WEEK}")["cards"] == [],
        "card prima che il pasto sia fatto",
    )
    cards = ctx.get_json(f"/api/cards?today={TUESDAY}")["cards"]
    ids = [c["slot_id"] for c in cards]
    ctx.expect(ids[:2] == [dinner, lunch], f"card di martedì: {ids!r}")
    card = cards[0]
    chips = {chip["item_key"]: chip["finished"] for chip in card["fresh"]}
    ctx.expect(DINNER_FRESH in chips, f"chip della cena: {chips!r}")
    url = f"/api/cards/{dinner}/fresh/finished?today={TUESDAY}&key={DINNER_FRESH}"
    if chips[DINNER_FRESH]:  # left by an earlier run: the card's own "annulla"
        ctx.expect_status(ctx.delete(url), 200, "annulla il finito di un giro precedente")

    resp = ctx.put(f"/api/cards/{dinner}/verdict?today={TUESDAY}", {"verdict": "liked"})
    ctx.expect_status(resp, 200, "👍")
    ctx.expect(resp.json()["verdict"] == "liked", "verdetto non salvato")
    state = _product(ctx, DINNER_FRESH, TUESDAY)
    ctx.expect(state["status"] == "in_casa", f"👍 ha toccato la dispensa: {state['status']}")

    resp = ctx.post(url)
    ctx.expect_status(resp, 200, "fresco finito dalla card")
    chips = {chip["item_key"]: chip["finished"] for chip in resp.json()["fresh"]}
    ctx.expect(chips.get(DINNER_FRESH) is True, f"chip non segnato finito: {chips!r}")
    state = _product(ctx, DINNER_FRESH, TUESDAY)
    ctx.expect(state["status"] == "finito", f"stato dopo il tocco: {state['status']}")

    recipe_id = card["recipe"]["id"]
    stats = ctx.get_json(f"/api/recipes/{recipe_id}?today={TUESDAY}")["stats"]
    ctx.expect(stats["liked"] == 1, f"statistiche della scheda: {stats!r}")


def ignored_card_makes_the_fresh_uncertain(ctx: FlowContext) -> None:
    lunch = ctx.state.get("cards.lunch_slot")
    ctx.expect(isinstance(lunch, int), "manca il pranzo del controllo precedente")
    tuesday = _product(ctx, LUNCH_FRESH, TUESDAY)
    ctx.expect(tuesday["status"] == "in_casa", f"aneto martedì: {tuesday['status']}")
    left = [c["slot_id"] for c in ctx.get_json(f"/api/cards?today={WEDNESDAY}")["cards"]]
    ctx.expect(lunch not in left, "la card ignorata c'è ancora dopo 2 giorni")
    wednesday = _product(ctx, LUNCH_FRESH, WEDNESDAY)
    ctx.expect(
        wednesday["status"] == "incerto" and "card_ignored" in wednesday["reasons"],
        f"aneto mercoledì: {wednesday['status']} {wednesday['reasons']!r}",
    )
    ctx.expect(wednesday["answer"] is None, "una card ignorata ha dato una risposta")

    def to_check(day: dt.date) -> set[str]:
        return {item["key"] for item in ctx.get_json(f"/api/shopping?today={day}")["check"]}

    ctx.expect(LUNCH_FRESH not in to_check(TUESDAY), "aneto da controllare già martedì")
    ctx.expect(LUNCH_FRESH in to_check(WEDNESDAY), "aneto incerto non in «Controlla»")


CHECKS = [
    Check(
        step=8,
        task="T50",
        name="card del pasto di ieri: 👍 in un tocco e un fresco finito (API)",
        run=thumbs_up_and_a_fresh_finished,
        order=20,
    ),
    Check(
        step=8,
        task="T50",
        name="card ignorata 2 giorni: fresco incerto, mai finito, in Controlla (API)",
        run=ignored_card_makes_the_fresh_uncertain,
        order=21,
    ),
]
