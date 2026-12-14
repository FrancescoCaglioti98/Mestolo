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
    "/flow-check/deep-link": (200, "text/html; charset=utf-8", INDEX_HTML),
}
LAST_STEP = 13  # PIANO.md §6: 13 steps, plus the preflight (step 0)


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
    assert re.search(r"^\[ok\]\s+0\. Preflight", output, re.M), output
    for step in range(1, LAST_STEP + 1):
        assert re.search(rf"^\[saltato\]\s+{step}\. ", output, re.M), output
    # Steps without checks are skipped with the tasks that enable them, never green.
    assert "abilitato da T10, T11, T12" in output
    assert "abilitato da T60" in output
    assert f"Esito: 1 ok, 0 falliti, {LAST_STEP} saltati, 0 non eseguiti" in output


def test_missing_spa_fails_and_stops_the_flow(
    stub_server: Callable[[Routes], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _preflight_only(monkeypatch)
    routes = {"/api/health": GOOD_ROUTES["/api/health"]}  # API only, no SPA
    code, output = _run("--base-url", stub_server(routes))
    assert code == 1
    assert "[FALLITO]" in output
    assert "GET / → SPA (index.html)" in output
    assert output.count("[non eseguito]") == LAST_STEP
    assert "[saltato]" not in output


def test_api_paths_answering_with_the_spa_fail(stub_server: Callable[[Routes], str]) -> None:
    routes = {**GOOD_ROUTES, "/api/flow-check-does-not-exist": GOOD_ROUTES["/"]}
    code, output = _run("--base-url", stub_server(routes))
    assert code == 1
    assert "FALLITO [T03] /api sconosciuto → 404 JSON" in output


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
        flowlib.Check(step=0, task="T03", name="pre", run=passing),
        flowlib.Check(step=8, task="T20", name="pasti fatti", run=passing, order=1),
        flowlib.Check(step=8, task="T31", name="dispensa", run=failing, order=2),
        flowlib.Check(step=8, task="T31", name="crash", run=crashing, order=3),
    ]
    results = {r.step.number: r for r in flowlib.run_flow(_context(), checks)}
    assert results[0].status == "ok"
    assert results[8].status == "failed"
    assert any("x should be 2" in line for line in results[8].lines)
    assert any("KeyError" in line for line in results[8].lines)  # later checks still ran
    assert "(nessun controllo ancora da: T50, T51)" in results[8].lines
    assert results[7].status == "skipped"
    assert results[7].lines == ["abilitato da T31, T41"]


def test_only_runs_the_preflight_and_the_chosen_steps() -> None:
    checks = [flowlib.Check(step=0, task="T03", name="pre", run=lambda _ctx: None)]
    results = flowlib.run_flow(_context(), checks, only={3})
    assert [r.step.number for r in results] == [0, 3]


def test_every_step_of_the_plan_is_listed() -> None:
    assert [s.number for s in flowlib.STEPS] == list(range(LAST_STEP + 1))
    # Every step names the tasks that enable it, and they are tasks of PIANO.md §8.
    assert all(s.tasks and all(re.fullmatch(r"T\d\d", t) for t in s.tasks) for s in flowlib.STEPS)


def test_discovered_checks_belong_to_known_steps() -> None:
    checks = flowlib.discover_checks(flow_steps)
    assert {c.step for c in checks} >= {0}
    # Plan tasks (T..) and fixes (FIX-..), PIANO.md §8 and CLAUDE.md.
    assert all(re.fullmatch(r"T\d\d|FIX-\d+", c.task) for c in checks), checks
    tasks = {step.number: step.tasks for step in flowlib.STEPS}
    assert all(c.task in tasks[c.step] or c.task.startswith("FIX-") for c in checks), checks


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
def live_backend(data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The real FastAPI app (startup hooks included) served by uvicorn on a free port, with
    a compiled SPA in ``MESTOLO_STATIC_DIR`` (as in the image and in the E2E server)."""
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text(INDEX_HTML)
    monkeypatch.setenv("MESTOLO_STATIC_DIR", str(static))
    # The import from a link (T12) reads the fixture server of flow_check on 127.0.0.1.
    monkeypatch.setenv("MESTOLO_IMPORT_ALLOWED_HOSTS", "127.0.0.1")
    # The barcode (T32) never asks the real Open Food Facts: nothing listens here.
    monkeypatch.setenv("MESTOLO_OFF_BASE_URL", "http://127.0.0.1:9/off")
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
        # Step 0 (T03): health, SPA at / and on a deep link, unknown /api → JSON 404.
        assert re.search(r"^\[ok\]\s+0\. Preflight", output, re.M), output
        assert output.count("ok      [T03]") == 4, output
        # Steps 1-2 (T10, API): recipe with sections, search by ingredient, quick filters.
        assert re.search(r"^\[ok\]\s+1\. ", output, re.M), output
        assert re.search(r"^\[ok\]\s+2\. ", output, re.M), output
        assert output.count("ok      [T10]") == 2, output
        # Step 1 (T12, API): a recipe imported from the GialloZafferano fixture page.
        assert output.count("ok      [T12]") == 1, output
        # Steps 4, 8, 9 (T20, API): out, guests, leftovers, repeat a week; done; skipped.
        for step in (4, 8, 9):
            assert re.search(rf"^\[ok\]\s+{step}\. ", output, re.M), output
        assert output.count("ok      [T20]") == 3, output
        # Steps 8, 9, 11 (T31, API): the pantry scales, a skipped meal restores it, expiry.
        assert re.search(r"^\[ok\]\s+11\. ", output, re.M), output
        assert output.count("ok      [T31]") == 3, output
        # Step 11 (T32, API): a code named by hand stays associated with its product.
        assert output.count("ok      [T32]") == 1, output
        # Step 8 (T50, API): 👍 and a fresh product finished from the card; an ignored card.
        assert output.count("ok      [T50]") == 2, output
        # Step 3 (T23, API): wishes of the week, a recipe to try, an ingredient to use.
        assert re.search(r"^\[ok\]\s+3\. ", output, re.M), output
        assert output.count("ok      [T23]") == 2, output
        # Steps 5, 6, 7 (T41, API): the list follows the plan, "Controlla", tick and bulk.
        for step in (5, 6, 7):
            assert re.search(rf"^\[ok\]\s+{step}\. ", output, re.M), output
        assert output.count("ok      [T41]") == 3, output
        # Steps 4, 11 (T25, API): Proponimi → cambia → Scarta → Accetta tutto; an expiring
        # product of the pantry is an ingredient to use in the proposals.
        assert output.count("ok      [T25]") == 2, output
        # Step 10 (T52, API): a meal cooked with more servings → final card; off-plan use.
        assert re.search(r"^\[ok\]\s+10\. ", output, re.M), output
        assert output.count("ok      [T52]") == 2, output
        # Step 13 (T43, API): without credentials there is no Bring! and the list stays.
        assert re.search(r"^\[ok\]\s+13\. ", output, re.M), output
        assert output.count("ok      [T43]") == 1, output
        # Step 11 (T51, API): an expiry typed by hand is a notice on the home.
        assert output.count("ok      [T51]") == 1, output
        # Step 12 (T60, API): the typical week of §5.3, within the budget of 15 actions.
        assert re.search(r"^\[ok\]\s+12\. ", output, re.M), output
        assert output.count("ok      [T60]") == 1, output
        # Every step of the acceptance test is enabled: none is skipped any more.
        assert "[saltato]" not in output, output


@pytest.fixture
def fake_bring_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    """The instance has (fake) Bring! credentials and the fake client; flow_check knows it."""
    monkeypatch.setenv("BRING_EMAIL", "flow@example.invalid")
    monkeypatch.setenv("BRING_PASSWORD", "flow-fake-password")
    monkeypatch.setenv("MESTOLO_BRING_CLIENT", "fake")
    monkeypatch.setenv("MESTOLO_FLOW_BRING_FAKE", "1")


def test_step_13_sends_to_the_fake_bring_account(
    fake_bring_instance: None, live_backend: str
) -> None:
    """With the fake Bring! client the items reach "Casa" and "Non risponde" fails (twice)."""
    from app.services.bring_fake import FAKE_HOME, FakeBringClient

    FakeBringClient.received.clear()
    for run in (1, 2):
        code, output = _run("--base-url", live_backend, "--only", "13")
        assert code == 0, output
        assert re.search(r"^\[ok\]\s+13\. ", output, re.M), output
        names = [item.name for item in FakeBringClient.received[FAKE_HOME.id]]
        assert names.count("Flow T43 detersivo") == run, names


def test_step_13_never_calls_bring_without_the_fake_flag(
    fake_bring_instance: None, live_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Credentials but no ``MESTOLO_FLOW_BRING_FAKE`` (maybe a real account): nothing is sent."""
    from app.services.bring_fake import FakeBringClient

    monkeypatch.delenv("MESTOLO_FLOW_BRING_FAKE")
    FakeBringClient.received.clear()
    code, output = _run("--base-url", live_backend, "--only", "13")
    assert code == 0, output
    assert re.search(r"^\[ok\]\s+13\. ", output, re.M), output
    assert FakeBringClient.received == {}
