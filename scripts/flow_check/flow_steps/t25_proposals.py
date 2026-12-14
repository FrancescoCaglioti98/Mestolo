"""Steps 4 and 11 (T25, API): Proponimi.

- Step 4: "Proponimi → cambia → Accetta tutto" on a week with a free meal, a planned
  meal and its leftovers, a meal out and past days: drafts only on the empty meals from
  "today", "cambia" gives another recipe, "Scarta le proposte" removes the drafts,
  "Accetta tutto" turns them into meals. A dessert as strong as the others (wish, to
  try, favourite) is never a draft (D14 a, FIX-15).
- Step 11: a product with an expiry date typed by hand is an ingredient to use in
  Proponimi: the recipe that uses it wins the week after (no wish there) and its draft
  says why ("uses_ingredient").

Everything happens in **weeks of their own** (``FLOW_WEEK``, 2092, and the week after)
with their own "today"; the recipes of these checks carry ``FLOW_TAG`` (the week's wish)
and are "da provare" and favourites, so they win the proposals even on an instance with
other recipes (which are only read). Repeatable: every run deletes its recipes (their
drafts go with them), empties its weeks and writes its wishes again; the pantry product
is a text of these checks, dated in 2092.
"""

import datetime as dt
from typing import Any

from flowlib import Check, FlowContext

#: The Monday of the week of these checks (nobody plans meals in 2092).
FLOW_WEEK = dt.date(2092, 1, 7)
NEXT_WEEK = FLOW_WEEK + dt.timedelta(weeks=1)
FLOW_TAG = "flowcheck-t25"
TITLES = ("Flow T25 orzotto", "Flow T25 frittata", "Flow T25 vellutata", "Flow T25 polenta")
PLANNED = "Flow T25 minestra"
DESSERT = "Flow T25 tiramisù"
CHEESE = "Flow T25 robiola dei controlli"
CHEESE_RECIPE = "Flow T25 torta di robiola"


def _day(monday: dt.date, offset: int) -> dt.date:
    return monday + dt.timedelta(days=offset)


def _week(ctx: FlowContext, monday: dt.date, today: dt.date) -> list[dict[str, Any]]:
    slots: list[dict[str, Any]] = ctx.get_json(f"/api/plan?today={today}&week={monday}")["slots"]
    return slots


def _slot(slots: list[dict[str, Any]], on: dt.date, meal: str) -> dict[str, Any]:
    return next(s for s in slots if s["date"] == on.isoformat() and s["meal"] == meal)


def _patch(ctx: FlowContext, slot_id: int, body: dict[str, Any], today: dt.date) -> None:
    resp = ctx.patch(f"/api/plan/slots/{slot_id}?today={today}", body)
    ctx.expect_status(resp, 200, f"PATCH /api/plan/slots/{slot_id} {body}")


def _post(ctx: FlowContext, path: str, what: str) -> dict[str, Any]:
    resp = ctx.post(path)
    ctx.expect_status(resp, 200, what)
    data: dict[str, Any] = resp.json()
    return data


def _drafts(slots: list[dict[str, Any]]) -> dict[tuple[str, str], int]:
    return {(s["date"], s["meal"]): s["draft"]["recipe"]["id"] for s in slots if s["draft"]}


def _delete_recipes(ctx: FlowContext, title: str | None = None) -> None:
    """Delete the recipes of an earlier run (``title``: only that one); drafts go too."""
    for item in ctx.get_json(f"/api/recipes?today={FLOW_WEEK}&q={FLOW_TAG}")["items"]:
        if FLOW_TAG in item["tags"] and title in (None, item["title"]):
            resp = ctx.delete(f"/api/recipes/{item['id']}?today={FLOW_WEEK}")
            ctx.expect_status(resp, 204, "DELETE /api/recipes/{id}")


def _reset(ctx: FlowContext) -> None:
    """Delete the recipes of an earlier run, empty the two weeks, write the wishes."""
    _delete_recipes(ctx)
    household = int(ctx.get_json("/api/settings")["household_size"])
    clean = {"kind": "empty", "people": household, "servings": household, "guest_names": []}
    for monday in (FLOW_WEEK, NEXT_WEEK):
        for slot in _week(ctx, monday, monday):
            if slot["kind"] != "empty" or slot["draft_recipe_id"] is not None:
                _patch(ctx, slot["id"], clean, monday)
    _wishes(ctx, FLOW_WEEK, [FLOW_TAG])


def _wishes(ctx: FlowContext, monday: dt.date, tags: list[str]) -> None:
    body = {"tags": tags, "words": [], "ingredients": []}
    resp = ctx.put(f"/api/wishes?today={monday}&week={monday}", body)
    ctx.expect_status(resp, 200, "PUT /api/wishes")


def _recipe(ctx: FlowContext, title: str, ingredients: str, category: str = "single_course") -> int:
    body = {
        "title": title,
        "category": category,
        "servings": 2,
        "tags": [FLOW_TAG],
        "ingredients_text": ingredients,
    }
    resp = ctx.post(f"/api/recipes?today={FLOW_WEEK}", body)
    ctx.expect_status(resp, 201, "POST /api/recipes")
    recipe_id: int = resp.json()["id"]
    flags = {"to_try": True, "is_favorite": True}
    resp = ctx.patch(f"/api/recipes/{recipe_id}?today={FLOW_WEEK}", flags)
    ctx.expect_status(resp, 200, "PATCH /api/recipes/{id}")
    return recipe_id


