"""Bring! API (T43, ``docs/API.md`` "Bring! (T43)", PIANO.md §4.12, D2).

The client of Bring! is replaced by a recording fake (``dependency_overrides``): no test
calls Bring!. Acceptance criteria of T43 checked here: an error of Bring! (network,
authentication, strange answer) breaks nothing (``502`` with the reason, the list stays
as it was); without credentials there is nothing to show (``bring_available`` false,
``404 bring_not_configured``). The real client over ``bring-api`` is tested in
``test_bring_client.py``; the page (button, explanation line) in the frontend.
"""

import datetime as dt
import logging
from collections.abc import Iterator, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.api.bring import bring_client_dependency
from app.config import get_settings
from app.db import get_engine
from app.domain.bring import BringList
from app.models.pantry import PantryEvent
from app.services.bring import (
    BringApiClient,
    BringError,
    BringItem,
    BringProblem,
    make_client,
)
from app.services.bring_fake import FAKE_BROKEN, FAKE_HOME, FakeBringClient
from tests.recipes_helpers import create_recipe

MON = dt.date(2026, 12, 14)
WED = MON + dt.timedelta(days=2)
HOME = BringList(id="list-home", name="Casa")
WORK = BringList(id="list-work", name="Ufficio")


class RecordingBring:
    """A Bring! account in memory: its lists, what it received, an optional failure."""

    def __init__(self, lists: Sequence[BringList] = (HOME, WORK)) -> None:
        self.account_lists = list(lists)
        self.received: list[tuple[str, list[BringItem]]] = []
        self.failure: BringProblem | None = None

    def lists(self) -> list[BringList]:
        if self.failure is not None:
            raise BringError(self.failure)
        return list(self.account_lists)

    def add_items(self, list_id: str, items: Sequence[BringItem]) -> None:
        if self.failure is not None:
            raise BringError(self.failure)
        self.received.append((list_id, list(items)))


