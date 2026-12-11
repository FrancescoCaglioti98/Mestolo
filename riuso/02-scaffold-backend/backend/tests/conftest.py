"""Shared fixtures.

Every test runs with its own data folder (``MESTOLO_DATA_DIR`` = ``tmp_path/data``)
and with the settings and engine caches cleared, so no test can touch
``backend/data`` or another test's database. Database fixtures:

- ``engine``: engine on a temporary database migrated to head with Alembic;
- ``session``: a ``Session`` on that database;
- ``client``: ``TestClient`` of the real application, started (so the startup
  hooks ran: migrations, owner profile "Io", ...).

The AI environment variables of the developer's shell are removed and outgoing HTTP
goes to a dead proxy (loopback excluded): a test can never call a real AI service (T40).
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session

from app.config import get_settings
from app.db import get_engine, reset_engine
from app.main import create_app
from app.migrations import upgrade_to_head


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Each test reads the environment afresh and has its own data folder."""
    data_dir = tmp_path / "data"
    monkeypatch.setenv("MESTOLO_DATA_DIR", str(data_dir))
    # No automatic backup thread in the tests (T71): tests call run_due_backup() directly.
    monkeypatch.setenv("MESTOLO_AUTO_BACKUP", "false")
    get_settings.cache_clear()
    reset_engine()
    yield data_dir
    reset_engine()
    get_settings.cache_clear()


# Environment variables of the AI layer (PIANO.md §7), removed before every test.
AI_ENVIRONMENT = (
    "AI_PROVIDER",
    "OLLAMA_URL",
    "AI_TEXT_MODEL",
    "AI_VISION_MODEL",
    "ANTHROPIC_API_KEY",
    "OPENAI_COMPAT_URL",
    "OPENAI_COMPAT_API_KEY",
    "AI_TIMEOUT_SECONDS",
)
DEAD_PROXY = "http://127.0.0.1:9"


@pytest.fixture(autouse=True)
def _no_real_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """No AI configuration from the shell; HTTP to non-loopback hosts goes nowhere."""
    for name in AI_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    for name in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        monkeypatch.setenv(name, DEAD_PROXY)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1,localhost")


@pytest.fixture
def data_dir(_isolated_data_dir: Path) -> Path:
    """The data folder of the test (not created until something writes in it)."""
    return _isolated_data_dir


@pytest.fixture
def engine() -> Engine:
    """Engine on the test database, migrated to head."""
    db_engine = get_engine()
    upgrade_to_head(db_engine)
    return db_engine


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as db_session:
        yield db_session


@pytest.fixture
def client() -> Iterator[TestClient]:
    """The real application, started on the test database."""
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _no_real_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """The import from a URL (T14) never resolves a real host name in the tests.

    ``app.services.url_fetch`` ignores the proxy variables (it pins the checked address),
    so the dead proxy above does not protect it: here its resolver accepts only IP
    literals and ``localhost``; any other name is a DNS error.
    """
    import ipaddress

    from app.services import url_fetch

    def offline_resolver(host: str, port: int) -> list[str]:
        del port
        if host == "localhost":
            return ["127.0.0.1"]
        try:
            return [str(ipaddress.ip_address(host.strip("[]")))]
        except ValueError:
            raise OSError(f"no DNS in the tests: {host}") from None

    monkeypatch.setattr(url_fetch, "system_resolver", offline_resolver)
