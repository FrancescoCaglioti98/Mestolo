"""Fetch a page or an image from the Internet on behalf of the user, safely (T12).

Used by the import from a URL (page and image). The address comes from the user or
from a page on the Internet, so the server must not become a way to reach the LAN
(SSRF):

- only ``http``/``https``, no credentials in the address;
- the host is resolved **here** and every address it resolves to must be public
  (no loopback, private, link-local, CGNAT/Tailscale, multicast, reserved…); the
  connection then goes to that very address (no second DNS lookup that could answer
  differently), with the original host name in ``Host`` and in the TLS SNI;
- redirects are followed by hand (at most ``MAX_REDIRECTS``), each one checked again;
- size and time limits: ``Content-Length`` and the bytes read, a timeout on connect
  and on every read, an overall deadline;
- no proxy from the environment (a proxy would resolve the host itself), no cookies,
  no compression (``Accept-Encoding: identity``: no decompression bomb).

Hosts listed in ``MESTOLO_IMPORT_ALLOWED_HOSTS`` (``host`` or ``host:port``) skip the
public-address check: only for the fixture servers of the E2E tests, ``flow_check``
and the CI container. Empty by default. With ``MESTOLO_IMPORT_ONLY_ALLOWED_HOSTS`` (the
E2E server) every other host is refused before any DNS lookup: no real network there.

The tests never use the network: the API is tested with a fake fetcher, this module
with a local server on 127.0.0.1 and a fake resolver.
"""

from __future__ import annotations

import contextlib
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from urllib.parse import urljoin, urlsplit

from app.config import get_settings

MAX_REDIRECTS = 5
TIMEOUT_SECONDS = 10.0
DEADLINE_SECONDS = 20.0
PAGE_MAX_BYTES = 5 * 1024 * 1024
USER_AGENT = "Mozilla/5.0 (compatible; Mestolo/0.1; self-hosted recipe book)"
_CHUNK = 64 * 1024

#: ``(host, port) -> addresses`` (tests replace it to avoid DNS).
Resolver = Callable[[str, int], Sequence[str]]


class FetchProblem(StrEnum):
    """Why a fetch failed (``params.reason`` of ``import_failed``)."""

    invalid_url = "invalid_url"
    blocked_address = "blocked_address"
    dns = "dns"
    connection = "connection"
    timeout = "timeout"
    too_large = "too_large"
    http_status = "http_status"
    too_many_redirects = "too_many_redirects"
    not_html = "not_html"


class FetchError(Exception):
    def __init__(self, problem: FetchProblem, status: int | None = None) -> None:
        super().__init__(problem.value if status is None else f"{problem.value} {status}")
        self.problem = problem
        self.status = status


@dataclass(frozen=True, slots=True)
class Fetched:
    url: str  # after the redirects
    content_type: str  # media type in lower case, without parameters ("" if missing)
    charset: str | None
    body: bytes


@dataclass(frozen=True, slots=True)
class FetchLimits:
    max_bytes: int = PAGE_MAX_BYTES
    timeout: float = TIMEOUT_SECONDS
    deadline: float = DEADLINE_SECONDS
    max_redirects: int = MAX_REDIRECTS
    accept: str = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"
    allowed_hosts: frozenset[str] = field(default_factory=frozenset)
    # Refuse every host not in ``allowed_hosts`` (``blocked_address``), before resolving it.
    only_allowed_hosts: bool = False


def allowed_hosts_from_settings() -> frozenset[str]:
    raw = get_settings().import_allowed_hosts
    return frozenset(h.strip().lower() for h in raw.split(",") if h.strip())


def only_allowed_hosts_from_settings() -> bool:
    return get_settings().import_only_allowed_hosts


# --- addresses ------------------------------------------------------------------------

_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def is_public_address(text: str) -> bool:
    """True only for a globally routable unicast address."""
    try:
        address = ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        embedded = address.ipv4_mapped or address.sixtofour
        if embedded is None and address in _NAT64:
            embedded = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if embedded is None and address.teredo is not None:
            embedded = address.teredo[1]
        if embedded is not None and not is_public_address(str(embedded)):
            return False
    return bool(
        address.is_global
        and not address.is_multicast
        and not address.is_reserved
        and not address.is_loopback
        and not address.is_link_local
        and not address.is_private
        and not address.is_unspecified
    )


def system_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


@dataclass(frozen=True, slots=True)
class _Target:
    scheme: str
    host: str
    port: int
    path: str
    address: str


def _target(url: str, limits: FetchLimits, resolver: Resolver) -> _Target:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise FetchError(FetchProblem.invalid_url) from None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if scheme not in {"http", "https"} or not host:
        raise FetchError(FetchProblem.invalid_url)
    if parts.username is not None or parts.password is not None:
        raise FetchError(FetchProblem.invalid_url)
    port = port or (443 if scheme == "https" else 80)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    allowed = host in limits.allowed_hosts or f"{host}:{port}" in limits.allowed_hosts
    if limits.only_allowed_hosts and not allowed:
        raise FetchError(FetchProblem.blocked_address)
    try:
        addresses = list(resolver(host, port))
    except (OSError, UnicodeError):
        raise FetchError(FetchProblem.dns) from None
    if not addresses:
        raise FetchError(FetchProblem.dns)
    # Every address must be public: a name that also resolves to a LAN address is refused.
    if not allowed and not all(is_public_address(a) for a in addresses):
        raise FetchError(FetchProblem.blocked_address)
    return _Target(scheme, host, port, path, addresses[0])


