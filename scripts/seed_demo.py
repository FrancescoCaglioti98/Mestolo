#!/usr/bin/env python3
"""``make seed-demo``: load the demo data (T53) into a running Mestolo instance.

Runs from ``backend/`` with its virtual environment (``uv run``): it uses the same loader
as the "Carica dati di esempio" button (``app.services.demo``), over HTTP, through the
public API of the instance. Idempotent: a second run writes nothing.

Which instance (never the owner's container by mistake):

- ``MESTOLO_SEED_URL`` (e.g. ``http://127.0.0.1:18202``): an explicit address;
- otherwise the backend of ``make dev``: ``http://127.0.0.1:$MESTOLO_DEV_API_PORT``
  (default 8000). If that port is ``MESTOLO_HOST_PORT`` (the container, default 8080) the
  script refuses: the container needs the explicit ``MESTOLO_SEED_URL``.

The instance must have an empty recipe book (or only the demo recipes): otherwise nothing
is written. "Today" is the date of this machine (the client), or ``MESTOLO_SEED_TODAY``
(``YYYY-MM-DD``) to place the two weeks elsewhere.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.services.demo import DemoReport

BACKEND = Path(__file__).resolve().parent.parent / "backend"
DEFAULT_DEV_API_PORT = "8000"  # PIANO.md §7, the backend of `make dev`
DEFAULT_HOST_PORT = "8080"  # PIANO.md §7, the container
TIMEOUT_SECONDS = 60.0


class SeedSetupError(Exception):
    """The target instance or the day are not valid: nothing was sent."""


def target_url(env: Mapping[str, str]) -> str:
    """The instance to load: ``MESTOLO_SEED_URL``, or the backend of ``make dev``."""
    explicit = env.get("MESTOLO_SEED_URL", "").strip()
    if explicit:
        if not explicit.startswith(("http://", "https://")):
            raise SeedSetupError(f"MESTOLO_SEED_URL must be an http(s) address, got {explicit!r}")
        return explicit.rstrip("/")
    port = env.get("MESTOLO_DEV_API_PORT") or DEFAULT_DEV_API_PORT
    if not port.isdigit() or not 0 < int(port) < 65536:
        raise SeedSetupError(f"MESTOLO_DEV_API_PORT must be a TCP port, got {port!r}")
    if port == (env.get("MESTOLO_HOST_PORT") or DEFAULT_HOST_PORT):
        raise SeedSetupError(
            f"port {port} is the container's (MESTOLO_HOST_PORT): to load the demo data "
            "there, give its address explicitly with MESTOLO_SEED_URL"
        )
    return f"http://127.0.0.1:{port}"


def seed_today(env: Mapping[str, str], now: dt.datetime | None = None) -> dt.date:
    """``MESTOLO_SEED_TODAY``, or the local date of this machine (the client's today)."""
    raw = env.get("MESTOLO_SEED_TODAY", "").strip()
    if raw:
        try:
            return dt.date.fromisoformat(raw)
        except ValueError:
            raise SeedSetupError(f"MESTOLO_SEED_TODAY must be YYYY-MM-DD, got {raw!r}") from None
    return (now or dt.datetime.now().astimezone()).date()


async def _run(url: str, today: dt.date) -> DemoReport:
    import httpx2

    from app.services.demo import seed_demo

    # trust_env=False: a proxy of the shell must not intercept a local instance.
    async with httpx2.AsyncClient(base_url=url, timeout=TIMEOUT_SECONDS, trust_env=False) as client:
        return await seed_demo(client, today)


def main(argv: Sequence[str] = (), env: Mapping[str, str] | None = None) -> int:
    del argv
    env = os.environ if env is None else env
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    import httpx2

    from app.services.demo import DemoApiError, RecipeBookNotEmptyError

    try:
        url = target_url(env)
        today = seed_today(env)
    except SeedSetupError as error:
        print(f"[seed-demo] {error}", file=sys.stderr)
        return 2
    print(f"[seed-demo] demo data on {url} (today = {today.isoformat()})", flush=True)
    try:
        report = asyncio.run(_run(url, today))
    except RecipeBookNotEmptyError as error:
        print(
            f"[seed-demo] nothing written: the recipe book has {error.recipes} recipes "
            "that are not demo recipes",
            file=sys.stderr,
        )
        return 1
    except DemoApiError as error:
        print(f"[seed-demo] the instance answered with an error: {error}", file=sys.stderr)
        return 1
    except httpx2.TransportError as error:
        print(f"[seed-demo] cannot reach {url}: {error}", file=sys.stderr)
        return 1
    print(
        f"[seed-demo] written: {report.recipes} recipes, {report.meals} meals, "
        f"{report.ratings} ratings, {report.pantry} pantry events (0 = already there)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
