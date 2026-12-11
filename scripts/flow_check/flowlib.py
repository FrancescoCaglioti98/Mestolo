"""Framework of ``scripts/flow_check``: steps, checks, HTTP client, fixture server, runner.

Standard library only (it runs on the host against any live instance, also the Docker
container). The acceptance-test steps are those of PIANO.md §6; each task contributes
its checks from its own module in ``flow_steps/`` (see ``flow_steps/__init__.py``).
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import pkgutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any, TextIO

REPO_DIR = Path(__file__).resolve().parents[2]
FIXTURE_PAGES_DIR = REPO_DIR / "backend" / "tests" / "fixtures" / "pages"
BASE_URL_ENV = "MESTOLO_FLOW_BASE_URL"


# --- steps and checks ---------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """A step of the acceptance test. ``tasks`` are the tasks that enable it (PIANO.md §8)."""

    number: int
    title: str
    tasks: tuple[str, ...]


# PIANO.md §6, "Test di accettazione". Step 0 is the preflight (T03): the instance answers
# and serves the SPA. A step with no check is reported as skipped, with the tasks that
# will enable it, never as green.
STEPS: tuple[Step, ...] = (
    Step(0, "Preflight: /api/health e SPA", ("T03",)),
    Step(
        1,
        "Ricetta a mano con sezioni, categoria e tag; ricetta importata da link",
        ("T10", "T11", "T12"),
    ),
    Step(2, "Ricerca per ingrediente e filtri rapidi", ("T10", "T11")),
    Step(3, "Voglie della settimana e ricetta da provare", ("T10", "T23")),
    Step(
        4,
        "Proponimi → cambia → Accetta tutto; fuori, ospiti, avanzi; ripeti una settimana",
        ("T20", "T21", "T25"),
    ),
    Step(5, "Lista della spesa aggiornata da sola", ("T41",)),
    Step(6, '"Controlla prima di uscire": ce l\'ho, da comprare, senza risposta', ("T41",)),
    Step(7, 'Spunta → stima in dispensa; "Ho fatto la spesa"', ("T31", "T41")),
    Step(
        8,
        "Passa un giorno: pasti fatti, dispensa che scala, card in home",
        ("T20", "T31", "T50", "T51"),
    ),
    Step(9, "Un pasto saltato non scala la dispensa", ("T20", "T31")),
    Step(10, "Modalità cottura con porzioni cambiate → card finale", ("T52",)),
    Step(
        11,
        "Scadenza a mano → avviso in home e ingrediente da usare; codice a barre",
        ("T25", "T31", "T32", "T51"),
    ),
    Step(12, "Settimana tipo: tocchi ≤ 15", ("T60",)),
    Step(
        13, '"Invia a Bring!" (client finto); senza rete la lista resta leggibile', ("T41", "T43")
    ),
)


class CheckFailed(Exception):
    """Raised by a check (directly or through ``FlowContext.expect``) when the flow is wrong."""


@dataclass(frozen=True)
class Check:
    """One verification contributed by a task to a step. ``run`` raises on failure."""

    step: int
    task: str
    name: str
    run: Callable[[FlowContext], None]
    order: int = 0


# --- HTTP ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.body)


class FlowContext:
    """What a check receives: an HTTP client on the instance, fixture pages, shared state."""

    def __init__(self, base_url: str, *, timeout: float, fixtures: FixtureServer) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.fixtures = fixtures
        # Values that later steps need (ids created by earlier steps): "recipes.pesto_id", ...
        self.state: dict[str, Any] = {}

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
    ) -> Response:
        """Send a request to ``base_url + path``. HTTP errors are returned, not raised.

        ``body`` sends raw bytes (set the ``Content-Type`` in ``headers``), e.g. a file.
        """
        data = body
        all_headers = {"Accept": "application/json, text/html;q=0.9", **(headers or {})}
        if json_body is not None:
            data = json.dumps(json_body).encode()
            all_headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            self.base_url + path, data=data, method=method, headers=all_headers
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return Response(resp.status, _lower(resp.headers.items()), resp.read())
        except urllib.error.HTTPError as err:
            with err:
                return Response(err.code, _lower(err.headers.items()), err.read())

    def get(self, path: str, **kwargs: Any) -> Response:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, json_body: Any = None, **kwargs: Any) -> Response:
        return self.request("POST", path, json_body=json_body, **kwargs)

    def put(self, path: str, json_body: Any = None, **kwargs: Any) -> Response:
        return self.request("PUT", path, json_body=json_body, **kwargs)

    def patch(self, path: str, json_body: Any = None, **kwargs: Any) -> Response:
        return self.request("PATCH", path, json_body=json_body, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> Response:
        return self.request("DELETE", path, **kwargs)

    def get_json(self, path: str, *, status: int = 200) -> Any:
        """GET ``path``, require ``status`` and a JSON body, return the decoded body."""
        resp = self.get(path)
        self.expect_status(resp, status, f"GET {path}")
        self.expect("application/json" in resp.content_type, f"GET {path}: not JSON")
        return resp.json()

    def fixture_url(self, name: str) -> str:
        """URL of a fixture page as seen **by the instance** (starts the fixture server)."""
        return self.fixtures.url(name)

    @staticmethod
    def expect(condition: object, message: str) -> None:
        if not condition:
            raise CheckFailed(message)

    @staticmethod
    def expect_status(resp: Response, status: int, what: str) -> None:
        if resp.status != status:
            raise CheckFailed(f"{what}: HTTP {resp.status}, atteso {status}: {resp.text[:200]}")


def _lower(items: Any) -> dict[str, str]:
    return {str(k).lower(): str(v) for k, v in items}


# --- fixture pages ------------------------------------------------------------------


class FixtureServer:
    """Static server of ``backend/tests/fixtures/pages``, started on first use.

    ``bind`` is the local address it listens on; ``host`` is the name the instance
    under test uses to reach it (``host.docker.internal`` from a container).
    """

    def __init__(self, *, bind: str, host: str, port: int, root: Path = FIXTURE_PAGES_DIR) -> None:
        self.bind, self.host, self.port, self.root = bind, host, port, root
        self._server: ThreadingHTTPServer | None = None

    def url(self, name: str) -> str:
        if not (self.root / name).is_file():
            raise CheckFailed(f"pagina fixture inesistente: {self.root / name}")
        if self._server is None:
            handler = partial(_QuietHandler, directory=str(self.root))
            self._server = ThreadingHTTPServer((self.bind, self.port), handler)
            threading.Thread(target=self._server.serve_forever, daemon=True).start()
        port = self._server.server_address[1]
        return f"http://{self.host}:{port}/{urllib.parse.quote(name)}"

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass


# --- discovery and run --------------------------------------------------------------


def discover_checks(package: ModuleType) -> list[Check]:
    """Collect ``CHECKS`` from every module of ``package`` (names starting with ``_`` skipped)."""
    checks: list[Check] = []
    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda m: m.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{package.__name__}.{info.name}")
        for check in getattr(module, "CHECKS", ()):
            if not isinstance(check, Check):
                raise TypeError(f"{module.__name__}.CHECKS must contain Check objects")
            if check.step not in {s.number for s in STEPS}:
                raise ValueError(f"{module.__name__}: unknown step {check.step}")
            checks.append(check)
    return checks


@dataclass
class StepResult:
    step: Step
    status: str  # "ok" | "failed" | "skipped" | "not_run"
    lines: list[str] = field(default_factory=list)


LABELS = {"ok": "ok", "failed": "FALLITO", "skipped": "saltato", "not_run": "non eseguito"}


def run_flow(
    ctx: FlowContext, checks: list[Check], *, only: set[int] | None = None
) -> list[StepResult]:
    """Run the steps in order. Without checks a step is skipped (its tasks are not merged yet)."""
    results: list[StepResult] = []
    preflight_failed = False
    for step in STEPS:
        if only is not None and step.number not in only and step.number != 0:
            continue
        own = sorted((c for c in checks if c.step == step.number), key=lambda c: c.order)
        if preflight_failed:
            results.append(StepResult(step, "not_run", ["preflight fallito"]))
            continue
        if not own:
            reason = f"abilitato da {', '.join(step.tasks)}"
            results.append(StepResult(step, "skipped", [reason]))
            continue
        result = StepResult(step, "ok")
        for check in own:
            started = time.monotonic()
            try:
                check.run(ctx)
            except Exception as exc:  # report every failure, never stop at the first crash
                result.status = "failed"
                result.lines.append(f"FALLITO [{check.task}] {check.name}: {_describe(exc)}")
            else:
                elapsed = (time.monotonic() - started) * 1000
                result.lines.append(f"ok      [{check.task}] {check.name} ({elapsed:.0f} ms)")
        missing = [t for t in step.tasks if t not in {c.task for c in own}]
        if missing:
            result.lines.append(f"(nessun controllo ancora da: {', '.join(missing)})")
        results.append(result)
        if step.number == 0 and result.status == "failed":
            preflight_failed = True
    return results


def _describe(exc: BaseException) -> str:
    if isinstance(exc, CheckFailed | AssertionError):
        return str(exc) or type(exc).__name__
    if isinstance(exc, urllib.error.URLError):
        return f"connessione fallita: {exc.reason}"
    return f"{type(exc).__name__}: {exc}"


def report(results: list[StepResult], out: TextIO) -> dict[str, int]:
    counts = {key: 0 for key in LABELS}
    for result in results:
        counts[result.status] += 1
        label = f"[{LABELS[result.status]}]"
        print(f"{label:<15} {result.step.number}. {result.step.title}", file=out)
        for line in result.lines:
            print(f"{'':<18}{line}", file=out)
    print(
        f"\nEsito: {counts['ok']} ok, {counts['failed']} falliti, "
        f"{counts['skipped']} saltati, {counts['not_run']} non eseguiti",
        file=out,
    )
    return counts


def wait_for_health(ctx: FlowContext, seconds: float) -> None:
    """Poll ``/api/health`` for up to ``seconds`` (useful right after ``docker compose up``)."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            if ctx.get("/api/health").status == 200:
                return
        except (urllib.error.URLError, OSError):
            pass
        if time.monotonic() >= deadline:
            return
        time.sleep(1)


