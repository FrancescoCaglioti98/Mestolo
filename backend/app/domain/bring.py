"""Bring! (T43, PIANO.md §4.12): which list of the account receives the shopping.

Pure rules, no I/O: the client of Bring! lives in ``app.services.bring``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class BringList:
    """A list of the Bring! account: ``id`` is Bring!'s ``listUuid``."""

    id: str
    name: str


class ListChoiceProblem(StrEnum):
    """Why no list can receive the shopping (error codes of ``docs/API.md``)."""

    # The account has no list at all.
    no_lists = "bring_no_lists"
    # Nothing chosen in the settings and the account has more than one list.
    not_chosen = "bring_list_not_chosen"
    # The chosen list is no longer in the account (deleted, or renamed when the setting
    # still holds a name typed before T43).
    not_found = "bring_list_not_found"


def choose_list(lists: Sequence[BringList], chosen: str | None) -> BringList | ListChoiceProblem:
    """The list that receives the shopping.

    ``chosen`` is the ``bring_list`` setting: the id of a list (chosen in the menu) or,
    for a value typed before T43, its name (case and spaces ignored). Nothing chosen:
    the only list of the account, if there is exactly one (no tap needed).
    """
    if not lists:
        return ListChoiceProblem.no_lists
    if chosen is None or not chosen.strip():
        return lists[0] if len(lists) == 1 else ListChoiceProblem.not_chosen
    for item in lists:
        if item.id == chosen:
            return item
    wanted = _name_key(chosen)
    for item in lists:
        if _name_key(item.name) == wanted:
            return item
    return ListChoiceProblem.not_found


def _name_key(name: str) -> str:
    return " ".join(name.casefold().split())
