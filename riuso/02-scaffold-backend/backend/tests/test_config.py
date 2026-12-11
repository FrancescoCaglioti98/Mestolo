from pathlib import Path

import pytest

from app.config import get_settings


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MESTOLO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MESTOLO_DEV_API_PORT", "18999")
    monkeypatch.setenv("MESTOLO_BASE_URL", "http://example.invalid:1234")
    settings = get_settings()
    assert settings.data_dir == tmp_path
    assert settings.dev_api_port == 18999
    assert settings.base_url == "http://example.invalid:1234"


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("MESTOLO_DATA_DIR", "MESTOLO_DEV_API_PORT", "MESTOLO_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    settings = get_settings()
    assert settings.data_dir == Path("data")
    assert settings.dev_api_port == 8000
    assert settings.base_url == "http://localhost:8080"
