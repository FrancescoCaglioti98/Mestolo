#!/usr/bin/env python3
"""Dedicated server for the Playwright E2E tests (started by ``frontend/playwright.config.ts``).

Standard library only. It:

1. builds the SPA (``npm run build`` → ``frontend/dist``), unless ``--no-build``;
2. wipes and recreates the data folder, so every run starts from an empty database
   (``MESTOLO_E2E_DATA_DIR``, default ``.cache/e2e/data`` in the repository, ignored by git);
3. starts a fake Ollama (``scripts/fake_ollama.py``) on a free loopback port chosen by the
   system and passes it to the backend as ``OLLAMA_URL`` (models ``fake-text`` and
   ``fake-vision``), while ``AI_PROVIDER`` stays ``none``: AI is off by default (PIANO §0
   D11) and a test can turn it on by choosing "Ollama" in the settings (T40);
4. runs uvicorn on ``127.0.0.1:$MESTOLO_E2E_PORT`` serving both ``/api`` and the SPA
   (``MESTOLO_STATIC_DIR``), with outgoing HTTP from the backend pointed at a dead proxy
   (only ``127.0.0.1``/``localhost`` are reachable);
5. on SIGTERM/SIGINT stops uvicorn and the fake Ollama and removes the data folder.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from types import FrameType

from fake_ollama import FakeOllama

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
DEFAULT_DATA_DIR = ROOT / ".cache" / "e2e" / "data"
DEFAULT_E2E_PORT = "8765"  # PIANO.md §7; always overridable with MESTOLO_E2E_PORT
DEFAULT_FIXTURE_PORT = "8766"  # PIANO.md §7; MESTOLO_E2E_FIXTURE_PORT
# Outgoing HTTP(S) from the backend goes to this proxy, where nothing listens: a test can
# never reach a real external host by mistake. Loopback addresses bypass it (NO_PROXY), so
# the backend can still fetch the fixture pages served on 127.0.0.1.
DEAD_PROXY = "http://127.0.0.1:9"
# Models of the fake Ollama, configured as the environment defaults of the E2E backend.
E2E_TEXT_MODEL = "fake-text"
E2E_VISION_MODEL = "fake-vision"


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


def server_env(
    base: dict[str, str], *, port: str, data_dir: Path, ollama_url: str, fixture_port: str
) -> dict[str, str]:
    """Environment of the uvicorn process."""
    env = dict(base)
    # Never inherit AI secrets or settings from the developer's shell.
    for name in ("ANTHROPIC_API_KEY", "OPENAI_COMPAT_URL", "OPENAI_COMPAT_API_KEY"):
        env.pop(name, None)
    env.update(
        {
            "MESTOLO_DATA_DIR": str(data_dir),
            "MESTOLO_STATIC_DIR": str(DIST),
            "MESTOLO_BASE_URL": f"http://127.0.0.1:{port}",
            # Import from a URL (T14): the backend refuses loopback/private addresses
            # except the fixture server of the E2E tests (that exact host:port).
            "MESTOLO_IMPORT_ALLOWED_HOSTS": f"127.0.0.1:{fixture_port}",
            "AI_PROVIDER": "none",
            "OLLAMA_URL": ollama_url,
            "AI_TEXT_MODEL": E2E_TEXT_MODEL,
            "AI_VISION_MODEL": E2E_VISION_MODEL,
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
    print(f"[e2e] data dir {data_dir} (recreated)", flush=True)
    print(f"[e2e] serving SPA + API on http://127.0.0.1:{port}", flush=True)

    fake_ollama = FakeOllama().start()
    print(f"[e2e] fake Ollama on {fake_ollama.url}", flush=True)

    cmd = ["uv", "run", "--locked", "uvicorn", "app.main:app", "--host", "127.0.0.1"]
    cmd += ["--port", port, "--log-level", "warning"]
    env = server_env(
        dict(os.environ),
        port=port,
        data_dir=data_dir,
        ollama_url=fake_ollama.url,
        fixture_port=fixture_port,
    )
    proc = subprocess.Popen(cmd, cwd=BACKEND, env=env)

    def forward(signum: int, _frame: FrameType | None) -> None:
        with contextlib.suppress(ProcessLookupError):
            proc.send_signal(signum)

    signal.signal(signal.SIGTERM, forward)
    signal.signal(signal.SIGINT, forward)
    try:
        code = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        fake_ollama.stop()
        shutil.rmtree(data_dir, ignore_errors=True)
    # uvicorn exits with 0 after a SIGTERM; a negative code means it was killed by a signal.
    return 0 if code < 0 else code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
