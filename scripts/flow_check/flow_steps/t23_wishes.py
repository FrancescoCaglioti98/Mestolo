"""Step 3 (T23, API): wishes of the week (a tag and a word) and a recipe to try.

- The wishes of ``FLOW_WEEK`` (the far week of ``t20_plan``, 2090): the tag "forno" of
  the tart of step 1, a free word, an ingredient to use chosen from the catalog; the
  risotto of step 2 is "da provare".
- An ingredient to use **from the pantry**: a text product of these checks with an
  expiry date typed by hand appears among the automatic ingredients with the client's
  ``today`` and disappears once it has expired (nothing stored).

Repeatable: the PUT replaces the wishes of the week; the pantry events are dated in
2090 (the owner's pantry of today never sees them, ``t31_pantry``).
"""

import datetime as dt
from typing import Any

from flowlib import Check, CheckFailed, FlowContext

from flow_steps.t20_plan import FLOW_WEEK

TAG = "forno"
WORD = "torta salata"
PANTRY_LABEL = "Flow T23 stracchino"
EXPIRES = FLOW_WEEK + dt.timedelta(days=3)


def _wishes(ctx: FlowContext, today: dt.date) -> dict[str, Any]:
    data: dict[str, Any] = ctx.get_json(f"/api/wishes?today={today}&week={FLOW_WEEK}")
    return data


def _pantry_keys(data: dict[str, Any]) -> list[str]:
    return [item["key"] for item in data["from_pantry"]]


def wishes_and_a_recipe_to_try(ctx: FlowContext) -> None:
    risotto = ctx.state.get("recipes.risotto_id")
    if not isinstance(risotto, int):
        raise CheckFailed("manca il risotto del passo 2 (T10)")
    tags = ctx.get_json("/api/recipes/tags")["items"]
    ctx.expect(TAG in tags, f"il tag '{TAG}' non è tra i tag del ricettario")

    body = {"tags": [TAG], "words": [WORD], "ingredients": [{"ingredient_id": "zucchini"}]}
    resp = ctx.put(f"/api/wishes?today={FLOW_WEEK}&week={FLOW_WEEK}", body)
    ctx.expect_status(resp, 200, "PUT /api/wishes")
    saved = _wishes(ctx, FLOW_WEEK)
    chosen = [(i["key"], i["name_it"]) for i in saved["ingredients"]]
    ctx.expect(
        (saved["tags"], saved["words"], chosen) == ([TAG], [WORD], [("zucchini", "zucchina")]),
        f"voglie salvate: {saved!r}",
    )

    recipe = ctx.get_json(f"/api/recipes/{risotto}?today={FLOW_WEEK}")
    ctx.expect(recipe["to_try"] is True, "il risotto non è da provare")


def ingredient_to_use_from_the_pantry(ctx: FlowContext) -> None:
    body = {"label": PANTRY_LABEL, "expires_on": EXPIRES.isoformat()}
    resp = ctx.post(f"/api/pantry/products?today={FLOW_WEEK}", body)
    ctx.expect_status(resp, 201, "aggiungi in dispensa con scadenza")
    key = resp.json()["item_key"]

    found = [i for i in _wishes(ctx, FLOW_WEEK)["from_pantry"] if i["key"] == key]
    ctx.expect(
        [(i["reason"], i["until"]) for i in found] == [("expiring_soon", EXPIRES.isoformat())],
        f"ingredienti da usare dalla dispensa: {found!r}",
    )
    after = EXPIRES + dt.timedelta(days=1)
    ctx.expect(key not in _pantry_keys(_wishes(ctx, after)), "scaduto ma ancora da usare")
    ctx.expect(key in _pantry_keys(_wishes(ctx, FLOW_WEEK)), "non è ricalcolato dal giorno")


CHECKS = [
    Check(
        step=3,
        task="T23",
        name="voglie della settimana (un tag e una parola) e ricetta da provare (API)",
        run=wishes_and_a_recipe_to_try,
        order=10,
    ),
    Check(
        step=3,
        task="T23",
        name="prodotto in scadenza tra gli ingredienti da usare, secondo il giorno (API)",
        run=ingredient_to_use_from_the_pantry,
        order=20,
    ),
]
