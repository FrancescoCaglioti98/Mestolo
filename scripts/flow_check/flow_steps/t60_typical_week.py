"""Step 12 (T60, API): the typical week of PIANO.md §5.3, counted in user actions.

The same path as ``frontend/e2e/typical-week.spec.ts`` (which counts the real taps in the
browser), through the API: on Sunday Proponimi fills the 14 meals of the next week, two
drafts are changed ("cambia") and "Accetta tutto" plans them; on Monday every item of
"Controlla prima di uscire" needed by these meals gets its one-tap answer and "Ho fatto la
spesa" buys what is left minus one item not found (3 taps in the sheet: open, remove one,
confirm); then the days pass with no request at all (meals counted in silence, cards and
questions ignored: the home still answers). The actions are counted as taps and the total
must stay within the budget of §1 (15; 12 expected, +1 with "Invia a Bring!", step 13).

Everything happens in **a week of its own** (``FLOW_WEEK``, 2094) with its own "today" and
its own recipes (tag ``FLOW_TAG``, the week's wish, favourites and "da provare", so they win
the proposals even on an instance with other recipes): the owner's pantry of today never
sees the events of 2094. Only the items used by these meals are counted (the stocks and
manual items of the instance are not this week's). Repeatable: every run deletes its
recipes, empties its week and, at the end, undoes the purchases of its Monday (the "ce l'ho"
/ "da comprare" answers stay: a later run may find fewer items to check, never more).
"""

import datetime as dt
from typing import Any

from flowlib import Check, FlowContext

#: The Monday of the planned week (nobody plans meals in 2094) and the Sunday before it.
FLOW_WEEK = dt.date(2094, 1, 4)
SUNDAY = FLOW_WEEK - dt.timedelta(days=1)
FLOW_TAG = "flowcheck-t60"
#: 16 recipes: 14 meals and two "cambia" never need to repeat one.
RECIPES = 16
#: "q.b." lines of every recipe (long-life spices of the catalog: "Controlla", D3/§4.8).
SHARED = (
    "chiodi di garofano q.b.",
    "bacche di ginepro q.b.",
    "anice stellato q.b.",
    "cardamomo q.b.",
    "semi di coriandolo q.b.",
)
#: The fresh product of each recipe: texts of these checks (to buy, D10).
FRESH = tuple(f"Flow T60 verdura {n}" for n in range(1, 5))
#: Budget of a typical week (PIANO.md §1, §6 step 12) and taps of the "Ho fatto la spesa" sheet.
BUDGET = 15
BULK_TAPS = 3


def _query(today: dt.date) -> str:
    return f"today={today}&week={FLOW_WEEK}"


def _week(ctx: FlowContext, today: dt.date) -> list[dict[str, Any]]:
    slots: list[dict[str, Any]] = ctx.get_json(f"/api/plan?{_query(today)}")["slots"]
    return slots


def _post(ctx: FlowContext, path: str, what: str, body: Any = None, status: int = 200) -> Any:
    resp = ctx.post(path, body)
    ctx.expect_status(resp, status, what)
    return resp.json()


def _reset(ctx: FlowContext) -> None:
    """Delete the recipes of an earlier run, empty the week, write the week's wish."""
    for item in ctx.get_json(f"/api/recipes?today={SUNDAY}&q={FLOW_TAG}")["items"]:
        if FLOW_TAG in item["tags"]:
            resp = ctx.delete(f"/api/recipes/{item['id']}?today={SUNDAY}")
            ctx.expect_status(resp, 204, "DELETE /api/recipes/{id}")
    household = int(ctx.get_json("/api/settings")["household_size"])
    clean = {"kind": "empty", "people": household, "servings": household, "guest_names": []}
    for slot in _week(ctx, SUNDAY):
        if slot["kind"] != "empty" or slot["draft_recipe_id"] is not None:
            resp = ctx.patch(f"/api/plan/slots/{slot['id']}?today={SUNDAY}", clean)
            ctx.expect_status(resp, 200, "PATCH /api/plan/slots/{id}")
    body = {"tags": [FLOW_TAG], "words": [], "ingredients": []}
    ctx.expect_status(ctx.put(f"/api/wishes?{_query(SUNDAY)}", body), 200, "PUT /api/wishes")


def _recipes(ctx: FlowContext) -> set[int]:
    own: set[int] = set()
    for n in range(RECIPES):
        lines = "\n".join((f"300 g di {FRESH[n % len(FRESH)]}", *SHARED))
        body = {
            "title": f"Flow T60 piatto {n + 1:02d}",
            "category": ("first_course", "main_course", "single_course")[n % 3],
            "servings": 1,
            "tags": [FLOW_TAG],
            "ingredients_text": lines,
        }
        created = _post(ctx, f"/api/recipes?today={SUNDAY}", "POST /api/recipes", body, 201)
        flags = {"to_try": True, "is_favorite": True}
        resp = ctx.patch(f"/api/recipes/{created['id']}?today={SUNDAY}", flags)
        ctx.expect_status(resp, 200, "PATCH /api/recipes/{id}")
        own.add(created["id"])
    return own


