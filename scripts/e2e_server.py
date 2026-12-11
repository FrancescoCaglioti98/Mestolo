#!/usr/bin/env python3
"""Dedicated server for the Playwright E2E tests (started by ``frontend/playwright.config.ts``).

Standard library only. It:

1. builds the SPA (``npm run build`` → ``frontend/dist``), unless ``--no-build``;
2. wipes and recreates the data folder, so every run starts from an empty database
   (``MESTOLO_E2E_DATA_DIR``, default ``.cache/e2e/data`` in the repository, ignored by git);
3. runs the backend (uvicorn) on a free loopback port chosen by the system, with outgoing
   HTTP pointed at a dead proxy (only ``127.0.0.1``/``localhost`` are reachable);
4. serves the compiled SPA on ``127.0.0.1:$MESTOLO_E2E_PORT`` with ``vite preview``, which
   falls back to ``index.html`` for deep links and proxies ``/api`` to the backend (the
   proxy of ``vite.config.ts``, pointed at the backend with ``MESTOLO_DEV_API_PORT``);
5. on SIGTERM/SIGINT (or if one of the two exits) stops both and removes the data folder.

Until T02 the backend does not serve the SPA (``app/spa.py``): ``vite preview`` stands in
front of it. With T02 uvicorn listens on ``MESTOLO_E2E_PORT`` itself with
``MESTOLO_STATIC_DIR=frontend/dist`` and the preview server goes away (docs/DECISIONI.md).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import FrameType

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
VITE = FRONTEND / "node_modules" / ".bin" / "vite"
DEFAULT_DATA_DIR = ROOT / ".cache" / "e2e" / "data"
DEFAULT_E2E_PORT = "8765"  # PIANO.md §7; always overridable with MESTOLO_E2E_PORT
DEFAULT_FIXTURE_PORT = "8766"  # PIANO.md §7; MESTOLO_E2E_FIXTURE_PORT
# Outgoing HTTP(S) from the backend goes to this proxy, where nothing listens: a test can
# never reach a real external host by mistake. Loopback addresses bypass it (NO_PROXY), so
# the backend can still fetch the fixture pages served on 127.0.0.1.
DEAD_PROXY = "http://127.0.0.1:9"
# Secrets that may be set in the developer's shell (PIANO.md §7): never passed to the E2E
# backend (Bring! is tested with a fake client, T43).
SECRET_ENVIRONMENT = ("BRING_EMAIL", "BRING_PASSWORD")


def _port(name: str, default: str) -> str:
    value = os.environ.get(name) or default
    if not value.isdigit() or not 0 < int(value) < 65536:
        sys.exit(f"{name} must be a TCP port, got {value!r}")
    return value


def free_port() -> str:
    """A free TCP port on 127.0.0.1, chosen by the system (internal: the backend only)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return str(sock.getsockname()[1])


def prepare_data_dir(path: Path) -> Path:
    """Remove ``path`` (if present) and recreate it empty."""
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def backend_env(base: dict[str, str], *, data_dir: Path, fixture_port: str) -> dict[str, str]:
    """Environment of the uvicorn process."""
    env = {k: v for k, v in base.items() if k not in SECRET_ENVIRONMENT}
    env.update(
        {
            "MESTOLO_DATA_DIR": str(data_dir),
            # Import from a link (T12): the backend refuses loopback/private addresses
            # except the fixture server of the E2E tests (that exact host:port).
            "MESTOLO_IMPORT_ALLOWED_HOSTS": f"127.0.0.1:{fixture_port}",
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


def _start(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen[bytes]:
    # A new session per server, so that stopping it also stops its children (npm, node).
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
    data_dir = Path(os.environ.get("MESTOLO_E2E_DATA_DIR") or DEFAULT_DATA_DIR).resolve()

    if "--no-build" not in argv:
        print("[e2e] building the SPA (npm run build)", flush=True)
        subprocess.run(["npm", "run", "--silent", "build"], cwd=FRONTEND, check=True)
    if not (DIST / "index.html").is_file():
        sys.exit(f"[e2e] {DIST / 'index.html'} is missing: build the frontend first")

    prepare_data_dir(data_dir)
    api_port = free_port()
    print(f"[e2e] data dir {data_dir} (recreated)", flush=True)
    print(f"[e2e] backend on http://127.0.0.1:{api_port}", flush=True)
    print(f"[e2e] serving SPA + /api on http://127.0.0.1:{port}", flush=True)

    backend_cmd = ["uv", "run", "--locked", "uvicorn", "app.main:app", "--host", "127.0.0.1"]
    backend_cmd += ["--port", api_port, "--log-level", "warning"]
    environ = dict(os.environ)
    env = backend_env(environ, data_dir=data_dir, fixture_port=fixture_port)
    preview_cmd = [str(VITE), "preview", "--host", "127.0.0.1", "--port", port, "--strictPort"]
    preview_env = {**environ, "MESTOLO_DEV_API_PORT": api_port}

    servers = {
        "backend": _start(backend_cmd, BACKEND, env),
        "vite preview": _start(preview_cmd, FRONTEND, preview_env),
    }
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
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
