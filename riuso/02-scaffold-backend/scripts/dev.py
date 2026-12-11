#!/usr/bin/env python3
"""Run the backend (uvicorn --reload) and the frontend (Vite) together for development.

Used by ``make dev``. Standard library only. Ports come from the environment:
``MESTOLO_DEV_API_PORT`` (default 8000) and ``MESTOLO_DEV_WEB_PORT`` (default 5173);
Vite proxies ``/api`` to the backend port. Ctrl-C (or the exit of either server)
stops both, including their child processes.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_API_PORT = "8000"
DEFAULT_WEB_PORT = "5173"


def _port(name: str, default: str) -> str:
    value = os.environ.get(name) or default
    if not value.isdigit() or not 0 < int(value) < 65536:
        sys.exit(f"{name} must be a TCP port, got {value!r}")
    return value


def main() -> int:
    api_port = _port("MESTOLO_DEV_API_PORT", DEFAULT_API_PORT)
    web_port = _port("MESTOLO_DEV_WEB_PORT", DEFAULT_WEB_PORT)
    env = {**os.environ, "MESTOLO_DEV_API_PORT": api_port, "MESTOLO_DEV_WEB_PORT": web_port}
    # Import from a URL (T14): in development only, pages on this computer can be imported
    # (scripts/flow_check serves its fixture pages on 127.0.0.1 with a random port). The
    # container and production keep the default: no loopback or private address.
    env.setdefault("MESTOLO_IMPORT_ALLOWED_HOSTS", "127.0.0.1,localhost")

    commands = {
        "api": (
            [
                "uv",
                "run",
                "--locked",
                "uvicorn",
                "app.main:app",
                "--reload",
                "--host",
                "127.0.0.1",
                "--port",
                api_port,
            ],
            ROOT / "backend",
        ),
        "web": (["npm", "run", "dev"], ROOT / "frontend"),
    }
    print(f"[dev] API  http://127.0.0.1:{api_port}/api/health", flush=True)
    print(f"[dev] Web  http://127.0.0.1:{web_port}/  (proxy /api -> :{api_port})", flush=True)

    procs: dict[str, subprocess.Popen[bytes]] = {}
    for name, (cmd, cwd) in commands.items():
        # A new session per server, so that stopping it also stops its children
        # (uvicorn's reloader worker, the node process started by npm).
        procs[name] = subprocess.Popen(cmd, cwd=cwd, env=env, start_new_session=True)

    def stop_all() -> None:
        for proc in procs.values():
            if proc.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGTERM)
        deadline = time.monotonic() + 10
        for proc in procs.values():
            try:
                proc.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)

    # SIGTERM (e.g. `kill`) stops both servers exactly like Ctrl-C.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    exit_code = 0
    try:
        while exit_code == 0:
            for name, proc in procs.items():
                code = proc.poll()
                if code is not None:
                    print(f"[dev] {name} exited with code {code}; stopping", flush=True)
                    exit_code = code or 1
                    break
            else:
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_all()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
