"""Serving the compiled SPA (docs/API.md, "Servizio della SPA compilata")."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.types import ASGIApp, Message, Scope

from app.config import get_settings
from app.lifecycle import HookRegistry
from app.main import create_app
from app.spa import is_api_path

INDEX_HTML = '<!doctype html><html><body><div id="root"></div></body></html>'
ASSET_JS = "console.log('mestolo');"
SECRET = "do-not-serve-me"


@pytest.fixture
def site(tmp_path: Path) -> Path:
    """A fake ``frontend/dist`` plus a secret file next to it (outside the static folder)."""
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text(INDEX_HTML)
    (static / "assets" / "index-abc123.js").write_text(ASSET_JS)
    (static / "favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    (tmp_path / "secret.txt").write_text(SECRET)
    return static


def _client(monkeypatch: pytest.MonkeyPatch, static_dir: Path) -> Iterator[TestClient]:
    monkeypatch.setenv("MESTOLO_STATIC_DIR", str(static_dir))
    app = create_app(hook_registry=HookRegistry())
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, site: Path) -> Iterator[TestClient]:
    yield from _client(monkeypatch, site)


def _is_index(response_text: str) -> bool:
    return response_text == INDEX_HTML


def test_existing_file_is_served_with_its_content_type(client: TestClient) -> None:
    response = client.get("/assets/index-abc123.js")
    assert response.status_code == 200
    assert response.text == ASSET_JS
    content_type = response.headers["content-type"]
    assert content_type.startswith(("text/javascript", "application/javascript"))

    svg = client.get("/favicon.svg")
    assert svg.status_code == 200
    assert svg.headers["content-type"].startswith("image/svg+xml")


def test_root_serves_index(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert _is_index(response.text)
    assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/recipes/1", "/plan", "/shopping/list?x=1", "/apix", "/a/b/c/"])
def test_deep_link_serves_index(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert _is_index(response.text)
    assert response.headers["cache-control"] == "no-cache"


def test_head_on_deep_link_is_ok(client: TestClient) -> None:
    response = client.head("/recipes/1")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize("path", ["/api", "/api/", "/api/does-not-exist", "/api/no-such-area/1"])
def test_unknown_api_path_is_json_404_never_index(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": "Not Found"}


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_unknown_api_path_with_other_methods_is_json_404(client: TestClient, method: str) -> None:
    response = client.request(method, "/api/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_api_routes_take_precedence_over_the_spa(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    # A wrong method on an existing API route is still 405, not swallowed by the SPA.
    assert client.post("/api/health").status_code == 405


def test_non_get_on_spa_path_is_not_index(client: TestClient) -> None:
    response = client.post("/recipes/1")
    assert response.status_code == 405
    assert not _is_index(response.text)


@pytest.mark.parametrize(
    "path",
    [
        "/../secret.txt",
        "/assets/../../secret.txt",
        "/%2e%2e/secret.txt",
        "/assets/%2e%2e/%2e%2e/secret.txt",
        "/..%2fsecret.txt",
        "/%2e%2e%2fsecret.txt",
    ],
)
def test_no_path_traversal_outside_the_folder(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert SECRET not in response.text
    # Whatever the client does with "..", the answer is the SPA (or a refusal), never the file.
    assert response.status_code in (200, 404)
    if response.status_code == 200:
        assert _is_index(response.text)


def test_symlink_escaping_the_folder_is_not_followed(client: TestClient, site: Path) -> None:
    (site / "leak.txt").symlink_to(site.parent / "secret.txt")
    response = client.get("/leak.txt")
    assert SECRET not in response.text


def test_missing_folder_serves_only_api(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for client in _client(monkeypatch, tmp_path / "does-not-exist"):
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/recipes/1").status_code == 404
        assert client.get("/").status_code == 404


def test_folder_without_index_serves_only_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    static = tmp_path / "static"
    static.mkdir()
    (static / "app.js").write_text(ASSET_JS)
    for client in _client(monkeypatch, static):
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/app.js").status_code == 404
        assert client.get("/recipes/1").status_code == 404


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/api", True),
        ("/api/", True),
        ("/api/health", True),
        ("api/x", True),
        ("/apix", False),
        ("/", False),
        ("/recipes/api", False),
    ],
)
def test_is_api_path(path: str, expected: bool) -> None:
    assert is_api_path(path) is expected


def test_static_dir_setting(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("MESTOLO_STATIC_DIR", raising=False)
    # Relative to backend/ (the working directory), already ignored by git.
    assert get_settings().static_dir == Path("static")
    get_settings.cache_clear()
    monkeypatch.setenv("MESTOLO_STATIC_DIR", str(tmp_path))
    assert get_settings().static_dir == tmp_path


# --- raw ASGI requests: paths that an HTTP client would normalise ----------------------


async def _raw_get(app: ASGIApp, path: str) -> tuple[int, bytes]:
    """Send a GET with an untouched path straight to the ASGI app.

    httpx normalises ``..`` in URLs before sending them, so the client-level traversal test
    may never deliver a literal ``..`` to the server: this helper does.
    """
    messages: list[Message] = []
    request_sent = False
    response_done = asyncio.Event()

    async def receive() -> Message:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        # Responses may listen for a disconnect: it comes only after the full response.
        await response_done.wait()
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        messages.append(message)
        if message["type"] == "http.response.body" and not message.get("more_body", False):
            response_done.set()

    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8", errors="surrogateescape"),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }
    await app(scope, receive, send)
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status, body


@pytest.mark.parametrize(
    "raw_path",
    [
        "/../secret.txt",
        "/assets/../../secret.txt",
        "/assets/../../../secret.txt",
        "/./../secret.txt",
    ],
)
def test_no_path_traversal_with_a_raw_path(client: TestClient, raw_path: str) -> None:
    status, body = asyncio.run(_raw_get(client.app, raw_path))
    assert SECRET not in body.decode()
    assert status in (200, 404)
    if status == 200:
        assert _is_index(body.decode())


def test_null_byte_in_path_is_not_a_server_error(client: TestClient) -> None:
    status, body = asyncio.run(_raw_get(client.app, "/assets/index-abc123.js\x00.txt"))
    assert status in (200, 404)
    assert SECRET not in body.decode()


@pytest.mark.parametrize("path", ["/a.b", "/assets/missing-old-build.js", "/recipes/1.json"])
def test_dotted_paths_that_are_not_files_serve_index(client: TestClient, path: str) -> None:
    # The contract: any non-/api path that is not an existing file gets index.html.
    response = client.get(path)
    assert response.status_code == 200
    assert _is_index(response.text)
