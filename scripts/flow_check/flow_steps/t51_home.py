"""Step 11 (T51, API): an expiry typed by hand → a notice on the home.

A product added with an expiry date two days ahead is in the "In scadenza" section of
``GET /api/home`` and, with the same ``today``, among the automatic ingredients to use
of the week (``from_pantry`` of ``GET /api/wishes``): "Proponimi qualcosa che li usa"
only opens the plan week of ``proposal_week``, it writes nothing. The home never asks
more than 2 urgent questions.

The check uses **its own week** (``FLOW_WEEK``, 2093) and its own text product, whose
events fall in 2093: the owner's pantry of today never sees it. Adding the product again
on a later run only writes one more purchase with the same expiry: repeatable.
"""

import datetime as dt
from typing import Any

from flowlib import Check, FlowContext

#: Monday of the week of this check (nobody plans meals in 2093; no other check uses it).
FLOW_WEEK = dt.date(2093, 6, 1)
WEDNESDAY = FLOW_WEEK + dt.timedelta(days=2)
EXPIRES = WEDNESDAY + dt.timedelta(days=2)
LABEL = "Flow T51 robiola della home"


def expiry_notice_on_the_home(ctx: FlowContext) -> None:
    body = {"label": LABEL, "expires_on": EXPIRES.isoformat()}
    resp = ctx.post(f"/api/pantry/products?today={FLOW_WEEK}", body)
    ctx.expect_status(resp, 201, "aggiungi con scadenza")
    key = resp.json()["item_key"]

    home: dict[str, Any] = ctx.get_json(f"/api/home?today={WEDNESDAY}")
    expiring = {item["item_key"]: item["expires_on"] for item in home["expiring"]}
    ctx.expect(
        expiring.get(key) == EXPIRES.isoformat(), f"avviso di scadenza in home: {expiring!r}"
    )
    ctx.expect(len(home["questions"]) <= 2, f"più di 2 domande urgenti: {home['questions']!r}")
    week = home["proposal_week"]
    wishes = ctx.get_json(f"/api/wishes?today={WEDNESDAY}&week={week}")["from_pantry"]
    ctx.expect(
        any(item["key"] == key and item["reason"] == "expiring_soon" for item in wishes),
        f"non è tra gli ingredienti da usare della settimana {week}: {wishes!r}",
    )
    # Already expired the next week: no notice any more.
    later = ctx.get_json(f"/api/home?today={EXPIRES + dt.timedelta(days=1)}")["expiring"]
    ctx.expect(all(item["item_key"] != key for item in later), "avviso dopo la scadenza")


CHECKS = [
    Check(
        step=11,
        task="T51",
        name="scadenza a mano → avviso in home e ingrediente da usare (API)",
        run=expiry_notice_on_the_home,
        order=40,
    ),
]
