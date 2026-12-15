"""Application settings, read from environment variables.

Only non-secret configuration lives here as plain values; secrets (e.g. the Bring!
credentials, PIANO.md §4.12) are read from the environment by the tasks that need
them and must never be written to the database, logs or API responses.

Tasks add their own ``MESTOLO_*`` settings here.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings with the ``MESTOLO_`` prefix (e.g. ``MESTOLO_DATA_DIR``, PIANO.md §7)."""

    model_config = SettingsConfigDict(env_prefix="MESTOLO_", extra="ignore")

    # Folder for the SQLite database and the photos (``/data`` in the container).
    data_dir: Path = Path("data")
    # Port of the development API server (``make dev``); scripts/dev.py and Vite read
    # the same variable from the environment.
    dev_api_port: int = 8000
    # Compiled SPA (``frontend/dist``) served by FastAPI (``app.spa``); ``/app/static`` in the
    # container. Relative to ``backend/`` (the working directory), ignored by git. Without an
    # ``index.html`` there only ``/api`` is served (in development Vite serves the SPA).
    static_dir: Path = Path("static")
    # Import from a URL (T12): hosts ("host" or "host:port", comma separated) that may be
    # fetched even if they resolve to a private or loopback address. Only for the fixture
    # servers of the E2E tests, flow_check and the CI container; empty in production.
    import_allowed_hosts: str = ""
    # Only the hosts above may be fetched, every other one is refused before any DNS
    # lookup (``blocked_address``). Set by the E2E server (scripts/e2e_server.py): a
    # fixture page that links an image on the real site must never reach the Internet
    # (FIX-26). False in production.
    import_only_allowed_hosts: bool = False
    # Barcode (T32, PIANO.md §4.11): address of Open Food Facts (the E2E tests and
    # flow_check point it at their fixture server) and the timeout of one lookup.
    off_base_url: str = "https://world.openfoodfacts.org"
    off_timeout_seconds: float = 4.0
    # Bring! (T43): ``bring-api`` = the real Bring! (unofficial library); ``fake`` = the
    # fake client of ``app.services.bring_fake`` (E2E tests, flow_check, development: the
    # real Bring! is never called). Either way the button needs BRING_EMAIL/BRING_PASSWORD.
    bring_client: Literal["bring-api", "fake"] = "bring-api"


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings. Tests clear the cache with ``get_settings.cache_clear()``."""
    return Settings()


# Bring! credentials (PIANO.md §4.12, §7): environment variables only, never stored.
BRING_CREDENTIALS: tuple[str, ...] = ("BRING_EMAIL", "BRING_PASSWORD")


def bring_configured() -> bool:
    """True if both Bring! credentials are set (non-empty) in the environment.

    Only the yes/no answer leaves this function: the values are never returned, logged
    or stored. Read at every call (not cached), so tests can set the variables.
    """
    return all(os.environ.get(name, "").strip() for name in BRING_CREDENTIALS)