@pytest.fixture
def bring(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[RecordingBring]:
    """Credentials in the environment and the recording fake as the client."""
    monkeypatch.setenv("BRING_EMAIL", "owner@example.invalid")
    monkeypatch.setenv("BRING_PASSWORD", "not-a-real-password")
    fake = RecordingBring()
    app = client.app
    app.dependency_overrides[bring_client_dependency] = lambda: fake  # type: ignore[attr-defined]
    yield fake
    app.dependency_overrides.clear()  # type: ignore[attr-defined]


def shopping(client: TestClient) -> dict[str, Any]:
    response = client.get(f"/api/shopping?today={MON}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def items_to_buy(data: dict[str, Any]) -> list[dict[str, Any]]:
    """What the page sends: "Controlla" without an answer, then to buy (docs/API.md)."""
    return [*data["check"], *(item for group in data["aisles"] for item in group["items"])]


def outgoing(data: dict[str, Any]) -> list[dict[str, str]]:
    """The request body of the page: the key with a name and a spec written by the client."""
    return [
        {"key": item["key"], "name": item["label"].capitalize(), "spec": f"spec {item['key']}"}
        for item in items_to_buy(data)
    ]


def send(client: TestClient, items: list[dict[str, str]]) -> Any:
    return client.post(f"/api/bring/send?today={MON}", json={"items": items})


def plan_risotto(client: TestClient) -> None:
    """Risotto on Wednesday: zucchine (fresh, to buy), riso and sale (never seen, "Controlla")."""
    recipe = create_recipe(
        client,
        title="Risotto alle zucchine",
        servings=2,
        ingredients_text="600 g di zucchine\n300 g di riso\nsale q.b.",
    )
    slots = client.get(f"/api/plan?today={MON}&week={MON}").json()["slots"]
    slot = next(s for s in slots if s["date"] == WED.isoformat() and s["meal"] == "dinner")
    body = {"recipe_id": recipe["id"], "people": 2, "servings": 2}
    assert client.patch(f"/api/plan/slots/{slot['id']}?today={MON}", json=body).status_code == 200
    manual = client.post(f"/api/shopping/manual?today={MON}", json={"label": "Detersivo piatti"})
    assert manual.status_code == 201, manual.text


def pantry_events() -> list[PantryEvent]:
    with Session(get_engine()) as session:
        return list(session.exec(select(PantryEvent)))


# --- sending -----------------------------------------------------------------------------


def test_send_adds_the_items_to_buy_and_the_unanswered_check_ones_to_the_chosen_list(
    client: TestClient, bring: RecordingBring
) -> None:
    plan_risotto(client)
    client.patch("/api/settings", json={"bring_list": WORK.id})
    before = shopping(client)
    keys = [item["key"] for item in items_to_buy(before)]
    # §4.12: to buy (zucchine, the manual item) and "Controlla" without an answer (riso).
    assert {"zucchini", "rice", "detersivo piatti"} <= set(keys)
    assert {item["key"] for item in before["check"]} >= {"rice"}

    response = send(client, outgoing(before))

    assert response.status_code == 200, response.text
    assert response.json() == {"sent": len(keys), "list": {"id": WORK.id, "name": "Ufficio"}}
    [(list_id, items)] = bring.received
    assert list_id == WORK.id
    assert [(item.name, item.spec) for item in items] == [
        (body["name"], body["spec"]) for body in outgoing(before)
    ]
    # One way: Mestolo itself does not change (no event, same list).
    assert shopping(client) == before
    assert pantry_events() == []


def test_an_answered_check_item_is_sent_only_if_it_is_to_buy(
    client: TestClient, bring: RecordingBring
) -> None:
    plan_risotto(client)
    client.patch("/api/settings", json={"bring_list": HOME.id})
    answer = client.post(f"/api/shopping/check?today={MON}", json={"key": "rice", "answer": "have"})
    assert answer.status_code == 201, answer.text
    data = shopping(client)
    assert "rice" not in {item["key"] for item in items_to_buy(data)}
    assert send(client, outgoing(data)).status_code == 200
    assert bring.received[0][0] == HOME.id
    assert "Riso" not in {item.name for item in bring.received[0][1]}


def test_a_list_changed_since_the_page_was_read_sends_nothing(
    client: TestClient, bring: RecordingBring
) -> None:
    plan_risotto(client)
    items = outgoing(shopping(client))

    missing = send(client, items[1:])  # an item of the list left out
    extra = send(client, [*items, {"key": "caviar", "name": "Caviale", "spec": ""}])

    for response in (missing, extra):
        assert response.status_code == 409, response.text
        assert response.json()["detail"] == {"code": "shopping_list_changed"}
    assert bring.received == []


@pytest.mark.parametrize(
    "items",
    [
        [],
        [{"key": "zucchini", "name": "Zucchine"}, {"key": "zucchini", "name": "Zucchine"}],
        [{"key": "zucchini", "name": "   "}],
    ],
    ids=["empty", "repeated-key", "blank-name"],
)
def test_invalid_bodies_are_refused(
    client: TestClient, bring: RecordingBring, items: list[dict[str, str]]
) -> None:
    assert send(client, items).status_code == 422
    assert bring.received == []


# --- errors of Bring! break nothing -------------------------------------------------------


@pytest.mark.parametrize("problem", list(BringProblem))
def test_an_error_of_bring_is_a_message_and_the_list_stays_as_it_was(
    client: TestClient, bring: RecordingBring, problem: BringProblem
) -> None:
    plan_risotto(client)
    client.patch("/api/settings", json={"bring_list": HOME.id})
    before = shopping(client)
    bring.failure = problem

    response = send(client, outgoing(before))

    assert response.status_code == 502
    assert response.json()["detail"] == {"code": "bring_failed", "params": {"reason": problem}}
    assert shopping(client) == before
    assert pantry_events() == []
    # The list of Mestolo keeps working: a tick still goes to the pantry.
    tick = client.post(f"/api/shopping/cart?today={MON}", json={"key": "zucchini"})
    assert tick.status_code == 201, tick.text
    lists = client.get("/api/bring/lists")
    assert lists.status_code == 502 and lists.json()["detail"]["params"] == {"reason": problem}


def test_without_a_chosen_list_the_only_list_of_the_account_is_used(
    client: TestClient, bring: RecordingBring
) -> None:
    plan_risotto(client)
    items = outgoing(shopping(client))
    assert send(client, items).json()["detail"] == {"code": "bring_list_not_chosen"}

    bring.account_lists = [HOME]
    assert send(client, items).json()["list"] == {"id": HOME.id, "name": "Casa"}


def test_a_chosen_list_that_is_gone_is_an_error_and_sends_nothing(
    client: TestClient, bring: RecordingBring
) -> None:
    plan_risotto(client)
    client.patch("/api/settings", json={"bring_list": "list-deleted"})
    response = send(client, outgoing(shopping(client)))
    assert response.status_code == 400
    assert response.json()["detail"] == {"code": "bring_list_not_found"}
    assert bring.received == []


def test_lists_of_the_account(client: TestClient, bring: RecordingBring) -> None:
    response = client.get("/api/bring/lists")
    assert response.status_code == 200
    assert response.json() == {
        "lists": [{"id": "list-home", "name": "Casa"}, {"id": "list-work", "name": "Ufficio"}]
    }


# --- without credentials there is nothing ------------------------------------------------


@pytest.mark.parametrize("credentials", [{}, {"BRING_EMAIL": "owner@example.invalid"}])
def test_without_credentials_there_is_no_bring(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, credentials: dict[str, str]
) -> None:
    for name, value in credentials.items():
        monkeypatch.setenv(name, value)
    plan_risotto(client)
    before = shopping(client)

    assert client.get("/api/settings").json()["bring_available"] is False
    assert make_client() is None
    lists = client.get("/api/bring/lists")
    sent = send(client, outgoing(before))
    for response in (lists, sent):
        assert response.status_code == 404
        assert response.json()["detail"] == {"code": "bring_not_configured"}
    assert shopping(client) == before


def test_the_client_follows_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BRING_EMAIL", "owner@example.invalid")
    monkeypatch.setenv("BRING_PASSWORD", "not-a-real-password")
    assert isinstance(make_client(), BringApiClient)
    monkeypatch.setenv("MESTOLO_BRING_CLIENT", "fake")
    get_settings.cache_clear()
    assert isinstance(make_client(), FakeBringClient)


def test_the_fake_account_receives_on_one_list_and_fails_on_the_other() -> None:
    fake = FakeBringClient()
    item = BringItem(name="Zucchine", spec="circa 600 g")
    fake.add_items(FAKE_HOME.id, [item])
    assert FakeBringClient.received[FAKE_HOME.id][-1] == item
    with pytest.raises(BringError) as error:
        fake.add_items(FAKE_BROKEN.id, [item])
    assert error.value.reason is BringProblem.network


def test_the_credentials_never_appear_in_answers_or_logs(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The real client against an address where nothing listens: a network error."""
    password = "s3cret-Bring-password"
    monkeypatch.setenv("BRING_EMAIL", "owner@example.invalid")
    monkeypatch.setenv("BRING_PASSWORD", password)
    unreachable = BringApiClient("owner@example.invalid", password, base_url="http://127.0.0.1:9/")
    client.app.dependency_overrides[bring_client_dependency] = lambda: unreachable  # type: ignore[attr-defined]
    caplog.set_level(logging.DEBUG)
    try:
        responses = [client.get("/api/bring/lists"), client.get("/api/settings")]
    finally:
        client.app.dependency_overrides.clear()  # type: ignore[attr-defined]
    assert responses[0].json()["detail"] == {
        "code": "bring_failed",
        "params": {"reason": "network"},
    }
    for text in [*(r.text for r in responses), caplog.text, repr(unreachable)]:
        assert password not in text
        assert "owner@example.invalid" not in text
