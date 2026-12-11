"""Plan tables (PIANO.md §3, "Piano").

A meal is "done" when it is a ``recipe`` slot, not ``skipped``, whose date is
before the client's "today", or that has ``cooked_at``: it is derived, never
stored (PIANO.md §3).
"""

import datetime as dt
from typing import Any

from sqlalchemy import Column, ForeignKey, Integer, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.base import json_list_column
from app.models.enums import SlotKind


class MealSlot(SQLModel, table=True):
    """One lunch or dinner. The 14 rows of a week are created when the week is read."""

    __tablename__ = "meal_slot"
    __table_args__ = (UniqueConstraint("date", "meal"),)

    id: int | None = Field(default=None, primary_key=True)
    date: dt.date
    # Meal (lunch|dinner).
    meal: str
    # SlotKind (empty|recipe|leftover|free|out).
    kind: str = SlotKind.EMPTY
    recipe_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("recipe.id", ondelete="SET NULL"), nullable=True, index=True
        ),
    )
    leftover_of_slot_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("meal_slot.id", ondelete="SET NULL"), nullable=True, index=True
        ),
    )
    # People at the table (default: the household_size setting, set by the service).
    people: int
    guest_names: list[str] = Field(default_factory=list, sa_column=json_list_column())
    # Servings to cook (default: people, set by the service).
    servings: int
    skipped: bool = False
    # Only when cooked with the cooking mode (PIANO.md §4.10).
    cooked_at: dt.datetime | None = None
    # "Proponimi" draft not accepted yet (PIANO.md §4.5).
    draft_recipe_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("recipe.id", ondelete="SET NULL"), nullable=True, index=True
        ),
    )
    # Positive reasons of the draft (codes + params, shape decided by T25).
    draft_reasons: list[Any] = Field(default_factory=list, sa_column=json_list_column())
    # Recipe ids discarded with "cambia" in the current round.
    draft_rejected: list[int] = Field(default_factory=list, sa_column=json_list_column())


class WeekWishes(SQLModel, table=True):
    """Wishes of one week (PIANO.md §4.4)."""

    __tablename__ = "week_wishes"

    id: int | None = Field(default=None, primary_key=True)
    # Monday of the week.
    week_start: dt.date = Field(unique=True)
    tags: list[str] = Field(default_factory=list, sa_column=json_list_column())
    words: list[str] = Field(default_factory=list, sa_column=json_list_column())
    # Catalog ids or free text (shape of the items decided by T23).
    ingredients_to_use: list[Any] = Field(default_factory=list, sa_column=json_list_column())


class MealCard(SQLModel, table=True):
    """State of the home card of a done meal (PIANO.md §4.9); expires 2 days after the meal."""

    __tablename__ = "meal_card"

    id: int | None = Field(default=None, primary_key=True)
    slot_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("meal_slot.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        )
    )
    answered_at: dt.datetime | None = None
    dismissed_at: dt.datetime | None = None


class MealDose(SQLModel, table=True):
    """The recipe of a meal as it was before a change of its lines or servings (D11).

    A done meal counts in the pantry with the recipe **as it was when it was cooked**
    (PIANO.md §0 D11, §4.8): before the recipe's lines or servings change (an edit, a
    correction of the recognition, the re-analysis at startup), the services write one
    row for each meal of the recipe that may already have been cooked with the old
    dose (``app.domain.pantry_uses.past_dose_certainty``). ``certain`` = the meal
    surely used this dose (the change came on a later day or after the cooking); a
    meal with no certain row may also have used a later version. The pantry reads the
    rows with ``recipe_id`` equal to the slot's recipe (docs/DECISIONI.md, FIX-12).
    """

    __tablename__ = "meal_dose"

    id: int | None = Field(default=None, primary_key=True)
    slot_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("meal_slot.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    recipe_id: int = Field(
        sa_column=Column(Integer, ForeignKey("recipe.id", ondelete="CASCADE"), nullable=False)
    )
    # ``recipe.servings`` of that version.
    recipe_servings: int
    # The ingredient lines of that version: the fields of ``ParsedLine``, in order.
    lines: list[Any] = Field(default_factory=list, sa_column=json_list_column())
    certain: bool
