"""Step 12 (T60, FIX-17, API): the typical week of PIANO.md §5.3, counted in user actions.

The same path as ``frontend/e2e/typical-week.spec.ts`` (which counts the real taps in the
browser), through the API, with a pantry **already started** by a week of real use: on the
Monday of a warm-up week Proponimi fills its 14 meals, "Accetta tutto" plans them and "Ho
fatto la spesa" buys everything (not counted: the premise of §5.3); the meals are counted
in silence. Then the counted week: on Sunday Proponimi fills the 14 meals of the next week,
two drafts are changed ("cambia") and "Accetta tutto" plans them; on Monday **every** item
of "Controlla prima di uscire" used by these meals gets its one-tap answer, however many
there are, and "Ho fatto la spesa" buys what is left minus one item not found (3 taps in
the sheet: open, remove one, confirm); then the days pass with no request at all (meals
counted in silence, cards and questions ignored: the home still answers). The actions are
counted as taps and the total must stay within the budget of §1 (15). What the warm-up
week used up is to buy, not to check (D16, D17): with rules 10-11 of §4.8 to the letter the
recipes below put about 12 items in "Controlla" and the budget is exceeded.

Everything happens in **weeks of their own** (``WARM_UP`` and ``FLOW_WEEK``, 2093-2094) with
their own "today" and their own recipes (tag ``FLOW_TAG``, the week's wish, favourites and
"da provare", so they win the proposals even on an instance with other recipes), made of
products a household rarely has: the owner's pantry of today never sees the events of
2093-2094. Only the items used by these meals are counted (the stocks and manual items of
the instance are not this week's). Repeatable: every run deletes its recipes, empties its
weeks and, at the end, undoes the purchases of both Mondays (the "ce l'ho" / "da comprare"
answers stay: a later run may find fewer items to check, never more).
"""

import datetime as dt
from typing import Any

from flowlib import Check, FlowContext

#: The Monday of the planned week (nobody plans meals in 2094), the Sunday before it and
#: the Monday of the warm-up week.
FLOW_WEEK = dt.date(2094, 1, 4)
SUNDAY = FLOW_WEEK - dt.timedelta(days=1)
WARM_UP = FLOW_WEEK - dt.timedelta(days=7)
FLOW_TAG = "flowcheck-t60"
#: 16 recipes: 14 meals and two "cambia" never need to repeat one.
RECIPES = 16
#: Each recipe: a fresh product and a long-life one with quantities (used up by the meals,
#: D16) and two "q.b." spices (D9). Catalog products a household rarely has.
FRESH = (
    "sedano rapa",
    "rapa",
    "barbabietola",
    "fave",
    "patate dolci",
    "cavolo rosso",
    "ravanelli",
    "indivia",
)
LONG_LIFE = ("bulgur", "quinoa", "farro", "fagioli neri")
LONG_LIFE_IDS = ("bulgur", "quinoa", "spelt", "black_beans")
#: The word wish of the weeks: found in every title of these recipes.
FLOW_WORD = "Flow T60"
SHARED = ("chiodi di garofano q.b.", "bacche di ginepro q.b.")
#: Budget of a typical week (PIANO.md §1, §6 step 12) and taps of the "Ho fatto la spesa" sheet.
BUDGET = 15
BULK_TAPS = 3


def _query(today: dt.date, week: dt.date = FLOW_WEEK) -> str:
    return f"today={today}&week={week}"


def _week(ctx: FlowContext, today: dt.date, week: dt.date = FLOW_WEEK) -> list[dict[str, Any]]:
    slots: list[dict[str, Any]] = ctx.get_json(f"/api/plan?{_query(today, week)}")["slots"]
    return slots


def _post(ctx: FlowContext, path: str, what: str, body: Any = None, status: int = 200) -> Any:
    resp = ctx.post(path, body)
    ctx.expect_status(resp, status, what)
    return resp.json()


