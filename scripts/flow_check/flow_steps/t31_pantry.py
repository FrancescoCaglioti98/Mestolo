"""Steps 8, 9 and 11 (T31, API): the pantry part.

- Step 8: a day passes → the planned meal counts as done **and the pantry scales**: the
  flour of the tart of step 4 (``t20_plan``, Monday dinner of ``FLOW_WEEK``) goes down
  by at least the recipe dose (the margin is ≥ 1) and never becomes "finito"; what the
  page shows ("circa …", ``shown``) is never more than the estimate (FIX-20).
- Step 9: marking that meal "saltato" restores the estimate; "annulla" lowers it again.
- Step 11 (pantry part): an expiry date typed by hand makes the product "in scadenza".

Everything happens in the weeks of ``t20_plan`` (2090) with their own "today": the
events are dated on that "today" and the pantry reads only the events up to the
client's day, so the owner's pantry of today never sees them. The flour is set with a
"ne ho circa…" (``manual_set``) at every run, so the checks are repeatable. The product
with an expiry date is a text product of these checks (``EXPIRY_LABEL``).

The upper bound of the margin (``MARGIN_MAX``) is imported from the pure domain of the
backend, where it is defined once (``__main__.py`` puts ``backend/`` on the path).
"""

import datetime as dt
from typing import Any
from urllib.parse import quote

from flowlib import Check, CheckFailed, FlowContext

from app.domain.pantry import MARGIN_MAX
from flow_steps.t20_plan import FLOW_WEEK

TUESDAY = FLOW_WEEK + dt.timedelta(days=1)
FLOUR = "flour"
FLOUR_SET = 2000.0
EXPIRY_LABEL = "Flow T31 burrata"


def _product(ctx: FlowContext, key: str, today: dt.date) -> dict[str, Any]:
    data: dict[str, Any] = ctx.get_json(f"/api/pantry/product?today={today}&key={quote(key)}")
    return data


def _monday_dinner(ctx: FlowContext, today: dt.date) -> dict[str, Any]:
    slots = ctx.get_json(f"/api/plan?today={today}&week={FLOW_WEEK}")["slots"]
    dinner: dict[str, Any] = next(
        s for s in slots if s["date"] == FLOW_WEEK.isoformat() and s["meal"] == "dinner"
    )
    if not dinner["recipe"]:
        raise CheckFailed("manca la cena del passo 4 (T20)")
    return dinner


def _flour_dose(ctx: FlowContext, dinner: dict[str, Any]) -> float:
    """Grams of flour of the Monday dinner: recipe dose scaled to the meal's servings."""
    recipe = ctx.get_json(f"/api/recipes/{dinner['recipe']['id']}?today={TUESDAY}")
    lines = [line for line in recipe["ingredients"] if line["ingredient_id"] == FLOUR]
    ctx.expect(len(lines) == 1 and lines[0]["unit"] == "g", "la torta non ha la farina in g")
    grams = float(lines[0]["quantity"])
    return grams * int(dinner["servings"]) / int(recipe["servings"])


def _set_flour(ctx: FlowContext) -> None:
    body = {"type": "manual_set", "quantity": {"amount": FLOUR_SET, "unit": "g"}}
    resp = ctx.post(f"/api/pantry/product/events?today={FLOW_WEEK}&key={FLOUR}", body)
    ctx.expect_status(resp, 201, "ne ho circa 2 kg di farina")


def _scaled(ctx: FlowContext, amount: float | None, dose: float, what: str) -> None:
    ctx.expect(amount is not None, f"{what}: stima sconosciuta")
    assert amount is not None
    ctx.expect(
        FLOUR_SET - dose * MARGIN_MAX - 1e-6 <= amount <= FLOUR_SET - dose + 1e-6,
        f"{what}: {amount} g, attesi tra {FLOUR_SET - dose * MARGIN_MAX} e {FLOUR_SET - dose}",
    )


def _shown_not_more(ctx: FlowContext, item: dict[str, Any], what: str) -> None:
    """FIX-20: the page shows the estimate rounded down, never above it."""
    shown = item["shown"]
    ctx.expect(shown is not None, f"{what}: nessuna quantità mostrata")
    grams = shown["amount"] * (1000 if shown["unit"] in ("kg", "l") else 1)
    ctx.expect(
        grams <= item["amount"] + 1e-6 or (shown["below"] and item["amount"] < grams),
        f"{what}: mostrati {grams} g, più della stima di {item['amount']} g",
    )


def pantry_scales_after_a_day(ctx: FlowContext) -> None:
    dinner = _monday_dinner(ctx, TUESDAY)
    ctx.expect(dinner["done"] and not dinner["skipped"], "la cena di lunedì non conta come fatta")
    dose = _flour_dose(ctx, dinner)
    _set_flour(ctx)
    monday = _product(ctx, FLOUR, FLOW_WEEK)
    ctx.expect(monday["amount"] == FLOUR_SET, f"lunedì: {monday['amount']} g di farina")
    tuesday = _product(ctx, FLOUR, TUESDAY)
    _scaled(ctx, tuesday["amount"], dose, "martedì")
    _shown_not_more(ctx, tuesday, "martedì")
    ctx.expect(tuesday["status"] != "finito", "la farina è finita senza una risposta")


def skipped_meal_restores_the_pantry(ctx: FlowContext) -> None:
    dinner = _monday_dinner(ctx, TUESDAY)
    dose = _flour_dose(ctx, dinner)
    url = f"/api/plan/slots/{dinner['id']}?today={TUESDAY}"
    try:
        resp = ctx.patch(url, {"skipped": True})
        ctx.expect_status(resp, 200, "segna saltato")
        restored = _product(ctx, FLOUR, TUESDAY)["amount"]
        ctx.expect(restored == FLOUR_SET, f"saltato: {restored} g, attesi {FLOUR_SET}")
    finally:
        ctx.expect_status(ctx.patch(url, {"skipped": False}), 200, "annulla saltato")
    _scaled(ctx, _product(ctx, FLOUR, TUESDAY)["amount"], dose, "dopo annulla")


def expiry_typed_by_hand(ctx: FlowContext) -> None:
    expires = FLOW_WEEK + dt.timedelta(days=3)
    body = {"label": EXPIRY_LABEL, "expires_on": expires.isoformat()}
    resp = ctx.post(f"/api/pantry/products?today={FLOW_WEEK}", body)
    ctx.expect_status(resp, 201, "aggiungi con scadenza")
    item = resp.json()
    ctx.expect(
        (item["expires_on"], item["expiring_soon"]) == (expires.isoformat(), True),
        f"scadenza: {item['expires_on']} in scadenza={item['expiring_soon']}",
    )
    fresh = ctx.get_json(f"/api/pantry?today={FLOW_WEEK}")["fresh"]
    ctx.expect(
        any(i["item_key"] == item["item_key"] for i in fresh), "non è tra i freschi della pagina"
    )


CHECKS = [
    Check(
        step=8,
        task="T31",
        name="passa un giorno: la dispensa scala la dose del pasto fatto (API)",
        run=pantry_scales_after_a_day,
        order=10,
    ),
    Check(
        step=9,
        task="T31",
        name="pasto saltato: la stima della dispensa torna su; annulla la riabbassa (API)",
        run=skipped_meal_restores_the_pantry,
        order=10,
    ),
    Check(
        step=11,
        task="T31",
        name="scadenza scritta a mano: prodotto in scadenza (API)",
        run=expiry_typed_by_hand,
        order=10,
    ),
]
