"""Shared fixtures.

Every test runs with its own data folder (``MESTOLO_DATA_DIR`` = ``tmp_path/data``)
and with the settings cache cleared, so no test can touch ``backend/data`` or another
test's files. ``client`` is a ``TestClient`` of the real application, started (so the
startup hooks ran).

No test may use the network (CLAUDE.md, "Regole tecniche"): the secrets of the
developer's shell are removed and outgoing HTTP goes to a dead proxy (loopback
excluded). The database fixtures arrive with T05; the DNS guard of the import from
a URL with T12.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Each test reads the environment afresh and has its own data folder."""
    data_dir = tmp_path / "data"
    monkeypatch.setenv("MESTOLO_DATA_DIR", str(data_dir))
    get_settings.cache_clear()
    yield data_dir
    get_settings.cache_clear()


# Secrets that may be set in the developer's shell (PIANO.md §7), removed before every test.
SECRET_ENVIRONMENT = ("BRING_EMAIL", "BRING_PASSWORD")
PROXY_ENVIRONMENT = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)
DEAD_PROXY = "http://127.0.0.1:9"


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """No secrets from the shell; HTTP to non-loopback hosts goes to a dead proxy."""
    for name in SECRET_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    for name in PROXY_ENVIRONMENT:
        monkeypatch.setenv(name, DEAD_PROXY)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1,localhost")


@pytest.fixture
def data_dir(_isolated_data_dir: Path) -> Path:
    """The data folder of the test (not created until something writes in it)."""
    return _isolated_data_dir


@pytest.fixture
def client() -> Iterator[TestClient]:
    """The real application, started."""
    with TestClient(create_app()) as test_client:
        yield test_client
