"""``scripts/flow_check``: steps, skipped steps, failures, fixture server, real backend.

The live servers here listen on ports chosen by the OS (port 0) on 127.0.0.1: no port
is hardcoded and nothing leaves the machine.
"""

import io
import json
import re
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import flow_steps
import flowlib
import pytest
import uvicorn

from app.config import get_settings
from app.main import create_app

INDEX_HTML = '<!doctype html><html><body><div id="root"></div></body></html>'
Routes = dict[str, tuple[int, str, str]]  # path -> (status, content type, body)

GOOD_ROUTES: Routes = {
    "/api/health": (200, "application/json", '{"status": "ok"}'),
    "/": (200, "text/html; charset=utf-8", INDEX_HTML),
    "/recipes/1": (200, "text/html; charset=utf-8", INDEX_HTML),
    # T40: an instance with AI configured (no "Prova connessione" call is needed then).
    "/api/ai/status": (
        200,
        "application/json",
        json.dumps(
            {
                "available": True,
                "provider": "ollama",
                "text": {"available": True},
                "vision": {"available": False},
                "environment": {"anthropic_key_set": False, "openai_compat_key_set": False},
                "problems": [],
            }
        ),
    ),
}


def _handler(routes: Routes) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            status, ctype, body = routes.get(
                self.path, (404, "application/json", json.dumps({"detail": "Not Found"}))
            )
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            pass

    return Handler


@pytest.fixture
def stub_server() -> Iterator[Callable[[Routes], str]]:
    """Start a fake instance answering ``routes``; return its base URL."""
    servers: list[ThreadingHTTPServer] = []

    def start(routes: Routes) -> str:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(routes))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    code = flowlib.main(list(argv), flow_steps, out)
    return code, out.getvalue()