def propose_change_discard_accept(ctx: FlowContext) -> None:
    _reset(ctx)
    own = {_recipe(ctx, title, "200 g di riso") for title in TITLES}
    planned = _recipe(ctx, PLANNED, "200 g di riso")
    _recipe(ctx, DESSERT, "250 g di mascarpone", category="dessert")
    today = _day(FLOW_WEEK, 3)  # Thursday: Monday to Wednesday are past
    friday = _day(FLOW_WEEK, 4)
    week = _week(ctx, FLOW_WEEK, today)
    _patch(ctx, _slot(week, today, "lunch")["id"], {"kind": "free"}, today)
    dinner = _slot(week, today, "dinner")
    _patch(ctx, dinner["id"], {"recipe_id": planned, "people": 1, "servings": 2}, today)
    resp = ctx.post(f"/api/plan/slots/{dinner['id']}/leftovers?today={today}", {})
    ctx.expect_status(resp, 200, "avanzi del giovedì")
    _patch(ctx, _slot(week, friday, "dinner")["id"], {"kind": "out"}, today)
    before = _week(ctx, FLOW_WEEK, today)
    weekend = {(_day(FLOW_WEEK, d).isoformat(), m) for d in (5, 6) for m in ("lunch", "dinner")}
    query = f"today={today}&week={FLOW_WEEK}"

    data = _post(ctx, f"/api/plan/proposals?{query}", "Proponimi")
    drafts = _drafts(data["week"]["slots"])
    ctx.expect(
        (data["outcome"], data["proposed"], set(drafts)) == ("proposed", 4, weekend),
        f"bozze: {data['outcome']} {data['proposed']} {sorted(drafts)}",
    )
    # Never the dessert (D14 a), though it has the wish, "da provare" and the star too.
    ctx.expect(set(drafts.values()) <= own, f"proposte non delle ricette dei controlli: {drafts}")
    keys = ("kind", "recipe", "people", "servings", "leftover_of", "skipped")
    for old, new in zip(before, data["week"]["slots"], strict=True):
        same = all(old[k] == new[k] for k in keys)
        ctx.expect(same, f"Proponimi ha cambiato {new['date']} {new['meal']} ({new['kind']})")
    reasons = next(s for s in data["week"]["slots"] if s["draft"])["draft"]["reasons"]
    ctx.expect(reasons[0] == {"code": "to_try", "params": {}}, f"perché: {reasons!r}")

    saturday = _slot(data["week"]["slots"], _day(FLOW_WEEK, 5), "dinner")
    changed = _post(
        ctx, f"/api/plan/proposals/slots/{saturday['id']}/change?today={today}", "cambia"
    )
    new_draft = changed["slot"]["draft"]
    ctx.expect(
        changed["outcome"] == "proposed"
        and new_draft["recipe"]["id"] != saturday["draft"]["recipe"]["id"],
        f"cambia: {changed['outcome']} {new_draft!r}",
    )

    resp = ctx.delete(f"/api/plan/proposals?{query}")
    ctx.expect_status(resp, 200, "Scarta le proposte")
    ctx.expect(resp.json()["discarded"] == 4, f"scartate: {resp.json()['discarded']}")
    ctx.expect(_drafts(_week(ctx, FLOW_WEEK, today)) == {}, "bozze rimaste dopo Scarta")

    drafts = _drafts(_post(ctx, f"/api/plan/proposals?{query}", "Proponimi")["week"]["slots"])
    accepted = _post(ctx, f"/api/plan/proposals/accept?{query}", "Accetta tutto")
    ctx.expect(accepted["accepted"] == 4, f"accettate: {accepted['accepted']}")
    after = accepted["week"]["slots"]
    for on, meal in weekend:
        slot = next(s for s in after if (s["date"], s["meal"]) == (on, meal))
        ctx.expect(
            slot["kind"] == "recipe" and slot["recipe"]["id"] == drafts[(on, meal)],
            f"{on} {meal} non accettato: {slot['kind']}",
        )
    ctx.expect(
        all(s["kind"] == "empty" for s in after if s["date"] < today.isoformat()),
        "un giorno passato è stato pianificato",
    )


def expiring_product_steers_proponimi(ctx: FlowContext) -> None:
    today = _day(NEXT_WEEK, 6)  # Sunday: two empty meals
    expires = today + dt.timedelta(days=2)
    body = {"label": CHEESE, "expires_on": expires.isoformat()}
    resp = ctx.post(f"/api/pantry/products?today={today}", body)
    ctx.expect_status(resp, 201, "aggiungi in dispensa con scadenza")
    key = resp.json()["item_key"]
    _delete_recipes(ctx, CHEESE_RECIPE)
    # No wish this week: the reasons of the cheese recipe are "da provare" and the product.
    _wishes(ctx, NEXT_WEEK, [])
    cheese = _recipe(ctx, CHEESE_RECIPE, f"200 g di {CHEESE}\n2 uova")

    data = _post(ctx, f"/api/plan/proposals?today={today}&week={NEXT_WEEK}", "Proponimi")
    found = [
        s["draft"]
        for s in data["week"]["slots"]
        if s["draft"] and s["draft"]["recipe"]["id"] == cheese
    ]
    reason = {"code": "uses_ingredient", "params": {"text": key}}
    ctx.expect(
        len(found) == 1 and reason in found[0]["reasons"],
        f"la ricetta con il prodotto in scadenza: {found!r}",
    )
    resp = ctx.delete(f"/api/plan/proposals?today={today}&week={NEXT_WEEK}")
    ctx.expect_status(resp, 200, "Scarta le proposte")


CHECKS = [
    Check(
        step=4,
        task="T25",
        name="Proponimi → cambia → Scarta → Accetta tutto; liberi, fuori, avanzi, passati intatti",
        run=propose_change_discard_accept,
        order=30,
    ),
    Check(
        step=11,
        task="T25",
        name="prodotto in scadenza: ingrediente da usare nella proposta (API)",
        run=expiring_product_steers_proponimi,
        order=30,
    ),
]
