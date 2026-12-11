"""Shopping tables (PIANO.md §3, "Spesa").

The list itself is never stored: it is derived at every read (PIANO.md §4.6).
Only what the user adds or changes is saved: manual items, the cart of the day,
the order of the aisles and the items moved to another aisle.
"""

import datetime as dt

from sqlalchemy import Column, ForeignKey, Integer
from sqlmodel import Field, SQLModel

from app.models.base import utcnow

# Starting aisles in their starting order (PIANO.md §3). The migration 0001 inserts
# them with position 0, 1, ...; afterwards the order lives only in the ``aisle``
# table (the user reorders it). tests/test_migrations.py checks the two agree.
DEFAULT_AISLES: tuple[str, ...] = (
    "produce",
    "bakery",
    "meat",
    "fish",
    "dairy",
    "deli",
    "frozen",
    "pantry",
    "spices",
    "drinks",
    "household",
    "other",
)


class Aisle(SQLModel, table=True):
    __tablename__ = "aisle"

    key: str = Field(primary_key=True)
    position: int


class AisleOverride(SQLModel, table=True):
    """An item moved to another aisle stays there (PIANO.md §4.6)."""

    __tablename__ = "aisle_override"

    item_key: str = Field(primary_key=True)
    aisle: str = Field(foreign_key="aisle.key")


class ShoppingManualItem(SQLModel, table=True):
    __tablename__ = "shopping_manual_item"

    id: int | None = Field(default=None, primary_key=True)
    label: str
    ingredient_id: str | None = None
    aisle: str = Field(foreign_key="aisle.key")
    created_at: dt.datetime = Field(default_factory=utcnow)
    done_at: dt.datetime | None = None


class ShoppingCart(SQLModel, table=True):
    """Items ticked on ``date``, shown struck through in "Nel carrello" until the day ends."""

    __tablename__ = "shopping_cart"

    id: int | None = Field(default=None, primary_key=True)
    item_key: str
    date: dt.date = Field(index=True)
    # The purchase event created by the tick (removed by "annulla").
    pantry_event_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("pantry_event.id", ondelete="SET NULL"), nullable=True
        ),
    )