def _preflight_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep only the checks of step 0: the stub instances below answer only the preflight."""
    discover = flowlib.discover_checks
    monkeypatch.setattr(
        flowlib, "discover_checks", lambda package: [c for c in discover(package) if c.step == 0]
    )


def test_green_against_a_good_instance(
    stub_server: Callable[[Routes], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _preflight_only(monkeypatch)
    code, output = _run("--base-url", stub_server(GOOD_ROUTES))
    assert code == 0, output
    assert "[ok]" in output and "0. Preflight" in output
    for step in range(1, 11):
        assert f"{step}. " in output
    # Steps without checks are skipped with the reason, never reported as green.
    assert output.count("[saltato]") == 10
    assert "task non ancora mergiato: T12" in output
    assert "Esito: 1 ok, 0 falliti, 10 saltati, 0 non eseguiti" in output


def test_missing_spa_fails_and_stops_the_flow(
    stub_server: Callable[[Routes], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _preflight_only(monkeypatch)
    routes = {"/api/health": GOOD_ROUTES["/api/health"]}  # API only, no SPA
    code, output = _run("--base-url", stub_server(routes))
    assert code == 1
    assert "[FALLITO]" in output
    assert "GET / → SPA (index.html)" in output
    assert output.count("[non eseguito]") == 10
    assert "[saltato]" not in output


def test_api_paths_answering_with_the_spa_fail(stub_server: Callable[[Routes], str]) -> None:
    routes = {**GOOD_ROUTES, "/api/flow-check-does-not-exist": GOOD_ROUTES["/"]}
    code, output = _run("--base-url", stub_server(routes))
    assert code == 1
    assert "FALLITO [T07] /api sconosciuto → 404 JSON" in output


def test_unreachable_instance_fails(stub_server: Callable[[Routes], str]) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler({}))
    port = server.server_address[1]
    server.server_close()  # nothing listens on this port any more
    code, output = _run("--base-url", f"http://127.0.0.1:{port}", "--timeout", "2")
    assert code == 1
    assert "connessione fallita" in output


def test_base_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(flowlib.BASE_URL_ENV, raising=False)
    with pytest.raises(SystemExit) as exc:
        flowlib.parse_args([])
    assert exc.value.code == 2
    with pytest.raises(SystemExit):
        flowlib.parse_args(["--base-url", "127.0.0.1:1234"])  # scheme missing


def test_base_url_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(flowlib.BASE_URL_ENV, "http://instance.invalid:1")
    assert flowlib.parse_args([]).base_url == "http://instance.invalid:1"


def _context(base_url: str = "http://unused.invalid") -> flowlib.FlowContext:
    fixtures = flowlib.FixtureServer(bind="127.0.0.1", host="127.0.0.1", port=0)
    return flowlib.FlowContext(base_url, timeout=5, fixtures=fixtures)


def test_steps_report_failures_and_missing_tasks() -> None:
    def passing(ctx: flowlib.FlowContext) -> None:
        ctx.state["x"] = 1

    def failing(ctx: flowlib.FlowContext) -> None:
        ctx.expect(ctx.state.get("x") == 2, "x should be 2")

    def crashing(_ctx: flowlib.FlowContext) -> None:
        raise KeyError("id")

    checks = [
        flowlib.Check(step=0, task="T07", name="pre", run=passing),
        flowlib.Check(step=6, task="T24", name="spesa", run=passing, order=1),
        flowlib.Check(step=6, task="T27", name="reparti", run=failing, order=2),
        flowlib.Check(step=6, task="T27", name="crash", run=crashing, order=3),
    ]
    results = {r.step.number: r for r in flowlib.run_flow(_context(), checks)}
    assert results[0].status == "ok"
    assert results[6].status == "failed"
    assert any("x should be 2" in line for line in results[6].lines)
    assert any("KeyError" in line for line in results[6].lines)  # later checks still ran
    assert "(nessun controllo ancora da: T28)" in results[6].lines
    assert results[5].status == "skipped"


def test_only_runs_the_preflight_and_the_chosen_steps() -> None:
    checks = [flowlib.Check(step=0, task="T07", name="pre", run=lambda _ctx: None)]
    results = flowlib.run_flow(_context(), checks, only={3})
    assert [r.step.number for r in results] == [0, 3]


def test_every_step_of_the_plan_is_listed() -> None:
    assert [s.number for s in flowlib.STEPS] == list(range(11))
    assert all(s.tasks for s in flowlib.STEPS)


def test_discovered_checks_belong_to_known_steps() -> None:
    checks = flowlib.discover_checks(flow_steps)
    assert {c.step for c in checks} >= {0}
    # Plan tasks (T..), owner-decision tasks (P..) and fixes (FIX-..), PIANO §8 and CLAUDE.md.
    assert all(re.fullmatch(r"T\d+b?|P\d+|FIX-\d+", c.task) for c in checks), checks
    tasks = {step.number: step.tasks for step in flowlib.STEPS}
    assert all(c.task in tasks[c.step] for c in checks)


def test_fixture_server_serves_the_pages() -> None:
    ctx = _context()
    try:
        url = ctx.fixture_url("example-recipe.html")
        assert url.startswith("http://127.0.0.1:")
        with urllib.request.urlopen(url, timeout=5) as resp:
            body = resp.read().decode()
        assert resp.status == 200
        assert '"@type": "Recipe"' in body
        with pytest.raises(flowlib.CheckFailed):
            ctx.fixture_url("does-not-exist.html")
    finally:
        ctx.fixtures.close()


def test_fixture_url_uses_the_host_seen_by_the_instance() -> None:
    fixtures = flowlib.FixtureServer(bind="127.0.0.1", host="host.docker.internal", port=0)
    try:
        assert fixtures.url("example-recipe.html").startswith("http://host.docker.internal:")
    finally:
        fixtures.close()


@pytest.fixture
def live_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The real FastAPI app with a compiled-SPA folder, served by uvicorn on a free port.

    The real startup hooks run (migrations, catalog, owner profile "Io"): the AI status
    of T40 reads the saved settings and the checks of T12 need the people.
    """
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text(INDEX_HTML)
    monkeypatch.setenv("MESTOLO_STATIC_DIR", str(static))
    monkeypatch.setenv("MESTOLO_DATA_DIR", str(tmp_path / "data"))
    # The fixture server of flow_check is on 127.0.0.1 (T14 imports its pages).
    monkeypatch.setenv("MESTOLO_IMPORT_ALLOWED_HOSTS", "127.0.0.1")
    get_settings.cache_clear()
    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start"
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_green_against_the_real_backend(live_backend: str) -> None:
    """Every check of the merged tasks passes against the real backend (and again: idempotent)."""
    for _ in range(2):
        code, output = _run("--base-url", live_backend)
        assert code == 0, output
        assert ", 0 falliti, " in output and ", 0 non eseguiti" in output, output
        assert "[saltato]" in output  # steps of tasks not merged yet
        # Step 1 (T12): own profile + guest.
        assert re.search(r"^\[ok\]\s+1\. Profilo con allergia e dieta", output, re.M), output
        assert "task non ancora mergiato: T12" not in output
        # Steps 2 and 3 (T10): recipe with sections; compatible / blocked / unknown.
        assert re.search(r"^\[ok\]\s+2\. Ricetta a mano con sezioni", output, re.M), output
        assert re.search(r"^\[ok\]\s+3\. Compatibile / bloccata", output, re.M), output
        assert output.count("ok      [T10]") == 3, output
        # Step 4 (T20): week with a free meal, a dinner with the guest, safety rules.
        assert re.search(r"^\[ok\]\s+4\. Settimana", output, re.M), output
        # FIX-3: resending the recipe of a flagged slot goes through the engine (6th check).
        assert output.count("ok      [T20]") == 6, output
        # Step 4 (P03, D9): breakfast as a third meal, any recipe by hand, engine checked.
        assert output.count("ok      [P03]") == 1, output
        # Step 5 (T23b): fill from the client's today on, never incompatible; regenerate.
        assert re.search(r"^\[ok\]\s+5\. Generatore", output, re.M), output
        assert output.count("ok      [T23b]") == 2, output
        # Steps 2 and 3 (T13): recipe pages as deep links, preview and list for "Chi mangia?".
        assert output.count("ok      [T13]") == 3, output
        # Step 2 (T14): recipe imported from a fixture page; page without a recipe.
        assert output.count("ok      [T14]") == 2, output
        # Step 3 (T15): mapping in one tap, D29 refusal, the two questions (cleaned up),
        # D29 refusal with punctuation (FIX-5).
        assert output.count("ok      [T15]") == 4, output
        # Step 6 (T24): shopping list in purchase units; checks survive the regeneration.
        assert re.search(r"^\[ok\]\s+6\. Lista della spesa", output, re.M), output
        assert output.count("ok      [T24]") == 3, output
        assert output.count("ok      [T28]") == 1, output
        assert "(nessun controllo ancora da: T27)" in output, output
        # Step 10 (T71): backup of everything the previous steps created, then re-import.
        assert re.search(r"^\[ok\]\s+10\. Backup", output, re.M), output
        assert output.count("ok      [T71]") == 2, output
        # Step 4 (T21): plan page as a deep link, picker call, same recipe sent again.
        assert output.count("ok      [T21]") == 3, output
        # Step 4 (T22): leftover meal, "Usa avanzi" (D28), origin changed (D13), previous week.
        assert output.count("ok      [T22]") == 3, output
        # Step 7 (T30): "L'ho cucinata" on the plan and the recipe page, D6 (b) on leftovers.
        assert re.search(r"^\[ok\]\s+7\. \"L'ho cucinata\"", output, re.M), output
        assert output.count("ok      [T30]") == 3, output
        assert "(nessun controllo ancora da: T31)" in output, output
