"""The real Open Food Facts client (T32, ``HttpOffClient``) against a local server.

The server on 127.0.0.1 serves the hand-written OFF fixtures (as the E2E fixture server
does); the real OFF is never asked. Checks: path and fields, ``User-Agent`` without
personal data, 404 = unknown, errors and timeouts = ``OffUnavailable``.
"""

import threading
import time
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from app.config import get_settings
from app.services.barcode import USER_AGENT, HttpOffClient, OffUnavailable, real_off_client

PAGES = Path(__file__).parent / "fixtures" / "pages"


class _Handler(SimpleHTTPRequestHandler):
    seen: ClassVar[list[tuple[str, str]]] = []

    def do_GET(self) -> None:
        _Handler.seen.append((self.path, self.headers.get("User-Agent", "")))
        if "9990000000001" in self.path:  # slow answer: longer than the client's timeout
            time.sleep(1.0)
        if "9990000000002" in self.path:
            self.send_error(500)
            return
        super().do_GET()

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture
def server() -> Iterator[str]:
    _Handler.seen = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Handler, directory=str(PAGES)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/off"
    httpd.shutdown()
    httpd.server_close()


def test_known_product(server: str) -> None:
    data = HttpOffClient(server, timeout=2.0).fetch("2000320000016")
    assert data is not None and data["code"] == "2000320000016"
    [(path, agent)] = _Handler.seen
    assert path.startswith("/off/api/v2/product/2000320000016.json?fields=")
    assert "product_name_it" in path and "quantity" in path
    assert agent == USER_AGENT
    assert USER_AGENT.startswith("Mestolo/")
    assert "@" not in agent and "(" not in agent  # no contact details, no system info


def test_unknown_product_is_none(server: str) -> None:
    assert HttpOffClient(server, timeout=2.0).fetch("2000320000023") is None


@pytest.mark.parametrize(
    "code",
    ["2000320000030", "9990000000002", "9990000000001"],
    ids=["not-json", "server-error", "timeout"],
)
def test_errors_are_unavailable(server: str, code: str) -> None:
    with pytest.raises(OffUnavailable):
        HttpOffClient(server, timeout=0.3).fetch(code)


def test_no_server_is_unavailable() -> None:
    # Port 9 (discard): nothing listens there.
    with pytest.raises(OffUnavailable):
        HttpOffClient("http://127.0.0.1:9", timeout=0.5).fetch("2000320000016")


def test_real_client_reads_its_address_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MESTOLO_OFF_BASE_URL", "http://127.0.0.1:1/off/")
    monkeypatch.setenv("MESTOLO_OFF_TIMEOUT_SECONDS", "1.5")
    get_settings.cache_clear()
    client = real_off_client()
    assert isinstance(client, HttpOffClient)
    assert client.url("2000320000016").startswith(
        "http://127.0.0.1:1/off/api/v2/product/2000320000016.json?"
    )
    assert client.timeout == 1.5


def test_default_address_is_open_food_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MESTOLO_OFF_BASE_URL", raising=False)
    get_settings.cache_clear()
    assert get_settings().off_base_url == "https://world.openfoodfacts.org"