def _reset(ctx: FlowContext) -> None:
    """Delete the recipes of an earlier run, empty the weeks, write the weeks' wish."""
    for item in ctx.get_json(f"/api/recipes?today={WARM_UP}&q={FLOW_TAG}")["items"]:
        if FLOW_TAG in item["tags"]:
            resp = ctx.delete(f"/api/recipes/{item['id']}?today={WARM_UP}")
            ctx.expect_status(resp, 204, "DELETE /api/recipes/{id}")
    household = int(ctx.get_json("/api/settings")["household_size"])
    clean = {"kind": "empty", "people": household, "servings": household, "guest_names": []}
    # After the warm-up the recipes were cooked in the last 7 days (-3): the word and the
    # long-life ingredients keep them ahead of the instance's other favourites "da provare".
    ingredients = [{"ingredient_id": key} for key in LONG_LIFE_IDS]
    body = {"tags": [FLOW_TAG], "words": [FLOW_WORD], "ingredients": ingredients}
    for week in (WARM_UP, FLOW_WEEK):
        for slot in _week(ctx, WARM_UP, week):
            if slot["kind"] != "empty" or slot["draft_recipe_id"] is not None:
                resp = ctx.patch(f"/api/plan/slots/{slot['id']}?today={WARM_UP}", clean)
                ctx.expect_status(resp, 200, "PATCH /api/plan/slots/{id}")
        resp = ctx.put(f"/api/wishes?{_query(WARM_UP, week)}", body)
        ctx.expect_status(resp, 200, "PUT /api/wishes")


def _recipes(ctx: FlowContext) -> set[int]:
    own: set[int] = set()
    for n in range(RECIPES):
        fresh, long_life = FRESH[n % len(FRESH)], LONG_LIFE[n % len(LONG_LIFE)]
        lines = "\n".join((f"300 g di {fresh}", f"80 g di {long_life}", *SHARED))
        body = {
            "title": f"Flow T60 piatto {n + 1:02d}",
            "category": ("first_course", "main_course", "single_course")[n % 3],
            "servings": 1,
            "tags": [FLOW_TAG],
            "ingredients_text": lines,
        }
        created = _post(ctx, f"/api/recipes?today={WARM_UP}", "POST /api/recipes", body, 201)
        flags = {"to_try": True, "is_favorite": True}
        resp = ctx.patch(f"/api/recipes/{created['id']}?today={WARM_UP}", flags)
        ctx.expect_status(resp, 200, "PATCH /api/recipes/{id}")
        own.add(created["id"])
    return own


def _own_items(items: list[dict[str, Any]], slots: set[int]) -> list[dict[str, Any]]:
    """The items of the list used by the meals of this week (``uses``)."""
    return [item for item in items if any(use["slot_id"] in slots for use in item["uses"])]


def _to_buy(shopping: dict[str, Any], slots: set[int]) -> list[dict[str, Any]]:
    return _own_items([i for a in shopping["aisles"] for i in a["items"]], slots)


def _plan(ctx: FlowContext, today: dt.date, week: dt.date, own: set[int]) -> dict[str, int]:
    """Proponimi on the empty week: the 14 drafts (slot → recipe), all of these recipes."""
    data = _post(ctx, f"/api/plan/proposals?{_query(today, week)}", "Proponimi")
    drafts = {s["id"]: s["draft"]["recipe"]["id"] for s in data["week"]["slots"] if s["draft"]}
    ctx.expect(len(drafts) == 14, f"Proponimi: {len(drafts)} bozze, attese 14")
    ctx.expect(set(drafts.values()) <= own, "Proponimi: bozze non delle ricette dei controlli")
    return drafts


def _accept(ctx: FlowContext, today: dt.date, week: dt.date) -> set[int]:
    accepted = _post(ctx, f"/api/plan/proposals/accept?{_query(today, week)}", "Accetta tutto")
    ctx.expect(accepted["accepted"] == 14, f"accettate: {accepted['accepted']}")
    slots = {s["id"] for s in accepted["week"]["slots"] if s["kind"] == "recipe"}
    ctx.expect(len(slots) == 14, f"pasti pianificati: {len(slots)}")
    return slots


def _bulk(ctx: FlowContext, today: dt.date, items: list[dict[str, Any]]) -> dict[str, Any]:
    body = {"items": [{"key": item["key"]} for item in items]}
    path = f"/api/shopping/bulk-purchase?today={today}"
    result: dict[str, Any] = _post(ctx, path, "Ho fatto la spesa", body, 201)
    return result


