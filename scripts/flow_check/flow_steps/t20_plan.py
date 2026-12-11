"""Steps 4, 8 and 9 (T20, API): the plan without Proponimi.

- Step 4: a meal out, one with 2 guests and their names, one of leftovers ("Metti negli
  avanzi"); "Ripeti una settimana passata" fills only the empty slots.
- Step 8: a day passes (the client's ``today``): the planned meal counts as done.
- Step 9: a skipped meal is not done; "saltato" is refused for a future meal.

The plan is global (one row per day and meal), so the checks use **their own weeks**,
far in the future (``FLOW_WEEK`` and the week before), with their own "today": the
owner's plan is never touched. Every run first empties those two weeks, so the checks
are repeatable. The recipes are those of step 1-2 (``t10_recipes``).
"""

import datetime as dt
from typing import Any

from flowlib import Check, CheckFailed, FlowContext

#: The Monday of the week used by these checks (nobody plans meals in 2090).
FLOW_WEEK = dt.date(2090, 1, 2)
PREV_WEEK = FLOW_WEEK - dt.timedelta(weeks=1)
GUESTS = ["Flow Anna", "Flow Marco"]


def _day(monday: dt.date, offset: int) -> dt.date:
    return monday + dt.timedelta(days=offset)


def _week(ctx: FlowContext, monday: dt.date, today: dt.date) -> list[dict[str, Any]]:
    data = ctx.get_json(f"/api/plan?today={today}&week={monday}")
    ctx.expect(len(data["slots"]) == 14, f"settimana {monday}: {len(data['slots'])} slot")
    slots: list[dict[str, Any]] = data["slots"]
    return slots


def _slot(slots: list[dict[str, Any]], on: dt.date, meal: str) -> dict[str, Any]:
    return next(s for s in slots if s["date"] == on.isoformat() and s["meal"] == meal)


def _patch(
    ctx: FlowContext, slot_id: int, body: dict[str, Any], today: dt.date, status: int = 200
) -> dict[str, Any]:
    resp = ctx.patch(f"/api/plan/slots/{slot_id}?today={today}", body)
    ctx.expect_status(resp, status, f"PATCH /api/plan/slots/{slot_id} {body}")
    data: dict[str, Any] = resp.json()
    return data


def _recipes(ctx: FlowContext) -> tuple[int, int, int]:
    ids: list[int] = []
    for name in ("tart", "salad", "risotto"):
        value = ctx.state.get(f"recipes.{name}_id")
        if not isinstance(value, int):
            raise CheckFailed("mancano le ricette dei passi 1-2 (T10)")
        ids.append(value)
    return ids[0], ids[1], ids[2]


def _reset(ctx: FlowContext, household: int) -> None:
    """Empty the two weeks of these checks (left by an earlier run)."""
    for monday in (PREV_WEEK, FLOW_WEEK):
        for slot in _week(ctx, monday, FLOW_WEEK):
            clean = {"kind": "empty", "people": household, "servings": household}
            if slot["guest_names"] or any(slot[k] != v for k, v in clean.items()):
                _patch(ctx, slot["id"], {**clean, "guest_names": []}, FLOW_WEEK)