# --- connection pinned to the checked address ---------------------------------------


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, target: _Target, timeout: float) -> None:
        super().__init__(target.host, target.port, timeout=timeout)
        self._address = target.address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, target: _Target, timeout: float) -> None:
        self._ssl_context = ssl.create_default_context()
        super().__init__(target.host, target.port, timeout=timeout, context=self._ssl_context)
        self._address = target.address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        try:
            self.sock = self._ssl_context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def _connection(target: _Target, timeout: float) -> http.client.HTTPConnection:
    if target.scheme == "https":
        return _PinnedHTTPSConnection(target, timeout)
    return _PinnedHTTPConnection(target, timeout)


def _media_type(header: str | None) -> tuple[str, str | None]:
    if not header:
        return "", None
    media, *params = header.split(";")
    charset = None
    for param in params:
        name, _, value = param.partition("=")
        if name.strip().lower() == "charset" and value.strip():
            charset = value.strip().strip("\"'")
    return media.strip().lower(), charset


def _read_limited(
    response: http.client.HTTPResponse,
    connection: http.client.HTTPConnection,
    limits: FetchLimits,
    started: float,
) -> bytes:
    """The body, at most ``max_bytes``, within the overall deadline.

    ``read1`` returns what one receive gives (``read(n)`` would wait for ``n`` bytes:
    a server sending one byte at a time would never hit the per-read timeout), and
    before every receive the socket timeout is cut to the time left.
    """
    declared = response.getheader("Content-Length")
    if declared is not None and declared.strip().isdigit() and int(declared) > limits.max_bytes:
        raise FetchError(FetchProblem.too_large)
    chunks: list[bytes] = []
    size = 0
    while True:
        remaining = limits.deadline - (time.monotonic() - started)
        if remaining <= 0:
            raise FetchError(FetchProblem.timeout)
        if connection.sock is not None:
            connection.sock.settimeout(min(limits.timeout, remaining))
        chunk = response.read1(_CHUNK)
        if not chunk:
            break
        size += len(chunk)
        if size > limits.max_bytes:
            raise FetchError(FetchProblem.too_large)
        chunks.append(chunk)
    return b"".join(chunks)


def _expire(connection: http.client.HTTPConnection, expired: threading.Event) -> None:
    """Deadline reached: wake up any blocked receive of ``connection``."""
    expired.set()
    sock = connection.sock
    if sock is not None:
        with contextlib.suppress(OSError):
            sock.shutdown(socket.SHUT_RDWR)


def fetch(url: str, limits: FetchLimits, resolver: Resolver | None = None) -> Fetched:
    """GET ``url`` with the checks above; raises ``FetchError``.

    ``resolver`` defaults to ``system_resolver``, looked up at every call (the tests
    replace it so that no real DNS query can happen).
    """
    resolve: Resolver = resolver or system_resolver
    started = time.monotonic()
    current = url
    for _ in range(limits.max_redirects + 1):
        target = _target(current, limits, resolve)
        remaining = limits.deadline - (time.monotonic() - started)
        if remaining <= 0:
            raise FetchError(FetchProblem.timeout)
        connection = _connection(target, min(limits.timeout, remaining))
        # Watchdog for the parts that read in many small steps (connection, TLS, headers):
        # at the deadline the socket is shut down, and the fetch fails with ``timeout``.
        expired = threading.Event()
        watchdog = threading.Timer(remaining, _expire, args=(connection, expired))
        watchdog.daemon = True
        watchdog.start()
        try:
            connection.request(
                "GET",
                target.path,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": limits.accept,
                    "Accept-Encoding": "identity",
                    "Accept-Language": "it,en;q=0.8",
                },
            )
            with connection.getresponse() as response:
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.getheader("Location")
                    if not location:
                        raise FetchError(FetchProblem.http_status, response.status)
                    current = urljoin(current, location.strip())
                    continue
                if not 200 <= response.status < 300:
                    raise FetchError(FetchProblem.http_status, response.status)
                media, charset = _media_type(response.getheader("Content-Type"))
                body = _read_limited(response, connection, limits, started)
                if expired.is_set():
                    raise FetchError(FetchProblem.timeout)
                return Fetched(url=current, content_type=media, charset=charset, body=body)
        except FetchError:
            if expired.is_set():
                raise FetchError(FetchProblem.timeout) from None
            raise
        except TimeoutError:
            raise FetchError(FetchProblem.timeout) from None
        except (OSError, http.client.HTTPException, ssl.SSLError, ValueError):
            if expired.is_set():
                raise FetchError(FetchProblem.timeout) from None
            raise FetchError(FetchProblem.connection) from None
        finally:
            watchdog.cancel()
            connection.close()
    raise FetchError(FetchProblem.too_many_redirects)