def _own_items(items: list[dict[str, Any]], slots: set[int]) -> list[dict[str, Any]]:
    """The items of the list used by the meals of this week (``uses``)."""
    return [item for item in items if any(use["slot_id"] in slots for use in item["uses"])]


def typical_week(ctx: FlowContext) -> None:
    _reset(ctx)
    own = _recipes(ctx)
    taps: list[str] = []

    # Sunday: Proponimi → cambia on two drafts → Accetta tutto.
    data = _post(ctx, f"/api/plan/proposals?{_query(SUNDAY)}", "Proponimi")
    taps.append("Proponimi")
    drafts = {s["id"]: s["draft"]["recipe"]["id"] for s in data["week"]["slots"] if s["draft"]}
    ctx.expect(len(drafts) == 14, f"Proponimi: {len(drafts)} bozze, attese 14")
    ctx.expect(set(drafts.values()) <= own, "Proponimi: bozze non delle ricette dei controlli")
    for slot_id in sorted(drafts)[2:4]:
        changed = _post(ctx, f"/api/plan/proposals/slots/{slot_id}/change?today={SUNDAY}", "cambia")
        taps.append("cambia")
        new = changed["slot"]["draft"]["recipe"]["id"]
        ctx.expect(new != drafts[slot_id] and new in own, f"cambia: {drafts[slot_id]} → {new}")
    accepted = _post(ctx, f"/api/plan/proposals/accept?{_query(SUNDAY)}", "Accetta tutto")
    taps.append("Accetta tutto")
    ctx.expect(accepted["accepted"] == 14, f"accettate: {accepted['accepted']}")
    slots = {s["id"] for s in accepted["week"]["slots"] if s["kind"] == "recipe"}
    ctx.expect(len(slots) == 14, f"pasti pianificati: {len(slots)}")

    # Monday: "Controlla prima di uscire", one answer per item of these meals.
    shopping = ctx.get_json(f"/api/shopping?today={FLOW_WEEK}")
    check = _own_items(shopping["check"], slots)
    ctx.expect(len(check) <= len(SHARED), f"Controlla: {[i['key'] for i in check]}")
    for n, item in enumerate(check):
        answer = "have" if n % 2 == 0 else "to_buy"
        body = {"key": item["key"], "answer": answer}
        shopping = _post(ctx, f"/api/shopping/check?today={FLOW_WEEK}", "Controlla", body, 201)
        taps.append(f"Controlla: {item['key']}")
    ctx.expect(_own_items(shopping["check"], slots) == [], "Controlla non vuota dopo le risposte")

    # "Ho fatto la spesa": everything to buy for these meals but one item not found.
    to_buy = _own_items([i for a in shopping["aisles"] for i in a["items"]], slots)
    ctx.expect(len(to_buy) >= 2, f"da comprare: {[i['key'] for i in to_buy]}")
    bought = [{"key": item["key"]} for item in to_buy[1:]]
    after = _post(
        ctx,
        f"/api/shopping/bulk-purchase?today={FLOW_WEEK}",
        "Ho fatto la spesa",
        {"items": bought},
        201,
    )
    taps.extend(["Ho fatto la spesa", "togli una voce", "Conferma"][:BULK_TAPS])
    left = _own_items([i for a in after["aisles"] for i in a["items"]], slots)
    ctx.expect([i["key"] for i in left] == [to_buy[0]["key"]], f"rimaste: {left}")

    # During the week: nothing to do. The home answers with what happens by itself.
    for offset in (2, 6):
        day = FLOW_WEEK + dt.timedelta(days=offset)
        home = ctx.get_json(f"/api/home?today={day}")
        ctx.expect(len(home["questions"]) <= 2, f"domande: {home['questions']}")
        ctx.get_json(f"/api/cards?today={day}")

    ctx.expect(len(taps) <= BUDGET, f"settimana tipo: {len(taps)} tocchi > {BUDGET}: {taps}")
    ctx.state["t60.taps"] = len(taps)

    # Repeatable: undo the purchases of the Monday (the pantry goes back as it was).
    for item in after["cart"]:
        if item["purchase"] is not None:
            resp = ctx.delete(f"/api/shopping/cart/{item['purchase']['cart_id']}?today={FLOW_WEEK}")
            ctx.expect_status(resp, 200, "annulla la spunta")


CHECKS = [
    Check(
        step=12,
        task="T60",
        name="settimana tipo (API): Proponimi, cambia due volte, Accetta tutto, Controlla, "
        "Ho fatto la spesa; azioni ≤ 15",
        run=typical_week,
        order=10,
    ),
]
