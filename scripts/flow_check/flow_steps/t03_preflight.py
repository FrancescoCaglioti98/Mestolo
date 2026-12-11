"""Step 0 (T03): the instance answers on /api/health and serves the SPA."""

from flowlib import Check, CheckFailed, FlowContext

SPA_MARKER = '<div id="root">'


def health(ctx: FlowContext) -> None:
    body = ctx.get_json("/api/health")
    ctx.expect(body == {"status": "ok"}, f"/api/health: risposta inattesa {body!r}")


def _expect_spa(ctx: FlowContext, path: str) -> None:
    resp = ctx.get(path, headers={"Accept": "text/html"})
    ctx.expect_status(resp, 200, f"GET {path}")
    ctx.expect("text/html" in resp.content_type, f"GET {path}: non è HTML ({resp.content_type})")
    if SPA_MARKER not in resp.text:
        raise CheckFailed(f"GET {path}: l'HTML non contiene {SPA_MARKER}")


def spa_root(ctx: FlowContext) -> None:
    _expect_spa(ctx, "/")


def spa_deep_link(ctx: FlowContext) -> None:
    _expect_spa(ctx, "/flow-check/deep-link")


def unknown_api_is_json_404(ctx: FlowContext) -> None:
    resp = ctx.get("/api/flow-check-does-not-exist")
    ctx.expect_status(resp, 404, "GET /api/flow-check-does-not-exist")
    ctx.expect(
        "application/json" in resp.content_type and resp.json() == {"detail": "Not Found"},
        f"un percorso /api sconosciuto deve dare 404 JSON, non {resp.content_type}",
    )


CHECKS = [
    Check(step=0, task="T03", name="GET /api/health → {status: ok}", run=health, order=1),
    Check(step=0, task="T03", name="GET / → SPA (index.html)", run=spa_root, order=2),
    Check(step=0, task="T03", name="deep link → SPA", run=spa_deep_link, order=3),
    Check(
        step=0, task="T03", name="/api sconosciuto → 404 JSON", run=unknown_api_is_json_404, order=4
    ),
]
