"""Bring! (T43, PIANO.md §4.12, D2): ``/api/bring``.

Thin router over ``app.services.bring``. Without the credentials in the environment
every route answers ``404 bring_not_configured`` (and ``GET /api/settings`` says
``bring_available: false``: the page shows no button). A failure of Bring! is a ``502
bring_failed`` with the reason; nothing in Mestolo changes. Contract in ``docs/API.md``
("Bring! (T43)").
"""

from __future__ import annotations

from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.recipes import Today
from app.db import SessionDep
from app.domain.bring import BringList
from app.services import bring as service
from app.services.bring import BringClient, BringError, OutgoingItem, SendError

router = APIRouter(tags=["bring"])

#: Most items one send accepts (a shopping list is never this long).
MAX_ITEMS = 500


def bring_client_dependency() -> BringClient | None:
    """The Bring! client of the account in the environment (replaced in the tests)."""
    return service.make_client()


BringClientDep = Annotated[BringClient | None, Depends(bring_client_dependency)]


def _fail(status_code: int, code: str, params: dict[str, object] | None = None) -> NoReturn:
    detail: dict[str, object] = {"code": code}
    if params:
        detail["params"] = params
    raise HTTPException(status_code=status_code, detail=detail)


def _configured(client: BringClient | None) -> BringClient:
    if client is None:
        _fail(status.HTTP_404_NOT_FOUND, "bring_not_configured")
    return client


def _bring_failed(error: BringError) -> NoReturn:
    _fail(status.HTTP_502_BAD_GATEWAY, "bring_failed", {"reason": error.reason.value})


class BringListOut(BaseModel):
    id: str
    name: str

    @classmethod
    def of(cls, item: BringList) -> BringListOut:
        return cls(id=item.id, name=item.name)


class BringListsOut(BaseModel):
    lists: list[BringListOut]


class OutgoingItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    spec: str = Field(default="", max_length=200)

    @field_validator("name", "spec")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class SendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[OutgoingItemIn] = Field(min_length=1, max_length=MAX_ITEMS)

    @field_validator("items")
    @classmethod
    def _unique_keys(cls, items: list[OutgoingItemIn]) -> list[OutgoingItemIn]:
        if len({item.key for item in items}) != len(items):
            raise ValueError("repeated key")
        if any(not item.name for item in items):
            raise ValueError("empty name")
        return items


class SendOut(BaseModel):
    sent: int
    list: BringListOut


@router.get("/bring/lists")
def get_lists(client: BringClientDep) -> BringListsOut:
    """The lists of the account (the menu chooses where the shopping goes)."""
    try:
        lists = _configured(client).lists()
    except BringError as error:
        _bring_failed(error)
    return BringListsOut(lists=[BringListOut.of(item) for item in lists])


@router.post("/bring/send")
def send(body: SendIn, today: Today, session: SessionDep, client: BringClientDep) -> SendOut:
    """ "Invia a Bring!": the items to buy of ``today`` go to the chosen list."""
    configured = _configured(client)
    items = [OutgoingItem(key=item.key, name=item.name, spec=item.spec) for item in body.items]
    try:
        target = service.send_list(session, today, items, configured)
    except SendError as error:
        _fail(error.status, error.code, error.params)
    except BringError as error:
        _bring_failed(error)
    return SendOut(sent=len(items), list=BringListOut.of(target))
