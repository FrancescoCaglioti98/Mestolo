"""Shared column helpers for the tables."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Column, text
from sqlalchemy.ext.mutable import MutableList


def utcnow() -> datetime:
    """Current time, timezone-aware (UTC). Use it for timestamps, never ``datetime.now()``."""
    return datetime.now(UTC)


def json_list_column(**kwargs: Any) -> Column[Any]:
    """A NOT NULL JSON list column whose in-place changes are tracked.

    ``MutableList`` tracks ``append``, ``remove``, item assignment, etc. on the
    list itself; changes *inside* a nested dict of the list are not tracked:
    reassign the item (``slot.reasons[0] = {...}``) or the whole list.
    A new Column is returned at each call (a Column belongs to one table).
    """
    return Column(
        MutableList.as_mutable(JSON()),
        nullable=False,
        server_default=text("'[]'"),
        **kwargs,
    )
