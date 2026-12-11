"""Step 1 (T12, API): a recipe imported from a link (the hand-written GialloZafferano
fixture page served by the fixture server), saved like the editor does, with the
downloaded image; importing the same page again signals the duplicate.

The saved recipe carries the tag ``FLOW_TAG``: the recipes left by an earlier run (and
only those) are deleted first, so the check is repeatable on any instance. The instance
must be allowed to read the fixture server (``MESTOLO_IMPORT_ALLOWED_HOSTS``: set by
``make dev``, the E2E server and the CI container).
"""

import datetime as dt
import urllib.parse
from typing import Any

from flowlib import Check, FlowContext

FLOW_TAG = "flowcheck-t12"
PAGE = "import-gz-lasagne.html"
TITLE = "Lasagne alla bolognese"


def _query(**params: Any) -> str:
    today = dt.date.today().isoformat()  # noqa: DTZ011 - the client's local date, on purpose
    return urllib.parse.urlencode({"today": today, **params})


def _remove_previous_runs(ctx: FlowContext) -> None:
    items = ctx.get_json(f"/api/recipes?{_query(q=FLOW_TAG)}")["items"]
    for item in items:
        if FLOW_TAG in item["tags"]:
            resp = ctx.delete(f"/api/recipes/{item['id']}?{_query()}")
            ctx.expect_status(resp, 204, "DELETE /api/recipes/{id}")


def _import(ctx: FlowContext, url: str) -> dict[str, Any]:
    resp = ctx.post("/api/recipes/import", {"url": url})
    ctx.expect_status(resp, 200, "POST /api/recipes/import")
    draft: dict[str, Any] = resp.json()
    return draft


def recipe_from_link(ctx: FlowContext) -> None:
    _remove_previous_runs(ctx)
    url = ctx.fixture_url(PAGE)
    draft = _import(ctx, url)
    ctx.expect(draft["title"] == TITLE, f"titolo: {draft['title']!r}")
    ctx.expect(draft["servings"] == 8, f"porzioni: {draft['servings']!r}")
    ctx.expect(draft["duplicates"] == [], f"doppioni: {draft['duplicates']!r}")
    ctx.expect(
        draft["ingredients_text"].startswith("## Per il ragù\n"),
        f"sezioni degli ingredienti: {draft['ingredients_text'][:60]!r}",
    )
    ctx.expect(
        "la cipolla, il sedano e la carota." in draft["steps_text"],
        "numeri delle foto rimasti nei passaggi",
    )
    ctx.expect(draft["image_token"] is not None, "immagine non scaricata")

    resp = ctx.post(
        f"/api/recipes?{_query()}",
        {
            "title": draft["title"],
            "category": "first_course",
            "tags": [*draft["tags"], FLOW_TAG],
            "servings": draft["servings"],
            "prep_min": draft["prep_min"],
            "cook_min": draft["cook_min"],
            "source_url": draft["source_url"],
            "language": draft["language"],
            "ingredients_text": draft["ingredients_text"],
            "steps_text": draft["steps_text"],
        },
    )
    ctx.expect_status(resp, 201, "POST /api/recipes")
    saved: dict[str, Any] = resp.json()
    groups = {line["group"] for line in saved["ingredients"]}
    ctx.expect(
        groups == {"Per il ragù", "Per la besciamella", "Per la composizione"},
        f"sezioni salvate: {sorted(groups)!r}",
    )
    resp = ctx.put(f"/api/recipes/{saved['id']}/photo/import", {"token": draft["image_token"]})
    ctx.expect_status(resp, 200, "PUT /api/recipes/{id}/photo/import")
    photo = ctx.get(resp.json()["photo_url"])
    ctx.expect_status(photo, 200, "GET foto importata")
    ctx.expect(photo.content_type == "image/webp", f"foto: {photo.content_type!r}")

    again = _import(ctx, url)
    ctx.expect(
        again["duplicates"] == [{"id": saved["id"], "title": TITLE}],
        f"doppione non segnalato: {again['duplicates']!r}",
    )


CHECKS = [
    Check(
        step=1,
        task="T12",
        name="ricetta importata da link: sezioni, foto, doppione segnalato (API)",
        run=recipe_from_link,
        order=20,
    ),
]
