"""Application settings, read from environment variables.

Only non-secret configuration lives here as plain values; secrets (API keys,
passwords) will be read from the environment by the tasks that need them and
must never be written to the database, logs or API responses.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings with the ``MESTOLO_`` prefix (e.g. ``MESTOLO_DATA_DIR``)."""

    model_config = SettingsConfigDict(env_prefix="MESTOLO_", extra="ignore")

    # Folder for the SQLite database, photos and backups (``/data`` in the container).
    data_dir: Path = Path("data")
    # Public URL of the instance (used later for links, e.g. in shared lists).
    base_url: str = "http://localhost:8080"
    # Port of the development API server (``make dev``); read by the Makefile too.
    dev_api_port: int = 8000
    # Compiled SPA (``frontend/dist``) served by FastAPI; ``/app/static`` in the container.
    # Without an ``index.html`` there only ``/api`` is served (in development Vite serves the SPA).
    static_dir: Path = Path("static")
    # Daily automatic backup in ``<data_dir>/backups`` (T71, PIANO.md §4.12); the tests turn it off.
    auto_backup: bool = True
    # Import from a URL (T14): hosts ("host" or "host:port", comma separated) that may be
    # fetched even if they resolve to a private or loopback address. Only for the fixture
    # servers of the E2E tests, flow_check and the CI container; empty in production.
    import_allowed_hosts: str = ""


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings. Tests clear the cache with ``get_settings.cache_clear()``."""
    return Settings()
