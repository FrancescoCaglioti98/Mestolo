"""Bring! client and "Invia a Bring!" (T43, PIANO.md §4.12, D2).

One-way: Mestolo only **adds** the items to buy to a list of the Bring! account; what is
ticked in Bring! never comes back (the pantry is updated with "Ho fatto la spesa", D1).
Best effort: Bring! has no official API (the unofficial library ``bring-api`` is used),
so every failure becomes a ``BringError`` with a reason and nothing in Mestolo changes.

- **Credentials only from the environment** (``BRING_EMAIL``, ``BRING_PASSWORD``): never
  stored, logged or returned. Without them there is no client (``make_client`` → ``None``)
  and the routes answer ``404 bring_not_configured``.
- **Injectable client** (``BringClient``): the API routes get it from a FastAPI
  dependency, replaced in the tests. ``MESTOLO_BRING_CLIENT=fake`` selects
  ``app.services.bring_fake.FakeBringClient`` (E2E tests, ``flow_check``, development):
  the real Bring! is never called there.
- The client is **synchronous** for its callers: the real one runs the asynchronous
  library in its own event loop (``asyncio.run``) inside the worker thread of the route,
  with a fresh session and a fresh login at every call (two calls per send at most).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, TypeVar

import aiohttp
from bring_api import (
    Bring,
    BringAuthException,
    BringItemOperation,
    BringRequestException,
)
from bring_api import BringItem as LibraryItem
from sqlmodel import Session
from yarl import URL

from app.config import BRING_CREDENTIALS, bring_configured, get_settings
from app.domain.bring import BringList, ListChoiceProblem, choose_list
from app.services.settings import read_settings
from app.services.shopping import read_list

_LOGGER = logging.getLogger(__name__)

#: Whole time of one call to Bring! (login included), in seconds.
TIMEOUT_SECONDS = 15.0

T = TypeVar("T")


class BringProblem(StrEnum):
    """Why Bring! did not answer as expected (``params.reason`` of ``bring_failed``)."""

    # Bring! could not be reached (no network, DNS, timeout, connection refused).
    network = "network"
    # Bring! refused the credentials.
    auth = "auth"
    # Bring! answered, but with an error status or something that cannot be read.
    response = "response"


class BringError(Exception):
    """A call to Bring! failed. ``reason`` says why; never carries a secret."""

    def __init__(self, reason: BringProblem) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class BringItem:
    """One item sent to Bring!: the name and the specification ("circa 20 g")."""

    name: str
    spec: str


class BringClient(Protocol):
    """What Mestolo asks Bring!: the lists of the account, and adding items to one."""

    def lists(self) -> list[BringList]:
        """The lists of the account. Raises ``BringError``."""
        ...

    def add_items(self, list_id: str, items: Sequence[BringItem]) -> None:
        """Add ``items`` to the list ``list_id`` ("to buy"). Raises ``BringError``."""
        ...


def make_client() -> BringClient | None:
    """The client of the configured Bring! account, or ``None`` without credentials."""
    if not bring_configured():
        return None
    if get_settings().bring_client == "fake":
        from app.services.bring_fake import FakeBringClient

        return FakeBringClient()
    email, password = (os.environ[name].strip() for name in BRING_CREDENTIALS)
    return BringApiClient(email, password)


# --- the real client (bring-api) -------------------------------------------------------


class BringApiClient:
    """``BringClient`` over the unofficial library ``bring-api`` (asynchronous, aiohttp).

    ``base_url`` replaces Bring!'s address: only for the tests, which run a fake Bring!
    on 127.0.0.1 (never the network).
    """

    def __init__(
        self,
        email: str,
        password: str,
        *,
        base_url: str | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._email = email
        self._password = password
        self._base_url = base_url
        self._timeout = timeout

    def __repr__(self) -> str:  # never the credentials, even in a traceback
        return "BringApiClient()"

    def lists(self) -> list[BringList]:
        async def action(bring: Bring) -> list[BringList]:
            response = await bring.load_lists()
            return [BringList(id=item.listUuid, name=item.name) for item in response.lists]

        return self._run(action)

    def add_items(self, list_id: str, items: Sequence[BringItem]) -> None:
        changes = [
            LibraryItem(itemId=item.name, spec=item.spec, uuid=str(uuid.uuid4())) for item in items
        ]

        async def action(bring: Bring) -> None:
            await bring.batch_update_list(list_id, changes, BringItemOperation.ADD)

        self._run(action)

    def _run(self, action: Callable[[Bring], Awaitable[T]]) -> T:
        try:
            return asyncio.run(self._call(action))
        except Exception as error:
            reason = _problem_of(error)
            # The type only: the messages of the library may quote the server's answer.
            _LOGGER.warning("Bring! call failed (%s): %s", reason.value, type(error).__name__)
            raise BringError(reason) from None

    async def _call(self, action: Callable[[Bring], Awaitable[T]]) -> T:
        timeout = aiohttp.ClientTimeout(total=self._timeout)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            bring = Bring(session, self._email, self._password)
            if self._base_url is not None:
                bring.url = URL(self._base_url)
            await bring.login()
            return await action(bring)


def _problem_of(error: BaseException) -> BringProblem:
    """The reason of a failure of the library, looking through the chained causes.

    The library wraps the errors of its login steps (e.g. ``BringTranslationException``
    around a ``BringRequestException``), so the first meaningful cause wins.
    """
    seen: BaseException | None = error
    while seen is not None:
        if isinstance(seen, BringAuthException):
            return BringProblem.auth
        if isinstance(seen, BringRequestException):
            cause = seen.__cause__
            if isinstance(cause, aiohttp.ClientResponseError):
                return BringProblem.response
            return BringProblem.network
        if isinstance(seen, aiohttp.ClientResponseError):
            return BringProblem.response
        if isinstance(seen, TimeoutError | aiohttp.ClientError | OSError):
            return BringProblem.network
        seen = seen.__cause__
    return BringProblem.response


# --- "Invia a Bring!" ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OutgoingItem:
    """An item of the request: the list key and its texts in the language of the UI."""

    key: str
    name: str
    spec: str


class SendError(Exception):
    """The request cannot be sent (codes and params of ``docs/API.md``)."""

    def __init__(self, status: int, code: str, params: dict[str, object] | None = None) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.params = params or {}


def choose_account_list(client: BringClient, chosen: str | None) -> BringList:
    """The list of the account that receives the shopping. Raises ``BringError``/``SendError``."""
    choice = choose_list(client.lists(), chosen)
    if isinstance(choice, ListChoiceProblem):
        raise SendError(400, choice.value)
    return choice


def send_list(
    session: Session, today: dt.date, items: Sequence[OutgoingItem], client: BringClient
) -> BringList:
    """Send the items to buy of ``today`` to the chosen list; return that list.

    The client writes the texts (name and "circa 20 g" in the language of the UI, the
    same formatting as the page), the server decides **what** goes: the keys must be
    exactly ``ShoppingList.items_to_buy`` (to buy + "Controlla" without an answer,
    §4.7, §4.12), otherwise ``409 shopping_list_changed`` and nothing is sent. Nothing
    is written in Mestolo, whatever Bring! answers.
    """
    expected = {item.key for item in read_list(session, today).shopping.items_to_buy}
    given = {item.key for item in items}
    if given != expected:
        raise SendError(409, "shopping_list_changed")
    target = choose_account_list(client, read_settings(session).bring_list)
    client.add_items(target.id, [BringItem(name=item.name, spec=item.spec) for item in items])
    return target
