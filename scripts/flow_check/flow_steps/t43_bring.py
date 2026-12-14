"""Step 13 (T43, API): "Invia a Bring!" — never with the real Bring!.

What is checked depends on the instance (``GET /api/settings``):

- **no Bring! credentials** (the CI container, a fresh install): there is no Bring!
  (``bring_available`` false, ``404 bring_not_configured`` on both routes) and the list
  does not change;
- **credentials and** ``MESTOLO_FLOW_BRING_FAKE=1`` in the environment of flow_check (the
  instance runs with ``MESTOLO_BRING_CLIENT=fake``, e.g. ``backend/tests/test_flow_check.py``):
  the fake account's list "Casa" receives exactly the items to buy (a manual item of these
  checks included), the list "Non risponde" fails with ``502 bring_failed`` (network) and
  the list of Mestolo stays the same; the ``bring_list`` setting is put back;
- **credentials without the flag** (maybe the owner's real account): only what is decided
  before calling Bring!: a request whose items are not the list is refused (``409``), so
  the real Bring! is never called.

The offline notice of step 13 is a browser behaviour: it is checked by
``frontend/e2e/bring.spec.ts``, not here. Every run removes its manual item.
"""

import datetime as dt
import os
from typing import Any

from flowlib import Check, FlowContext

#: The day of these checks (nobody shops in 2093): the list is read for this day.
FLOW_DAY = dt.date(2093, 3, 2)
SOAP = "Flow T43 detersivo"
#: Set by whoever runs flow_check against an instance with the fake Bring! client.
FAKE_FLAG = "MESTOLO_FLOW_BRING_FAKE"


def _list(ctx: FlowContext) -> dict[str, Any]:
    data: dict[str, Any] = ctx.get_json(f"/api/shopping?today={FLOW_DAY}")
    return data


def _outgoing(data: dict[str, Any]) -> list[dict[str, str]]:
    """What the page sends: "Controlla" without an answer, then to buy, with a name."""
    items = [*data["check"], *(item for group in data["aisles"] for item in group["items"])]
    return [{"key": item["key"], "name": item["label"], "spec": ""} for item in items]


def _send(ctx: FlowContext, items: list[dict[str, str]]) -> Any:
    return ctx.post(f"/api/bring/send?today={FLOW_DAY}", {"items": items})


def _detail(resp: Any) -> Any:
    return resp.json().get("detail")


def send_to_bring(ctx: FlowContext) -> None:
    settings = ctx.get_json("/api/settings")
    before = _list(ctx)
    if not settings["bring_available"]:
        _without_credentials(ctx, before)
    elif os.environ.get(FAKE_FLAG, "").strip() in {"1", "true", "yes"}:
        _with_the_fake_account(ctx, settings["bring_list"])
    else:
        # Maybe a real account: the server refuses a request that is not the list before
        # it calls Bring!, so nothing reaches it.
        resp = _send(ctx, [{"key": "flow t43 not in the list", "name": SOAP, "spec": ""}])
        ctx.expect_status(resp, 409, "POST /api/bring/send con voci che non sono la lista")
        ctx.expect(_list(ctx) == before, "la lista è cambiata")


def _without_credentials(ctx: FlowContext, before: dict[str, Any]) -> None:
    for resp, what in (
        (ctx.get("/api/bring/lists"), "GET /api/bring/lists"),
        (_send(ctx, [{"key": "soap", "name": SOAP, "spec": ""}]), "POST /api/bring/send"),
    ):
        ctx.expect_status(resp, 404, f"{what} senza credenziali")
        ctx.expect(_detail(resp) == {"code": "bring_not_configured"}, f"{what}: {resp.text}")
    ctx.expect(_list(ctx) == before, "la lista è cambiata")


def _with_the_fake_account(ctx: FlowContext, chosen: str | None) -> None:
    added = ctx.post(f"/api/shopping/manual?today={FLOW_DAY}", {"label": SOAP})
    ctx.expect_status(added, 201, "POST /api/shopping/manual")
    try:
        lists = {item["id"]: item["name"] for item in ctx.get_json("/api/bring/lists")["lists"]}
        ctx.expect({"fake-home", "fake-broken"} <= set(lists), f"liste finte: {lists}")
        data = _list(ctx)
        items = _outgoing(data)
        ctx.expect(SOAP.lower() in {item["key"] for item in items}, "voce a mano non da comprare")

        ctx.expect_status(ctx.patch("/api/settings", {"bring_list": "fake-home"}), 200, "PATCH")
        resp = _send(ctx, items)
        ctx.expect_status(resp, 200, "POST /api/bring/send (Casa)")
        expected = {"sent": len(items), "list": {"id": "fake-home", "name": lists["fake-home"]}}
        ctx.expect(resp.json() == expected, f"invio: {resp.text}")
        ctx.expect(_list(ctx) == data, "la lista è cambiata dopo l'invio")

        ctx.expect_status(ctx.patch("/api/settings", {"bring_list": "fake-broken"}), 200, "PATCH")
        resp = _send(ctx, items)
        ctx.expect_status(resp, 502, "POST /api/bring/send (Non risponde)")
        failed = {"code": "bring_failed", "params": {"reason": "network"}}
        ctx.expect(_detail(resp) == failed, f"errore: {resp.text}")
        ctx.expect(_list(ctx) == data, "la lista è cambiata dopo l'errore")
    finally:
        ctx.patch("/api/settings", {"bring_list": chosen})
        for item in _list(ctx)["aisles"]:
            for entry in item["items"]:
                if entry["key"] == SOAP.lower():
                    for manual_id in entry["manual_ids"]:
                        ctx.delete(f"/api/shopping/manual/{manual_id}?today={FLOW_DAY}")


CHECKS = [
    Check(
        step=13,
        task="T43",
        name="Invia a Bring!: senza credenziali niente, con il client finto voci e errori (API)",
        run=send_to_bring,
        order=10,
    ),
]
