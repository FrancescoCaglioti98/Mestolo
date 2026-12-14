"""Pantry tables (PIANO.md §3, "Dispensa").

The state of the pantry is computed from the events plus the uses derived from
the plan (``app/domain/pantry.py``, PIANO.md §4.8): no stored quantity has to
be kept aligned by hand. The estimate's constants (e.g. the initial margin)
live only in ``app/domain/pantry.py``: the service sets ``margin`` when it
creates a product, so the table has no default for it.
"""

import datetime as dt

from sqlalchemy import Index
from sqlmodel import Field, SQLModel

from app.models.enums import StockState


class PantryProduct(SQLModel, table=True):
    __tablename__ = "pantry_product"

    id: int | None = Field(default=None, primary_key=True)
    # Ingredient id or normalized label.
    item_key: str = Field(unique=True)
    # ProductKind (fresh|long_life): from the catalog, changeable by the user.
    kind: str
    is_stock: bool = False
    # StockState (ok|running_low|finished).
    stock_state: str = StockState.OK
    margin: float
    expires_on: dt.date | None = None
    # Unit (g|ml|piece).
    unit: str


class PantryEvent(SQLModel, table=True):
    __tablename__ = "pantry_event"
    __table_args__ = (Index("ix_pantry_event_item_key_at", "item_key", "at"),)

    id: int | None = Field(default=None, primary_key=True)
    item_key: str
    # PantryEventType (purchase|have|to_buy|finished|running_low|enough|manual_set|
    # fresh_finished|fresh_uncertain).
    type: str
    # In the unit of the product.
    amount: float | None = None
    at: dt.datetime
    # PantryEventSource (list|bulk|barcode|manual|card|check|question).
    source: str
    # The product's fields before this event, when the event changed them (an answer
    # that calibrates the margin or a "finished" that removes the expiry date): undoing
    # the event puts them back (FIX-14). NULL for the events that change nothing.
    margin_before: float | None = None
    expires_on_before: dt.date | None = None


class Product(SQLModel, table=True):
    """Local cache of Open Food Facts (PIANO.md §4.11)."""

    __tablename__ = "product"

    barcode: str = Field(primary_key=True)
    name: str
    package_amount: float | None = None
    package_unit: str | None = None
    ingredient_id: str | None = None
    fetched_at: dt.datetime