def plan_out_guests_leftovers_and_repeat(ctx: FlowContext) -> None:
    tart, salad, risotto = _recipes(ctx)
    household = int(ctx.get_json("/api/settings")["household_size"])
    _reset(ctx, household)
    today = FLOW_WEEK
    week = _week(ctx, FLOW_WEEK, today)

    # Monday dinner: the tart with 2 guests and their names, cooking for the leftovers too.
    people = household + 2
    dinner = _slot(week, today, "dinner")
    body = {"recipe_id": tart, "people": people, "guest_names": GUESTS}
    slot = _patch(ctx, dinner["id"], {**body, "servings": people + household}, today)["slot"]
    ctx.expect(slot["guest_names"] == GUESTS, f"nomi degli ospiti: {slot['guest_names']!r}")
    spare = slot["leftovers"]["spare_servings"]
    ctx.expect(spare == household, f"porzioni avanzate: {spare}, attese {household}")
    names = ctx.get_json("/api/plan/guest-names")["items"]
    ctx.expect(set(GUESTS) <= set(names), f"suggerimenti dei nomi: {names!r}")

    # "Metti negli avanzi": the first empty slot after the meal (Tuesday lunch).
    resp = ctx.post(f"/api/plan/slots/{dinner['id']}/leftovers?today={today}", {})
    ctx.expect_status(resp, 200, "POST /api/plan/slots/{id}/leftovers")
    leftover = resp.json()["slot"]
    tuesday = _day(FLOW_WEEK, 1)
    ctx.expect(
        (leftover["date"], leftover["meal"], leftover["kind"])
        == (tuesday.isoformat(), "lunch", "leftover"),
        f"avanzi: {leftover['date']} {leftover['meal']} {leftover['kind']}",
    )
    ctx.expect(leftover["leftover_of"]["slot_id"] == dinner["id"], "avanzi senza origine")

    # Tuesday dinner: out.
    out = _patch(ctx, _slot(week, tuesday, "dinner")["id"], {"kind": "out"}, today)["slot"]
    ctx.expect(out["kind"] == "out" and out["recipe"] is None, "pasto fuori")

    # A past week: Monday dinner (taken in the shown week), Wednesday lunch + leftovers.
    past = _week(ctx, PREV_WEEK, today)
    _patch(ctx, _slot(past, PREV_WEEK, "dinner")["id"], {"recipe_id": salad}, today)
    wednesday = _day(PREV_WEEK, 2)
    origin = _slot(past, wednesday, "lunch")
    _patch(ctx, origin["id"], {"recipe_id": risotto, "servings": household * 2}, today)
    target = {"target_slot_id": _slot(past, wednesday, "dinner")["id"]}
    resp = ctx.post(f"/api/plan/slots/{origin['id']}/leftovers?today={today}", target)
    ctx.expect_status(resp, 200, "avanzi nella settimana passata")

    weeks = ctx.get_json(f"/api/plan/past-weeks?today={today}")["items"]
    ctx.expect(
        weeks and weeks[0]["week_start"] == PREV_WEEK.isoformat() and weeks[0]["meals"] == 2,
        f"settimane passate: {weeks[:1]!r}",
    )
    resp = ctx.post(
        f"/api/plan/repeat?today={today}",
        {"source_week": PREV_WEEK.isoformat(), "target_week": FLOW_WEEK.isoformat()},
    )
    ctx.expect_status(resp, 200, "POST /api/plan/repeat")
    data = resp.json()
    ctx.expect(
        (data["copied"], data["leftovers_copied"]) == (1, 1),
        f"copiati {data['copied']} pasti e {data['leftovers_copied']} avanzi, attesi 1 e 1",
    )
    shown = data["week"]["slots"]
    ctx.expect(
        _slot(shown, today, "dinner")["recipe"]["id"] == tart, "la cena non vuota è cambiata"
    )
    copied = _slot(shown, _day(FLOW_WEEK, 2), "lunch")
    ctx.expect(copied["recipe"] and copied["recipe"]["id"] == risotto, "pranzo non copiato")
    copied_leftover = _slot(shown, _day(FLOW_WEEK, 2), "dinner")
    ctx.expect(
        copied_leftover["kind"] == "leftover"
        and copied_leftover["leftover_of"]["slot_id"] == copied["id"],
        "avanzi non copiati con il loro pasto",
    )


def a_day_passes(ctx: FlowContext) -> None:
    tart, _, _ = _recipes(ctx)
    tuesday = _day(FLOW_WEEK, 1)
    week = _week(ctx, FLOW_WEEK, tuesday)
    dinner = _slot(week, FLOW_WEEK, "dinner")
    ctx.expect(
        dinner["recipe"] and dinner["recipe"]["id"] == tart, "manca la cena del passo 4 (T20)"
    )
    ctx.expect(dinner["done"] is True, "il pasto di ieri non conta come fatto")
    ctx.expect(_slot(week, tuesday, "lunch")["done"] is False, "gli avanzi contano come fatti")


def skipped_meal(ctx: FlowContext) -> None:
    tuesday = _day(FLOW_WEEK, 1)
    week = _week(ctx, FLOW_WEEK, tuesday)
    dinner = _slot(week, FLOW_WEEK, "dinner")
    ctx.expect(dinner["can_skip"] is True, "il pasto di ieri non si può segnare saltato")
    slot = _patch(ctx, dinner["id"], {"skipped": True}, tuesday)["slot"]
    ctx.expect(slot["skipped"] is True and slot["done"] is False, "un pasto saltato conta")
    future = _slot(week, _day(FLOW_WEEK, 2), "lunch")
    refused = _patch(ctx, future["id"], {"skipped": True}, tuesday, status=400)
    ctx.expect(refused["detail"]["code"] == "skip_out_of_range", f"saltato futuro: {refused!r}")
    undone = _patch(ctx, dinner["id"], {"skipped": False}, tuesday)["slot"]
    ctx.expect(undone["done"] is True, "annullare saltato non lo rende di nuovo fatto")


CHECKS = [
    Check(
        step=4,
        task="T20",
        name="fuori, 2 ospiti con i nomi, avanzi, ripeti una settimana passata (API)",
        run=plan_out_guests_leftovers_and_repeat,
        order=20,
    ),
    Check(
        step=8,
        task="T20",
        name="passa un giorno: il pasto conta come fatto (API)",
        run=a_day_passes,
    ),
    Check(
        step=9,
        task="T20",
        name="pasto saltato: non fatto; rifiutato per un pasto futuro (API)",
        run=skipped_meal,
    ),
]