def _undo(ctx: FlowContext, today: dt.date, shopping: dict[str, Any]) -> None:
    for item in shopping["cart"]:
        if item["purchase"] is not None:
            resp = ctx.delete(f"/api/shopping/cart/{item['purchase']['cart_id']}?today={today}")
            ctx.expect_status(resp, 200, "annulla la spunta")


def typical_week(ctx: FlowContext) -> None:
    _reset(ctx)
    own = _recipes(ctx)

    # The premise (not counted): a week planned, shopped for and eaten.
    _plan(ctx, WARM_UP, WARM_UP, own)
    warm_slots = _accept(ctx, WARM_UP, WARM_UP)
    first = ctx.get_json(f"/api/shopping?today={WARM_UP}")
    everything = _own_items(first["check"], warm_slots) + _to_buy(first, warm_slots)
    warm = _bulk(ctx, WARM_UP, everything)

    # Sunday: Proponimi → cambia on two drafts → Accetta tutto.
    taps: list[str] = ["Proponimi"]
    drafts = _plan(ctx, SUNDAY, FLOW_WEEK, own)
    for slot_id in sorted(drafts)[2:4]:
        changed = _post(ctx, f"/api/plan/proposals/slots/{slot_id}/change?today={SUNDAY}", "cambia")
        taps.append("cambia")
        new = changed["slot"]["draft"]["recipe"]["id"]
        ctx.expect(new != drafts[slot_id] and new in own, f"cambia: {drafts[slot_id]} → {new}")
    slots = _accept(ctx, SUNDAY, FLOW_WEEK)
    taps.append("Accetta tutto")

    # Monday: "Controlla prima di uscire", one answer for every item of these meals.
    shopping = ctx.get_json(f"/api/shopping?today={FLOW_WEEK}")
    check = _own_items(shopping["check"], slots)
    for n, item in enumerate(check):
        answer = "have" if n % 2 == 0 else "to_buy"
        body = {"key": item["key"], "answer": answer}
        shopping = _post(ctx, f"/api/shopping/check?today={FLOW_WEEK}", "Controlla", body, 201)
        taps.append(f"Controlla: {item['key']}")
    ctx.expect(_own_items(shopping["check"], slots) == [], "Controlla non vuota dopo le risposte")

    # "Ho fatto la spesa": everything to buy for these meals but one item not found. What
    # the warm-up week used up is here, not in "Controlla" (D16, D17).
    to_buy = _to_buy(shopping, slots)
    ctx.expect(
        len(to_buy) > len(check),
        f"da comprare {[i['key'] for i in to_buy]}, Controlla {[i['key'] for i in check]}",
    )
    after = _bulk(ctx, FLOW_WEEK, to_buy[1:])
    taps.extend(["Ho fatto la spesa", "togli una voce", "Conferma"][:BULK_TAPS])
    left = _to_buy(after, slots)
    ctx.expect([i["key"] for i in left] == [to_buy[0]["key"]], f"rimaste: {left}")

    # During the week: nothing to do. The home answers with what happens by itself.
    for offset in (2, 6):
        day = FLOW_WEEK + dt.timedelta(days=offset)
        home = ctx.get_json(f"/api/home?today={day}")
        ctx.expect(len(home["questions"]) <= 2, f"domande: {home['questions']}")
        ctx.get_json(f"/api/cards?today={day}")

    ctx.expect(len(taps) <= BUDGET, f"settimana tipo: {len(taps)} tocchi > {BUDGET}: {taps}")
    ctx.state["t60.taps"] = len(taps)

    # Repeatable: undo the purchases of both Mondays (the pantry goes back as it was).
    _undo(ctx, FLOW_WEEK, after)
    _undo(ctx, WARM_UP, warm)


CHECKS = [
    Check(
        step=12,
        task="T60",
        name="settimana tipo (API) dopo una settimana d'uso: Proponimi, cambia due volte, "
        "Accetta tutto, ogni voce di Controlla, Ho fatto la spesa; azioni ≤ 15",
        run=typical_week,
        order=10,
    ),
]
