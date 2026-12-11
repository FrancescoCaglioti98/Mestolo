"""Steps 1 and 2 (T10, API): a recipe written by hand with sections, category and tags;
search by ingredient ("zucchine") and the quick filters (favorite, to try, quick).

The recipes of this module carry the tag ``FLOW_TAG``: the recipes left by an earlier
run (and only those) are deleted first, so the checks are repeatable on any instance.
The ids are kept in ``ctx.state`` (``recipes.tart_id``, ``recipes.salad_id``,
``recipes.risotto_id``) for the later steps.
"""

import datetime as dt
import urllib.parse
from typing import Any

from flowlib import Check, FlowContext

FLOW_TAG = "flowcheck-t10"
TART = "Flow T10 torta salata"
SALAD = "Flow T10 insalata estiva"
RISOTTO = "Flow T10 risotto lento"

TART_INGREDIENTS = (
    "## Per la base\n"
    "300 g di farina\n"
    "100 ml di acqua\n"
    "Per il ripieno:\n"
    "2 zucchine\n"
    "3 uova\n"
    "sale q.b."
)
TART_STEPS = "Base:\nImpastate farina e acqua.\nRipieno:\nTagliate le zucchine.\nInfornate."


def _today() -> str:
    """The client's local date: flow_check is the client (never the server's date)."""
    return dt.date.today().isoformat()  # noqa: DTZ011 - the client's local date, on purpose


def _query(**params: Any) -> str:
    return urllib.parse.urlencode({"today": _today(), **params})


def _list(ctx: FlowContext, **params: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = ctx.get_json(f"/api/recipes?{_query(**params)}")["items"]
    return items


def _remove_previous_runs(ctx: FlowContext) -> None:
    for item in _list(ctx, q=FLOW_TAG):
        if FLOW_TAG in item["tags"]:
            resp = ctx.delete(f"/api/recipes/{item['id']}?{_query()}")
            ctx.expect_status(resp, 204, "DELETE /api/recipes/{id}")


def _create(ctx: FlowContext, body: dict[str, Any]) -> dict[str, Any]:
    resp = ctx.post(f"/api/recipes?{_query()}", body)
    ctx.expect_status(resp, 201, "POST /api/recipes")
    created: dict[str, Any] = resp.json()
    return created


def recipe_with_sections(ctx: FlowContext) -> None:
    _remove_previous_runs(ctx)
    tart = _create(
        ctx,
        {
            "title": TART,
            "category": "single_course",
            "tags": [FLOW_TAG, "Forno", "verdure"],
            "servings": 4,
            "prep_min": 20,
            "cook_min": 40,
            "ingredients_text": TART_INGREDIENTS,
            "steps_text": TART_STEPS,
        },
    )
    ctx.state["recipes.tart_id"] = tart["id"]
    ctx.expect(tart["category"] == "single_course", f"categoria: {tart['category']!r}")
    ctx.expect(tart["tags"] == [FLOW_TAG, "forno", "verdure"], f"tag: {tart['tags']!r}")
    groups = [(line["group"], line["raw_text"]) for line in tart["ingredients"]]
    ctx.expect(
        groups[0] == ("Per la base", "300 g di farina")
        and groups[2] == ("Per il ripieno", "2 zucchine"),
        f"sezioni degli ingredienti: {groups!r}",
    )
    zucchine = tart["ingredients"][2]
    ctx.expect(zucchine["ingredient_id"] == "zucchini", f"2 zucchine → {zucchine['ingredient_id']}")
    steps = [(s["group"], s["text"]) for s in tart["steps"]]
    ctx.expect(
        [g for g, _ in steps] == ["Base", "Ripieno", "Ripieno"], f"sezioni dei passaggi: {steps!r}"
    )

    read = ctx.get_json(f"/api/recipes/{tart['id']}?{_query(servings=2)}")
    ctx.expect(read["ingredients_text"] == tart["ingredients_text"], "testo dell'editor diverso")
    flour = read["ingredients"][0]
    ctx.expect(
        read["shown_servings"] == 2 and flour["scaled"] and flour["display"]["amount"] == 150,
        f"porzioni 4 → 2: {flour['display']!r}",
    )
    tags = ctx.get_json("/api/recipes/tags")["items"]
    ctx.expect(FLOW_TAG in tags and "forno" in tags, "i tag non sono tra i suggerimenti")


def search_and_quick_filters(ctx: FlowContext) -> None:
    tart_id = ctx.state.get("recipes.tart_id")
    ctx.expect(tart_id is not None, "manca la ricetta del passo 1")
    salad = _create(
        ctx,
        {
            "title": SALAD,
            "category": "side_dish",
            "tags": [FLOW_TAG],
            "servings": 2,
            "prep_min": 15,
            "ingredients_text": "200 g di zucchinette\n1 cetriolo\nolio q.b.",
        },
    )
    risotto = _create(
        ctx,
        {
            "title": RISOTTO,
            "category": "first_course",
            "tags": [FLOW_TAG],
            "servings": 2,
            "prep_min": 10,
            "cook_min": 35,
            "ingredients_text": "320 g di riso\n1 l di brodo vegetale",
        },
    )
    ctx.state["recipes.salad_id"] = salad["id"]
    ctx.state["recipes.risotto_id"] = risotto["id"]

    def flow_titles(**params: Any) -> set[str]:
        return {i["title"] for i in _list(ctx, **params) if FLOW_TAG in i["tags"]}

    # "zucchine": the mapped line of the tart and the unrecognized "zucchinette".
    found = flow_titles(q="zucchine")
    ctx.expect(found == {TART, SALAD}, f"ricerca 'zucchine': {sorted(found)!r}")

    for body, key in (({"is_favorite": True}, "favorite"), ({"to_try": True}, "to_try")):
        target = tart_id if key == "favorite" else risotto["id"]
        resp = ctx.patch(f"/api/recipes/{target}?{_query()}", body)
        ctx.expect_status(resp, 200, "PATCH /api/recipes/{id}")
    ctx.expect(flow_titles(favorite="true") == {TART}, "filtro preferite")
    ctx.expect(flow_titles(to_try="true") == {RISOTTO}, "filtro da provare")
    ctx.expect(flow_titles(quick="true") == {SALAD}, "filtro veloci (≤ 30 minuti)")
    ctx.expect(flow_titles(category="first_course") == {RISOTTO}, "filtro categoria")


CHECKS = [
    Check(
        step=1,
        task="T10",
        name="ricetta a mano con sezioni, categoria, tag e porzioni (API)",
        run=recipe_with_sections,
        order=10,
    ),
    Check(
        step=2,
        task="T10",
        name="ricerca 'zucchine' (riconosciuta e nel testo) e filtri rapidi (API)",
        run=search_and_quick_filters,
        order=10,
    ),
]
