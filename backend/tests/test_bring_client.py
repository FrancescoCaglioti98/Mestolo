"""The real Bring! client over ``bring-api`` (T43), against a fake Bring! on 127.0.0.1.

The fake server answers the few calls the library makes (login, account, list settings,
lists, batch update) in the shapes of Bring!'s REST API; it never leaves the machine. Each
failure of Bring! becomes a ``BringError`` with its reason: network, authentication,
strange answer.
"""

import asyncio
import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from aiohttp import web

from app.domain.bring import BringList
from app.services.bring import BringApiClient, BringError, BringItem, BringProblem

EMAIL = "owner@example.invalid"
PASSWORD = "the-right-password"
USER = "user-uuid"


@dataclass
class FakeBring:
    """State of the fake server: what it answers and what it received."""

    port: int = 0
    lists_body: str = json.dumps(
        {"lists": [{"listUuid": "list-home", "name": "Casa", "theme": "home"}]}
    )
    lists_status: int = 200
    received: list[dict[str, Any]] = field(default_factory=list)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/rest/"


def _routes(state: FakeBring) -> web.Application:
    async def auth(request: web.Request) -> web.Response:
        form = await request.post()
        if form.get("email") != EMAIL or form.get("password") != PASSWORD:
            error = {"message": "bad", "error": "unauthorized", "error_description": "no"}
            return web.json_response({**error, "errorcode": 401}, status=401)
        return web.json_response(
            {
                "uuid": USER,
                "publicUuid": "public-uuid",
                "bringListUUID": "list-home",
                "access_token": "token",
                "refresh_token": "refresh",
                "token_type": "Bearer",
                "expires_in": 3600,
            }
        )

    async def account(_request: web.Request) -> web.Response:
        return web.json_response(
            {
                "email": EMAIL,
                "emailVerified": True,
                "premiumConfiguration": {},
                "publicUserUuid": "public-uuid",
                "userLocale": {"language": "it", "country": "IT"},
                "userUuid": USER,
            }
        )

    async def settings(_request: web.Request) -> web.Response:
        language = [{"key": "listArticleLanguage", "value": "it-IT"}]
        return web.json_response(
            {
                "usersettings": [],
                "userlistsettings": [{"listUuid": "list-home", "usersettings": language}],
            }
        )

    async def lists(_request: web.Request) -> web.Response:
        return web.Response(
            text=state.lists_body, status=state.lists_status, content_type="application/json"
        )

    async def items(request: web.Request) -> web.Response:
        state.received.append({"list": request.match_info["list"], **(await request.json())})
        return web.Response(status=204)

    app = web.Application()
    app.router.add_post("/rest/v2/bringauth", auth)
    app.router.add_get(f"/rest/v2/bringusers/{USER}", account)
    app.router.add_get(f"/rest/bringusersettings/{USER}", settings)
    app.router.add_get(f"/rest/bringusers/{USER}/lists", lists)
    app.router.add_put("/rest/v2/bringlists/{list}/items", items)
    return app


@pytest.fixture
def fake_bring() -> Iterator[FakeBring]:
    """The fake Bring! in a thread with its own event loop, on a port chosen by the OS."""
    state = FakeBring()
    started = threading.Event()
    stop: list[asyncio.Event] = []

    async def serve() -> None:
        runner = web.AppRunner(_routes(state))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        state.port = runner.addresses[0][1]
        stop.append(asyncio.Event())
        started.set()
        await stop[0].wait()
        await runner.cleanup()

    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_until_complete, args=(serve(),), daemon=True)
    thread.start()
    assert started.wait(10), "the fake Bring! did not start"
    yield state
    loop.call_soon_threadsafe(stop[0].set)
    thread.join(10)
    loop.close()


def client(state: FakeBring, password: str = PASSWORD) -> BringApiClient:
    return BringApiClient(EMAIL, password, base_url=state.url, timeout=5)


def test_lists_and_items_reach_bring(fake_bring: FakeBring) -> None:
    assert client(fake_bring).lists() == [BringList(id="list-home", name="Casa")]

    items = [
        BringItem(name="Detersivo piatti", spec=""),
        BringItem(name="Flow T43 erbette", spec="circa 20 g"),
    ]
    client(fake_bring).add_items("list-home", items)

    [request] = fake_bring.received
    assert request["list"] == "list-home"
    changes = request["changes"]
    assert [(c["itemId"], c["spec"], c["operation"]) for c in changes] == [
        ("Detersivo piatti", "", "TO_PURCHASE"),
        ("Flow T43 erbette", "circa 20 g", "TO_PURCHASE"),
    ]
    assert all(c["uuid"] for c in changes)


def test_wrong_credentials_are_an_authentication_error(fake_bring: FakeBring) -> None:
    with pytest.raises(BringError) as error:
        client(fake_bring, password="wrong").lists()
    assert error.value.reason is BringProblem.auth
    assert fake_bring.received == []


def test_no_bring_at_the_address_is_a_network_error() -> None:
    unreachable = BringApiClient(EMAIL, PASSWORD, base_url="http://127.0.0.1:9/rest/", timeout=5)
    with pytest.raises(BringError) as error:
        unreachable.add_items("list-home", [BringItem(name="Pane", spec="")])
    assert error.value.reason is BringProblem.network


@pytest.mark.parametrize(
    ("status", "body"),
    [(200, "<html>not json</html>"), (200, '{"lists": [{"name": "Casa"}]}'), (500, "{}")],
    ids=["not-json", "missing-field", "server-error"],
)
def test_a_strange_answer_is_a_response_error(
    fake_bring: FakeBring, status: int, body: str
) -> None:
    fake_bring.lists_status, fake_bring.lists_body = status, body
    with pytest.raises(BringError) as error:
        client(fake_bring).lists()
    assert error.value.reason is BringProblem.response
