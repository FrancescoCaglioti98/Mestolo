import urllib.request
from pathlib import Path

import pytest

from app.config import get_settings
from tests.conftest import DEAD_PROXY


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MESTOLO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MESTOLO_DEV_API_PORT", "18999")
    settings = get_settings()
    assert settings.data_dir == tmp_path
    assert settings.dev_api_port == 18999


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("MESTOLO_DATA_DIR", "MESTOLO_DEV_API_PORT"):
        monkeypatch.delenv(name, raising=False)
    settings = get_settings()
    assert settings.data_dir == Path("data")
    assert settings.dev_api_port == 8000


def test_each_test_has_its_own_data_dir(data_dir: Path, tmp_path: Path) -> None:
    assert get_settings().data_dir == data_dir
    assert data_dir.is_relative_to(tmp_path)


def test_outgoing_http_goes_to_the_dead_proxy() -> None:
    """The network guard of conftest: non-loopback HTTP cannot reach a real host."""
    proxies = urllib.request.getproxies()
    assert proxies["http"] == DEAD_PROXY
    assert proxies["https"] == DEAD_PROXY
    assert urllib.request.proxy_bypass("127.0.0.1")
    assert not urllib.request.proxy_bypass("world.openfoodfacts.org")
