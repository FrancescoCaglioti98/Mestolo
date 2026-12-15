#!/usr/bin/env python3
"""Dedicated server for the Playwright E2E tests (started by ``frontend/playwright.config.ts``).

Standard library only. It:

1. builds the SPA (``npm run build`` → ``frontend/dist``), unless ``--no-build``;
2. wipes and recreates the data folder, so every run starts from an empty database
   (``MESTOLO_E2E_DATA_DIR``, default ``.cache/e2e/data`` in the repository, ignored by git);
3. runs the backend (uvicorn) on ``127.0.0.1:$MESTOLO_E2E_PORT`` with
   ``MESTOLO_STATIC_DIR=frontend/dist``: FastAPI serves ``/api`` and the compiled SPA, with
   the fallback to ``index.html`` for deep links (``app/spa.py``), exactly as in the image;
   outgoing HTTP is pointed at a dead proxy (only ``127.0.0.1``/``localhost`` are reachable);
4. before it, runs a second backend for Bring! (T43) on ``127.0.0.1:$MESTOLO_E2E_BRING_PORT``
   (default ``MESTOLO_E2E_PORT + 2``) with its own data folder, fake credentials and the
   fake client (``MESTOLO_BRING_CLIENT=fake``): the main backend has no credentials, as a
   fresh install, and the real Bring! is never called; the main backend starts only when
   this one answers, so Playwright (which waits for the main one) finds both ready;
5. a third backend for the demo data (T53) on ``127.0.0.1:$MESTOLO_E2E_DEMO_PORT`` (default
   ``MESTOLO_E2E_PORT + 3``) with its own empty data folder: "Carica dati di esempio" is
   shown only with an empty recipe book, which the shared database never has;
6. a fourth backend for the typical week (T60, FIX-17) on ``127.0.0.1:$MESTOLO_E2E_WEEK_PORT``
   (default ``MESTOLO_E2E_PORT + 4``) with its own empty data folder and the fake Bring!
   account: the demo data, then weeks of real use, with nobody else's products;
7. on SIGTERM/SIGINT (or if uvicorn exits) stops them and removes the data folders.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import FrameType

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
DEFAULT_DATA_DIR = ROOT / ".cache" / "e2e" / "data"
DEFAULT_E2E_PORT = "8765"  # PIANO.md §7; always overridable with MESTOLO_E2E_PORT
DEFAULT_FIXTURE_PORT = "8766"  # PIANO.md §7; MESTOLO_E2E_FIXTURE_PORT
# Outgoing HTTP(S) from the backend goes to this proxy, where nothing listens: a test can
# never reach a real external host by mistake (the import fetcher ignores proxies: it is
# limited by MESTOLO_IMPORT_ONLY_ALLOWED_HOSTS instead). Loopback addresses bypass it (NO_PROXY), so
# the backend can still fetch the fixture pages served on 127.0.0.1.
DEAD_PROXY = "http://127.0.0.1:9"
# Secrets that may be set in the developer's shell (PIANO.md §7): never passed to the E2E
# backend (Bring! is tested with a fake client, T43).
SECRET_ENVIRONMENT = ("BRING_EMAIL", "BRING_PASSWORD")
# The Bring! backend: fake credentials (never a real account) and the fake client.
FAKE_BRING_ENVIRONMENT = {
    "BRING_EMAIL": "e2e@example.invalid",
    "BRING_PASSWORD": "e2e-fake-password",
    "MESTOLO_BRING_CLIENT": "fake",
}


def _port(name: str, default: str) -> str:
    value = os.environ.get(name) or default
    if not value.isdigit() or not 0 < int(value) < 65536:
        sys.exit(f"{name} must be a TCP port, got {value!r}")
    return value


def prepare_data_dir(path: Path) -> Path:
    """Remove ``path`` (if present) and recreate it empty."""
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def backend_env(
    base: dict[str, str], *, data_dir: Path, static_dir: Path, fixture_port: str
) -> dict[str, str]:
    """Environment of the uvicorn process."""
    env = {k: v for k, v in base.items() if k not in SECRET_ENVIRONMENT}
    env.update(
        {
            "MESTOLO_DATA_DIR": str(data_dir),
            # The compiled SPA, served by FastAPI itself (app/spa.py).
            "MESTOLO_STATIC_DIR": str(static_dir),
            # Import from a link (T12): the backend refuses loopback/private addresses
            # except the fixture server of the E2E tests (that exact host:port).
            "MESTOLO_IMPORT_ALLOWED_HOSTS": f"127.0.0.1:{fixture_port}",
            # ...and nothing else: the import fetcher (app/services/url_fetch.py) resolves
            # hosts itself and ignores the dead proxy below, so a fixture page that links
            # an image on the real site (Budget Bytes) went to the Internet (FIX-26).
            "MESTOLO_IMPORT_ONLY_ALLOWED_HOSTS": "true",
            # Barcode (T32): Open Food Facts is the fixture server, which serves the
            # hand-written answers of backend/tests/fixtures/pages/off/.
            "MESTOLO_OFF_BASE_URL": f"http://127.0.0.1:{fixture_port}/off",
            "HTTP_PROXY": DEAD_PROXY,
            "HTTPS_PROXY": DEAD_PROXY,
            "ALL_PROXY": DEAD_PROXY,
            "http_proxy": DEAD_PROXY,
            "https_proxy": DEAD_PROXY,
            "all_proxy": DEAD_PROXY,
            "NO_PROXY": "127.0.0.1,localhost",
            "no_proxy": "127.0.0.1,localhost",
        }
    )
    return env


def _wait_for_health(port: str, proc: subprocess.Popen[bytes], seconds: float = 120) -> None:
    """Wait until the backend on ``port`` answers ``/api/health`` (exit if it dies or hangs)."""
    deadline = time.monotonic() + seconds
    url = f"http://127.0.0.1:{port}/api/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # no proxy for loopback
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            sys.exit(f"[e2e] the backend on port {port} exited with code {proc.returncode}")
        try:
            with opener.open(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.2)
    sys.exit(f"[e2e] the backend on port {port} did not answer in {seconds:.0f} s")


def _start(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen[bytes]:
    # A new session per server, so that stopping it also stops its children (uv → uvicorn).
    return subprocess.Popen(cmd, cwd=cwd, env=env, start_new_session=True)


def _stop(procs: list[subprocess.Popen[bytes]]) -> None:
    for proc in procs:
        if proc.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
    deadline = time.monotonic() + 10
    for proc in procs:
        try:
            proc.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def main(argv: list[str]) -> int:
    port = _port("MESTOLO_E2E_PORT", DEFAULT_E2E_PORT)
    fixture_port = _port("MESTOLO_E2E_FIXTURE_PORT", DEFAULT_FIXTURE_PORT)
    bring_port = _port("MESTOLO_E2E_BRING_PORT", str(int(port) + 2))
    demo_port = _port("MESTOLO_E2E_DEMO_PORT", str(int(port) + 3))
    week_port = _port("MESTOLO_E2E_WEEK_PORT", str(int(port) + 4))
    data_dir = Path(os.environ.get("MESTOLO_E2E_DATA_DIR") or DEFAULT_DATA_DIR).resolve()
    bring_data_dir = data_dir.with_name(data_dir.name + "-bring")
    demo_data_dir = data_dir.with_name(data_dir.name + "-demo")
    week_data_dir = data_dir.with_name(data_dir.name + "-week")

    if "--no-build" not in argv:
        print("[e2e] building the SPA (npm run build)", flush=True)
        subprocess.run(["npm", "run", "--silent", "build"], cwd=FRONTEND, check=True)
    if not (DIST / "index.html").is_file():
        sys.exit(f"[e2e] {DIST / 'index.html'} is missing: build the frontend first")

    prepare_data_dir(data_dir)
    prepare_data_dir(bring_data_dir)
    prepare_data_dir(demo_data_dir)
    prepare_data_dir(week_data_dir)
    dirs = ", ".join(str(d) for d in (data_dir, bring_data_dir, demo_data_dir, week_data_dir))
    print(f"[e2e] data dirs {dirs} (recreated)", flush=True)

    def backend_cmd(on_port: str) -> list[str]:
        cmd = ["uv", "run", "--locked", "uvicorn", "app.main:app", "--host", "127.0.0.1"]
        return [*cmd, "--port", on_port, "--log-level", "warning"]

    env = backend_env(
        dict(os.environ), data_dir=data_dir, static_dir=DIST, fixture_port=fixture_port
    )
    bring_env = {
        **backend_env(
            dict(os.environ), data_dir=bring_data_dir, static_dir=DIST, fixture_port=fixture_port
        ),
        **FAKE_BRING_ENVIRONMENT,
    }
    demo_env = backend_env(
        dict(os.environ), data_dir=demo_data_dir, static_dir=DIST, fixture_port=fixture_port
    )
    week_env = {
        **backend_env(
            dict(os.environ), data_dir=week_data_dir, static_dir=DIST, fixture_port=fixture_port
        ),
        **FAKE_BRING_ENVIRONMENT,
    }
    print(f"[e2e] Bring! (fake) backend on http://127.0.0.1:{bring_port}", flush=True)
    print(f"[e2e] demo-data backend on http://127.0.0.1:{demo_port}", flush=True)
    print(f"[e2e] typical-week backend on http://127.0.0.1:{week_port}", flush=True)
    servers = {
        "bring backend": _start(backend_cmd(bring_port), BACKEND, bring_env),
        "demo backend": _start(backend_cmd(demo_port), BACKEND, demo_env),
        "week backend": _start(backend_cmd(week_port), BACKEND, week_env),
    }
    try:
        _wait_for_health(bring_port, servers["bring backend"])
        _wait_for_health(demo_port, servers["demo backend"])
        _wait_for_health(week_port, servers["week backend"])
    except SystemExit:
        _stop(list(servers.values()))
        raise
    print(f"[e2e] serving SPA + /api on http://127.0.0.1:{port}", flush=True)
    servers["backend"] = _start(backend_cmd(port), BACKEND, env)
    stopping = False

    def on_signal(_signum: int, _frame: FrameType | None) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    code = 0
    try:
        while not stopping:
            exited = [name for name, proc in servers.items() if proc.poll() is not None]
            if exited:
                code = servers[exited[0]].returncode or 1
                print(f"[e2e] {exited[0]} exited with code {code}; stopping", flush=True)
                break
            time.sleep(0.2)
    finally:
        _stop(list(servers.values()))
        shutil.rmtree(data_dir, ignore_errors=True)
        shutil.rmtree(bring_data_dir, ignore_errors=True)
        shutil.rmtree(demo_data_dir, ignore_errors=True)
        shutil.rmtree(week_data_dir, ignore_errors=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
