"""Step 11 (T32, API): the barcode part.

A product added with a code the instance has never seen (as after "OFF does not know
it": the user types the name) is in the pantry as a purchase with its quantity, and the
code **stays associated**: reading it again gives the same product without asking Open
Food Facts. A code that is not a food barcode is refused before anything is asked.

These checks never make the instance ask the real Open Food Facts: the only code looked
up is the one added first (the cache answers), so they run against ``make dev``, the
E2E server or the container alike. The OFF answers themselves (known product, unknown,
network error) are covered by ``backend/tests/test_barcode_api.py`` and
``frontend/e2e/barcode.spec.ts`` with the fixture answers.

The event is dated on a "today" of its own (2091), so the owner's pantry of today never
sees it; the product is a text product of these checks (``LABEL``), repeatable.
"""

import datetime as dt
from typing import Any

from flowlib import Check, FlowContext

TODAY = dt.date(2091, 2, 5)
# A restricted-circulation EAN-13 (prefix 200: never a real product), valid check digit.
CODE = "2000320000061"
LABEL = "Flow T32 grissini"
GRAMS = 250.0


def barcode_named_by_hand_stays_associated(ctx: FlowContext) -> None:
    resp = ctx.post(
        f"/api/barcodes/{CODE}/pantry?today={TODAY}",
        {"label": LABEL, "quantity": {"amount": GRAMS, "unit": "g"}},
    )
    ctx.expect_status(resp, 201, "POST /api/barcodes/{code}/pantry")
    item: dict[str, Any] = resp.json()
    ctx.expect(item["item_key"] == LABEL.lower(), f"prodotto: {item['item_key']!r}")
    ctx.expect(item["status"] != "finito", f"stato dopo un acquisto: {item['status']!r}")
    ctx.expect(item["last_purchase_on"] == TODAY.isoformat(), f"acquisto: {item!r}")

    found: dict[str, Any] = ctx.get_json(f"/api/barcodes/{CODE}")
    ctx.expect(found["status"] == "found", f"codice non associato: {found!r}")
    ctx.expect(found["name"] == LABEL, f"nome: {found['name']!r}")
    ctx.expect(found["ingredient"] is None, f"voce del catalogo: {found['ingredient']!r}")
    ctx.expect(
        found["quantity"] == {"amount": GRAMS, "unit": "g"}, f"formato: {found['quantity']!r}"
    )

    resp = ctx.get("/api/barcodes/12345")
    ctx.expect_status(resp, 400, "GET /api/barcodes/{non un codice}")
    ctx.expect(resp.json()["detail"]["code"] == "invalid_barcode", resp.text[:200])


CHECKS = [
    Check(
        step=11,
        task="T32",
        name="codice a barre: nome a mano, acquisto con quantità, il codice resta associato (API)",
        run=barcode_named_by_hand_stays_associated,
        order=20,
    ),
]
