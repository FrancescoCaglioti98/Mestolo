"""Safe fetch of pages and images (T12, ``app.services.url_fetch``): SSRF, limits, redirects.

No real network: addresses are checked with a fake resolver, and the HTTP behaviour
with a local server on 127.0.0.1 (allowed explicitly, as the E2E fixture server is).
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.config import get_settings
from app.services.url_fetch import (
    FetchError,
    FetchLimits,
    FetchProblem,
    allowed_hosts_from_settings,
    fetch,
    is_public_address,
    only_allowed_hosts_from_settings,
)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "127.1.2.3",
        "10.0.0.1",
        "172.16.5.4",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata
        "100.64.0.1",  # CGNAT / Tailscale
        "0.0.0.0",
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "::",
        "fe80::1",
        "fd00::1",
        "fc00::1",
        "ff02::1",
        "::ffff:10.0.0.1",
        "::ffff:127.0.0.1",
        "64:ff9b::a00:1",  # NAT64 of 10.0.0.1
        "2002:a00:1::1",  # 6to4 of 10.0.0.1
        "not-an-ip",
    ],
)
def test_private_and_special_addresses_are_not_public(address: str) -> None:
    assert not is_public_address(address)


@pytest.mark.parametrize("address", ["93.184.216.34", "8.8.8.8", "2606:4700:4700::1111"])
def test_public_addresses(address: str) -> None:
    assert is_public_address(address)


def _resolver(table: dict[str, list[str]]) -> Callable[[str, int], list[str]]:
    def resolve(host: str, port: int) -> list[str]:
        del port
        if host not in table:
            raise OSError("unknown host")
        return table[host]

    return resolve


@pytest.mark.parametrize(
    ("url", "addresses"),
    [
        ("http://intranet.lan/", ["192.168.1.10"]),
        ("http://localhost:8080/admin", ["127.0.0.1"]),
        ("http://metadata.example/latest", ["169.254.169.254"]),
        # A name that resolves to a public and a private address is refused too.
        ("https://rebind.example/", ["93.184.216.34", "10.0.0.5"]),
        ("http://v6.example/", ["::1"]),
    ],
)
def test_private_destinations_are_blocked_before_connecting(url: str, addresses: list[str]) -> None:
    host = url.split("/")[2].split(":")[0]
    with pytest.raises(FetchError) as caught:
        fetch(url, FetchLimits(), resolver=_resolver({host: addresses}))
    assert caught.value.problem is FetchProblem.blocked_address


@pytest.mark.parametrize(
    "url",
    ["ftp://example.com/", "http://user:pw@example.com/", "http:///x", "http://example.com:0x/"],
)
def test_invalid_urls(url: str) -> None:
    with pytest.raises(FetchError) as caught:
        fetch(url, FetchLimits(), resolver=_resolver({"example.com": ["93.184.216.34"]}))
    assert caught.value.problem is FetchProblem.invalid_url


def test_unknown_host_is_a_dns_error() -> None:
    with pytest.raises(FetchError) as caught:
        fetch("https://nowhere.example/", FetchLimits(), resolver=_resolver({}))
    assert caught.value.problem is FetchProblem.dns


def test_the_tests_never_resolve_real_names() -> None:
    # The default resolver is replaced by tests/conftest.py (_no_real_dns).
    with pytest.raises(FetchError) as caught:
        fetch("https://www.giallozafferano.it/", FetchLimits())
    assert caught.value.problem is FetchProblem.dns


def test_only_allowed_hosts_refuses_every_other_host_without_resolving_it() -> None:
    """FIX-26: the E2E backend must never reach the real site of a fixture page."""
    looked_up: list[str] = []

    def resolver(host: str, port: int) -> list[str]:
        looked_up.append(host)
        return ["93.184.216.34"]

    limits = FetchLimits(allowed_hosts=frozenset({"127.0.0.1:18303"}), only_allowed_hosts=True)
    image = "https://www.budgetbytes.com/wp-content/uploads/2026/01/chili-mac.jpg"
    with pytest.raises(FetchError) as caught:
        fetch(image, limits, resolver=resolver)
    assert caught.value.problem is FetchProblem.blocked_address
    assert looked_up == []


def test_only_allowed_hosts_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    assert only_allowed_hosts_from_settings() is False  # production
    monkeypatch.setenv("MESTOLO_IMPORT_ONLY_ALLOWED_HOSTS", "true")
    get_settings.cache_clear()
    assert only_allowed_hosts_from_settings() is True
    monkeypatch.delenv("MESTOLO_IMPORT_ONLY_ALLOWED_HOSTS")
    get_settings.cache_clear()


def test_allowed_hosts_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MESTOLO_IMPORT_ALLOWED_HOSTS", " 127.0.0.1:18303 , Host.Docker.Internal,")
    get_settings.cache_clear()
    assert allowed_hosts_from_settings() == frozenset({"127.0.0.1:18303", "host.docker.internal"})
    monkeypatch.delenv("MESTOLO_IMPORT_ALLOWED_HOSTS")
    get_settings.cache_clear()
    assert allowed_hosts_from_settings() == frozenset()


# --- behaviour against a local server --------------------------------------------------------

Route = Callable[[BaseHTTPRequestHandler], None]


class _QuietServer(ThreadingHTTPServer):
    """The fetcher closes the connection on purpose (too large, timeout): not an error."""

    def handle_error(self, request: object, client_address: object) -> None:
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)  # type: ignore[arg-type]


class _Server:
    def __init__(self) -> None:
        self.routes: dict[str, Route] = {}
        self.hits: list[str] = []
        routes, hits = self.routes, self.hits

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                hits.append(self.path)
                route = routes.get(self.path)
                if route is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                route(self)

            def log_message(self, format: str, *args: object) -> None:
                del format, args

        self.httpd = _QuietServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def server() -> Iterator[_Server]:
    srv = _Server()
    yield srv
    srv.close()


def _limits(server: _Server, **kwargs: object) -> FetchLimits:
    return FetchLimits(allowed_hosts=frozenset({f"127.0.0.1:{server.port}"}), **kwargs)  # type: ignore[arg-type]


def _send(body: bytes, content_type: str = "text/html; charset=utf-8") -> Route:
    def route(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    return route


def _redirect(location: str, code: int = 302) -> Route:
    def route(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(code)
        handler.send_header("Location", location)
        handler.send_header("Content-Length", "0")
        handler.end_headers()

    return route


def test_loopback_is_blocked_unless_allowed(server: _Server) -> None:
    server.routes["/page"] = _send(b"<html></html>")
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/page"), FetchLimits())
    assert caught.value.problem is FetchProblem.blocked_address
    assert server.hits == []  # refused before connecting


def test_fetch_page_without_using_the_proxy(server: _Server) -> None:
    # tests/conftest.py points HTTP(S)_PROXY to a dead proxy: the fetcher ignores it.
    server.routes["/page"] = _send("<p>Però</p>".encode(), "text/html; charset=UTF-8")
    fetched = fetch(server.url("/page"), _limits(server))
    assert fetched.body == "<p>Però</p>".encode()
    assert fetched.content_type == "text/html"
    assert fetched.charset == "UTF-8"
    assert fetched.url == server.url("/page")


def test_only_allowed_hosts_still_fetches_the_allowed_host(server: _Server) -> None:
    server.routes["/page"] = _send(b"<p>ok</p>")
    assert fetch(server.url("/page"), _limits(server, only_allowed_hosts=True)).body == b"<p>ok</p>"


def test_redirects_are_followed_and_checked_again(server: _Server) -> None:
    server.routes["/a"] = _redirect("/b", 301)
    server.routes["/b"] = _redirect(server.url("/c"), 307)
    server.routes["/c"] = _send(b"ok")
    assert fetch(server.url("/a"), _limits(server)).url == server.url("/c")


def test_redirect_to_an_internal_host_is_blocked(server: _Server) -> None:
    server.routes["/go"] = _redirect("http://192.168.1.1/admin")
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/go"), _limits(server))
    assert caught.value.problem is FetchProblem.blocked_address


def test_redirect_to_another_loopback_port_is_blocked(server: _Server) -> None:
    # Only the allowed host:port, not every service on 127.0.0.1.
    server.routes["/go"] = _redirect("http://127.0.0.1:9/")
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/go"), _limits(server))
    assert caught.value.problem is FetchProblem.blocked_address


def test_redirect_to_another_scheme_is_refused(server: _Server) -> None:
    server.routes["/go"] = _redirect("file:///etc/passwd")
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/go"), _limits(server))
    assert caught.value.problem is FetchProblem.invalid_url


def test_too_many_redirects(server: _Server) -> None:
    server.routes["/loop"] = _redirect("/loop")
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/loop"), _limits(server, max_redirects=3))
    assert caught.value.problem is FetchProblem.too_many_redirects
    assert len(server.hits) == 4


def test_http_error_status(server: _Server) -> None:
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/missing"), _limits(server))
    assert caught.value.problem is FetchProblem.http_status
    assert caught.value.status == 404


def test_declared_size_over_the_limit(server: _Server) -> None:
    server.routes["/big"] = _send(b"x" * 2000)
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/big"), _limits(server, max_bytes=1000))
    assert caught.value.problem is FetchProblem.too_large


def test_streamed_size_over_the_limit_without_content_length(server: _Server) -> None:
    def route(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html")
        handler.end_headers()
        for _ in range(50):
            handler.wfile.write(b"y" * 1000)
        handler.close_connection = True

    server.routes["/stream"] = route
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/stream"), _limits(server, max_bytes=10_000))
    assert caught.value.problem is FetchProblem.too_large


def test_slow_server_times_out(server: _Server) -> None:
    def route(handler: BaseHTTPRequestHandler) -> None:
        time.sleep(1.5)
        _send(b"late")(handler)

    server.routes["/slow"] = route
    started = time.monotonic()
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/slow"), _limits(server, timeout=0.3, deadline=1.0))
    assert caught.value.problem is FetchProblem.timeout
    assert time.monotonic() - started < 1.4


def _drip(handler: BaseHTTPRequestHandler, data: bytes, pause: float, stop: float) -> None:
    """Write ``data`` one byte at a time (until ``stop`` seconds have passed)."""
    end = time.monotonic() + stop
    for byte in data:
        if time.monotonic() > end:
            return
        handler.wfile.write(bytes([byte]))
        handler.wfile.flush()
        time.sleep(pause)


def test_headers_sent_one_byte_at_a_time_respect_the_overall_deadline(server: _Server) -> None:
    # Every byte comes before the read timeout: only the overall deadline stops it.
    def route(handler: BaseHTTPRequestHandler) -> None:
        head = b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nX-Pad: " + b"a" * 200
        _drip(handler, head, 0.05, 4.0)

    server.routes["/drip-headers"] = route
    started = time.monotonic()
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/drip-headers"), _limits(server, timeout=0.5, deadline=1.0))
    assert caught.value.problem is FetchProblem.timeout
    assert time.monotonic() - started < 2.0


def test_body_sent_one_byte_at_a_time_respects_the_overall_deadline(server: _Server) -> None:
    def route(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html")
        handler.send_header("Content-Length", "1000")
        handler.end_headers()
        _drip(handler, b"x" * 1000, 0.05, 4.0)

    server.routes["/drip-body"] = route
    started = time.monotonic()
    with pytest.raises(FetchError) as caught:
        fetch(server.url("/drip-body"), _limits(server, timeout=0.5, deadline=1.0))
    assert caught.value.problem is FetchProblem.timeout
    assert time.monotonic() - started < 2.0


def test_a_page_read_in_small_pieces_within_the_deadline_is_complete(server: _Server) -> None:
    body = b"<html>" + b"y" * 50 + b"</html>"

    def route(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        _drip(handler, body, 0.002, 4.0)

    server.routes["/pieces"] = route
    fetched = fetch(server.url("/pieces"), _limits(server, timeout=0.5, deadline=5.0))
    assert fetched.body == body


def test_connection_refused(server: _Server) -> None:
    port = server.port
    server.close()
    with pytest.raises(FetchError) as caught:
        fetch(f"http://127.0.0.1:{port}/", FetchLimits(allowed_hosts=frozenset({"127.0.0.1"})))
    assert caught.value.problem is FetchProblem.connection
