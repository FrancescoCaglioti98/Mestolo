"""Cooking outside the plan (T52, PIANO.md §4.10).

A meal of the plan cooked with the cooking mode only gets ``meal_slot.cooked_at``. A
"Cucina ora" of a recipe that is not in the plan has no slot: it is one row here. It
counts as a use for the pantry (``source="cooking"``) and as a cooking in the recipe's
statistics; its final card (the same card as the home's) keeps its state here too.
"""

import datetime as dt
from typing import Any

from sqlalchemy import Column, ForeignKey, Integer
from sqlmodel import Field, SQLModel

from app.models.base import json_list_column


class CookingSession(SQLModel, table=True):
    __tablename__ = "cooking_session"

    id: int | None = Field(default=None, primary_key=True)
    recipe_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("recipe.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    # The client's day of the cooking.
    date: dt.date = Field(index=True)
    cooked_at: dt.datetime
    # Servings actually cooked.
    servings: int
    # The recipe's dose when it was cooked (D11): ``recipe.servings`` and the ingredient
    # lines (the fields of ``ParsedLine``, in order). Later changes of the recipe do not
    # change what this cooking used.
    recipe_servings: int
    lines: list[Any] = Field(default_factory=list, sa_column=json_list_column())
    # The verdict of the final card (a ``rating`` without slot), if any.
    rating_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("rating.id", ondelete="SET NULL"), nullable=True),
    )
    # The ✕ of the final card.
    dismissed_at: dt.datetime | None = None