@contextmanager
def flow_context(args: argparse.Namespace) -> Iterator[FlowContext]:
    fixtures = FixtureServer(bind=args.fixture_bind, host=args.fixture_host, port=args.fixture_port)
    try:
        yield FlowContext(args.base_url, timeout=args.timeout, fixtures=fixtures)
    finally:
        fixtures.close()


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="flow_check",
        description="Ripercorre via API il test di accettazione (PIANO.md §6) su un'istanza viva.",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get(BASE_URL_ENV),
        help=f"indirizzo dell'istanza (SPA + /api); default: ${BASE_URL_ENV}",
    )
    parser.add_argument("--timeout", type=float, default=15.0, help="timeout di ogni richiesta (s)")
    parser.add_argument(
        "--wait", type=float, default=0.0, help="attende fino a N secondi che /api/health risponda"
    )
    parser.add_argument(
        "--only", type=int, action="append", metavar="N", help="esegue solo il passo N (ripetibile)"
    )
    parser.add_argument(
        "--fixture-host",
        default="127.0.0.1",
        help="nome con cui l'istanza raggiunge le pagine fixture (container: host.docker.internal)",
    )
    parser.add_argument(
        "--fixture-bind",
        default="127.0.0.1",
        help="indirizzo locale su cui ascolta il server delle fixture",
    )
    parser.add_argument(
        "--fixture-port", type=int, default=0, help="porta del server delle fixture (0 = libera)"
    )
    args = parser.parse_args(argv)
    if not args.base_url:
        parser.error(f"serve --base-url o la variabile {BASE_URL_ENV}")
    scheme = urllib.parse.urlsplit(args.base_url).scheme
    if scheme not in {"http", "https"}:
        parser.error(
            f"--base-url deve iniziare con http:// o https:// (ricevuto {args.base_url!r})"
        )
    return args


def main(argv: list[str], package: ModuleType, out: TextIO) -> int:
    """Entry point: 0 if no check failed (skipped steps are fine), 1 otherwise."""
    args = parse_args(argv)
    checks = discover_checks(package)
    print(f"flow_check → {args.base_url}", file=out)
    with flow_context(args) as ctx:
        if args.wait:
            wait_for_health(ctx, args.wait)
        results = run_flow(ctx, checks, only=set(args.only) if args.only else None)
    counts = report(results, out)
    return 1 if counts["failed"] or counts["not_run"] else 0
