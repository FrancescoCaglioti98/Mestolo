"""Steps 5, 6 and 7 (T41, API): the shopping list.

- Step 5: a recipe in the plan fills the list by itself (indicative quantity, "a cosa
  serve"); a manual item; an item moved to another aisle stays there the next day; the
  recipe removed from the plan takes its items away.
- Step 6: "Controlla prima di uscire": "ce l'ho" removes an item, "da comprare" moves it
  to the items to buy, an item without an answer stays and counts as to buy.
- Step 7: a tick buys the prefilled quantity and the pantry never estimates more than
  that; the quantity can be changed; "Ho fatto la spesa" buys the selected items (the
  "Controlla" ones without an answer included) and leaves the others, none "finito".

Everything happens in a week of its own (``FLOW_WEEK``, 2091) with its own "today": the
events are dated on that day and the pantry reads only the events up to the client's
day, so the owner's list and pantry of today never see them. The items of "Controlla"
are products known **by their text** (``CHECK_ITEMS``, unrecognized lines of the recipe
of these checks): their answers calibrate only their own margin, never one of the
owner's catalog products. At every run the recipe, the manual item and the week are
reset, the "Controlla" items are made uncertain again (an alignment, then
``fresh_uncertain``) and every tick is undone at the end (the purchase events go away):
running flow_check twice stays green.
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

from flowlib import Check, CheckFailed, FlowContext

#: The Monday of the week of these checks (nobody plans meals or shops in 2091).
FLOW_WEEK = dt.date(2091, 1, 1)
TUESDAY = FLOW_WEEK + dt.timedelta(days=1)
WEDNESDAY = FLOW_WEEK + dt.timedelta(days=2)
FLOW_TAG = "flowcheck-t41"
RECIPE = "Flow T41 peperonata dei controlli"
PEPPER = "bell_pepper"
HERBS = "Flow T41 erbette"
#: The "Controlla" items: answered "ce l'ho", answered "da comprare", without an answer.
CHECK_ITEMS = ("Flow T41 legumi misti", "Flow T41 cereali misti", "Flow T41 semi misti")
SOAP = "Flow T41 detersivo"


def _key(label: str) -> str:
    """The ``item_key`` of a text (``app.domain.shopping.item_key``: lowercase, spaces)."""
    return " ".join(label.lower().split())


def _list(ctx: FlowContext, today: dt.date = FLOW_WEEK) -> dict[str, Any]:
    data: dict[str, Any] = ctx.get_json(f"/api/shopping?today={today}")
    return data


def _send(
    ctx: FlowContext, method: str, path: str, body: Any = None, *, status: int = 201
) -> dict[str, Any]:
    resp = ctx.request(method, f"/api/shopping{path}?today={FLOW_WEEK}", json_body=body)
    ctx.expect_status(resp, status, f"{method} /api/shopping{path}")
    data: dict[str, Any] = resp.json()
    return data


def _to_buy(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for group in data["aisles"] for item in group["items"]}


def _check(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in data["check"]}


def _cart(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["key"]: item for item in data["cart"]}


def _keys(data: dict[str, Any]) -> set[str]:
    return set(_to_buy(data)) | set(_check(data)) | set(_cart(data))


def _week(ctx: FlowContext) -> list[dict[str, Any]]:
    slots: list[dict[str, Any]] = ctx.get_json(f"/api/plan?today={FLOW_WEEK}&week={FLOW_WEEK}")[
        "slots"
    ]
    return slots


def _patch_slot(ctx: FlowContext, slot_id: int, body: dict[str, Any]) -> None:
    resp = ctx.patch(f"/api/plan/slots/{slot_id}?today={FLOW_WEEK}", body)
    ctx.expect_status(resp, 200, f"PATCH /api/plan/slots/{slot_id}")


def _reset(ctx: FlowContext) -> None:
    """Remove what an earlier run left: recipes, manual items, the week, the cart."""
    for item in ctx.get_json(f"/api/recipes?today={FLOW_WEEK}&q={FLOW_TAG}")["items"]:
        if FLOW_TAG in item["tags"]:
            resp = ctx.delete(f"/api/recipes/{item['id']}?today={FLOW_WEEK}")
            ctx.expect_status(resp, 204, "DELETE /api/recipes/{id}")
    household = int(ctx.get_json("/api/settings")["household_size"])
    for slot in _week(ctx):
        if slot["kind"] != "empty":
            clean = {"kind": "empty", "people": household, "servings": household}
            _patch_slot(ctx, slot["id"], {**clean, "guest_names": []})
    data = _list(ctx)
    for item in data["cart"]:
        _send(ctx, "DELETE", f"/cart/{item['purchase']['cart_id']}", status=200)
    for item in _to_buy(_list(ctx)).values():
        if item["key"] == _key(SOAP):
            for manual_id in item["manual_ids"]:
                _send(ctx, "DELETE", f"/manual/{manual_id}", status=200)


def _plan_recipe(ctx: FlowContext) -> int:
    lines = ["4 peperoni", f"{HERBS} q.b.", *CHECK_ITEMS]
    body = {
        "title": RECIPE,
        "category": "single_course",
        "servings": 2,
        "tags": [FLOW_TAG],
        "ingredients_text": "\n".join(lines),
    }
    resp = ctx.post(f"/api/recipes?today={FLOW_WEEK}", body)
    ctx.expect_status(resp, 201, "POST /api/recipes")
    recipe_id: int = resp.json()["id"]
    dinner = next(
        s for s in _week(ctx) if s["date"] == WEDNESDAY.isoformat() and s["meal"] == "dinner"
    )
    _patch_slot(ctx, dinner["id"], {"recipe_id": recipe_id, "people": 2, "servings": 2})
    ctx.state["shopping.slot_id"] = dinner["id"]
    ctx.state["shopping.recipe_id"] = recipe_id
    return int(dinner["id"])


def _pantry_amount(ctx: FlowContext, key: str) -> float | None:
    resp = ctx.get(f"/api/pantry/product?today={FLOW_WEEK}&key={quote(key)}")
    if resp.status == 404:
        return None
    ctx.expect_status(resp, 200, f"GET /api/pantry/product {key}")
    amount: float | None = resp.json()["amount"]
    return amount


# --- step 5 ----------------------------------------------------------------------------


def list_follows_the_plan(ctx: FlowContext) -> None:
    _reset(ctx)
    slot_id = _plan_recipe(ctx)

    data = _list(ctx)
    pepper = _to_buy(data).get(PEPPER)
    ctx.expect(pepper is not None, "i peperoni del piano non sono da comprare")
    assert pepper is not None
    ctx.expect(
        [q["display"]["amount"] for q in pepper["quantity"]] == [4],
        f"quantità indicativa dei peperoni: {pepper['quantity']!r}",
    )
    ctx.expect(
        [u["slot_id"] for u in pepper["uses"]] == [slot_id], f"a cosa serve: {pepper['uses']!r}"
    )
    ctx.expect(_key(HERBS) in _to_buy(data), "la riga non riconosciuta non è da comprare")

    data = _send(ctx, "POST", "/manual", {"label": SOAP})
    soap = _to_buy(data).get(_key(SOAP))
    ctx.expect(soap is not None and soap["manual_ids"], "la voce a mano non è in lista")
    assert soap is not None
    data = _send(ctx, "DELETE", f"/manual/{soap['manual_ids'][0]}", status=200)
    ctx.expect(_key(SOAP) not in _keys(data), "la voce a mano tolta è ancora in lista")

    moved = {"key": _key(HERBS), "aisle": "frozen"}
    try:
        _send(ctx, "PUT", "/aisle-overrides", moved, status=200)
        herbs = _to_buy(_list(ctx, TUESDAY)).get(_key(HERBS))
        ctx.expect(
            herbs is not None and herbs["aisle"] == "frozen",
            f"il reparto scelto non è ricordato il giorno dopo: {herbs!r}",
        )
    finally:
        _send(ctx, "PUT", "/aisle-overrides", {**moved, "aisle": "other"}, status=200)

    _patch_slot(ctx, slot_id, {"kind": "empty"})
    left = _keys(_list(ctx)) & {PEPPER, _key(HERBS), *map(_key, CHECK_ITEMS)}
    ctx.expect(not left, f"tolta la ricetta dal piano restano: {sorted(left)}")
    _plan_recipe(ctx)


# --- step 6 ----------------------------------------------------------------------------


def _make_uncertain(ctx: FlowContext, label: str) -> None:
    """A product known by its text, aligned and then uncertain: it is in "Controlla"."""
    key = quote(_key(label))
    resp = ctx.get(f"/api/pantry/product?today={FLOW_WEEK}&key={key}")
    if resp.status == 404:
        added = ctx.post(f"/api/pantry/products?today={FLOW_WEEK}", {"label": label})
        ctx.expect_status(added, 201, f"aggiungi {label}")
    for body in (
        {"type": "manual_set", "quantity": {"amount": 1, "unit": "piece"}},
        {"type": "fresh_uncertain"},
    ):
        resp = ctx.post(f"/api/pantry/product/events?today={FLOW_WEEK}&key={key}", body)
        ctx.expect_status(resp, 201, f"{body['type']} {label}")


def check_before_leaving(ctx: FlowContext) -> None:
    if "shopping.slot_id" not in ctx.state:
        raise CheckFailed("manca la ricetta del passo 5")
    have, to_buy, unanswered = (_key(label) for label in CHECK_ITEMS)
    for label in CHECK_ITEMS:
        _make_uncertain(ctx, label)
    data = _list(ctx)
    ctx.expect(
        {have, to_buy, unanswered} <= set(_check(data)),
        f"Controlla prima di uscire: {sorted(_check(data))}",
    )

    data = _send(ctx, "POST", "/check", {"key": have, "answer": "have"})
    ctx.expect(have not in _keys(data), "«ce l'ho» non toglie la voce")
    data = _send(ctx, "POST", "/check", {"key": to_buy, "answer": "to_buy"})
    ctx.expect(
        to_buy in _to_buy(data) and to_buy not in _check(data),
        "«da comprare» non sposta la voce tra quelle da comprare",
    )
    ctx.expect(unanswered in _check(data), "la voce senza risposta non è più in Controlla")


# --- step 7 ----------------------------------------------------------------------------


def tick_and_bulk_purchase(ctx: FlowContext) -> None:
    if "shopping.slot_id" not in ctx.state:
        raise CheckFailed("manca la ricetta del passo 5")
    _, to_buy, unanswered = (_key(label) for label in CHECK_ITEMS)
    try:
        before = _list(ctx)
        prefill = _to_buy(before)[PEPPER]["prefill"]["amount"]
        held = _pantry_amount(ctx, PEPPER) or 0.0
        data = _send(ctx, "POST", "/cart", {"key": PEPPER})
        purchase = _cart(data)[PEPPER]["purchase"]
        ctx.expect(purchase["amount"] == prefill, f"quantità precompilata: {purchase!r}")
        after = _pantry_amount(ctx, PEPPER)
        ctx.expect(
            after is not None and prefill <= after <= prefill + held,
            f"dispensa dopo la spunta: {after} (comprati {prefill}, prima {held})",
        )
        body = {"quantity": {"amount": 2, "unit": "piece"}}
        _send(ctx, "PATCH", f"/cart/{purchase['cart_id']}", body, status=200)
        ctx.expect(_pantry_amount(ctx, PEPPER) == 2, "la quantità cambiata non arriva in dispensa")

        # "Ho fatto la spesa": the herbs were not found; the rest is bought.
        offered = set(_to_buy(data)) | set(_check(data))
        ctx.expect(
            {to_buy, unanswered, _key(HERBS)} <= offered, f"voci proposte: {sorted(offered)}"
        )
        items = [{"key": to_buy}, {"key": unanswered}]
        data = _send(ctx, "POST", "/bulk-purchase", {"items": items})
        ctx.expect(
            {PEPPER, to_buy, unanswered} <= set(_cart(data)), f"carrello: {sorted(_cart(data))}"
        )
        ctx.expect(_key(HERBS) in _to_buy(data), "la voce non trovata non è più da comprare")
        for key in (PEPPER, to_buy, unanswered, _key(HERBS)):
            resp = ctx.get(f"/api/pantry/product?today={FLOW_WEEK}&key={quote(key)}")
            if resp.status == 200:
                ctx.expect(resp.json()["status"] != "finito", f"{key} è finito senza risposta")
    finally:
        for item in _list(ctx)["cart"]:
            _send(ctx, "DELETE", f"/cart/{item['purchase']['cart_id']}", status=200)


CHECKS = [
    Check(
        step=5,
        task="T41",
        name="la lista segue il piano: quantità, a cosa serve, voce a mano, reparto (API)",
        run=list_follows_the_plan,
        order=10,
    ),
    Check(
        step=6,
        task="T41",
        name="Controlla prima di uscire: ce l'ho, da comprare, senza risposta (API)",
        run=check_before_leaving,
        order=10,
    ),
    Check(
        step=7,
        task="T41",
        name="spunta con quantità precompilata, Ho fatto la spesa (API)",
        run=tick_and_bulk_purchase,
        order=10,
    ),
]
