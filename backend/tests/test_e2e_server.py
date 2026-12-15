"""The environment of the E2E backend (scripts/e2e_server.py): no real network (FIX-26)."""

from pathlib import Path

import pytest
from e2e_server import backend_env

from app.config import get_settings
from app.services.url_fetch import (
    FetchError,
    FetchLimits,
    FetchProblem,
    allowed_hosts_from_settings,
    fetch,
    only_allowed_hosts_from_settings,
)


def test_the_e2e_backend_imports_only_from_the_fixture_server(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A fixture page linking an image on the real site (Budget Bytes) stays offline."""
    env = backend_env({}, data_dir=tmp_path, static_dir=tmp_path, fixture_port="18301")
    for name in ("MESTOLO_IMPORT_ALLOWED_HOSTS", "MESTOLO_IMPORT_ONLY_ALLOWED_HOSTS"):
        monkeypatch.setenv(name, env[name])
    get_settings.cache_clear()
    limits = FetchLimits(
        allowed_hosts=allowed_hosts_from_settings(),
        only_allowed_hosts=only_allowed_hosts_from_settings(),
    )
    get_settings.cache_clear()
    assert limits.allowed_hosts == frozenset({"127.0.0.1:18301"})

    def resolver(host: str, port: int) -> list[str]:
        raise AssertionError(f"{host} resolved: the E2E backend went to the network")

    with pytest.raises(FetchError) as caught:
        fetch("https://www.budgetbytes.com/wp-content/uploads/chili-mac.jpg", limits, resolver)
    assert caught.value.problem is FetchProblem.blocked_address
