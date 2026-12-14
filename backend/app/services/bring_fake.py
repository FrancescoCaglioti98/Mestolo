"""A fake Bring! account (T43), selected with ``MESTOLO_BRING_CLIENT=fake``.

For the E2E tests, ``flow_check`` and development only: it never touches the network.
It still needs ``BRING_EMAIL``/``BRING_PASSWORD`` (any value) to be selected, like the
real client, so the page shows "Invia a Bring!" exactly as with a real account.

The account has two lists: ``FAKE_HOME`` receives the items (kept in memory, in
``FakeBringClient.received``); ``FAKE_BROKEN`` fails like an unreachable Bring!
(``BringProblem.network``), so the E2E tests can show that an error changes nothing.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import ClassVar

from app.domain.bring import BringList
from app.services.bring import BringError, BringItem, BringProblem

FAKE_HOME = BringList(id="fake-home", name="Casa")
FAKE_BROKEN = BringList(id="fake-broken", name="Non risponde")


class FakeBringClient:
    """``BringClient`` without Bring!: two lists, one that works and one that fails."""

    #: Items received by each list since the process started (in the order sent).
    received: ClassVar[dict[str, list[BringItem]]] = {}

    def lists(self) -> list[BringList]:
        return [FAKE_HOME, FAKE_BROKEN]

    def add_items(self, list_id: str, items: Sequence[BringItem]) -> None:
        if list_id == FAKE_BROKEN.id:
            raise BringError(BringProblem.network)
        if list_id != FAKE_HOME.id:
            raise BringError(BringProblem.response)
        self.received.setdefault(list_id, []).extend(items)
