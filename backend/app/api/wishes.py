"""Wishes of the week API (T23, PIANO.md §4.4): ``/api/wishes``.

Thin router over ``app.services.wishes`` (rules in ``app.domain.wishes``). Every route
needs the client's ``?today=YYYY-MM-DD``: it decides the automatic ingredients to use
derived from the pantry. Contract in ``docs/API.md`` ("Voglie").
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.recipes import Today
from app.db import SessionDep
from app.domain.plan import week_start
from app.domain.recipes import MAX_TAG_LENGTH, MAX_TAGS, clean_tags
from app.domain.wishes import (
    MAX_INGREDIENT_TEXT,
    MAX_INGREDIENTS,
    MAX_WORD_LENGTH,
    MAX_WORDS,
    clean_text,
    clean_words,
)
from app.services import wishes as service
from app.services.plan import PlanError, check_week
from app.services.wishes import IngredientIn, IngredientView, WishesError, WishesView

router = APIRouter(tags=["wishes"])

Week = Annotated[dt.date | None, Query(description="Monday of the week (default: today's)")]


# --- schemas ---------------------------------------------------------------------------


class IngredientOut(BaseModel):
    key: str
    ingredient_id: str | None
    text: str
    name_it: str
    name_en: str

    @classmethod
    def of(cls, view: IngredientView) -> IngredientOut:
        return cls(
            key=view.key,
            ingredient_id=view.ingredient_id,
            text=view.text,
            name_it=view.name_it,
            name_en=view.name_en,
        )


class PantryIngredientOut(IngredientOut):
    reason: str
    until: dt.date

    @classmethod
    def of(cls, view: IngredientView) -> PantryIngredientOut:
        assert view.reason is not None and view.until is not None
        return cls(**IngredientOut.of(view).model_dump(), reason=view.reason, until=view.until)


class WishesOut(BaseModel):
    week_start: dt.date
    tags: list[str]
    words: list[str]
    ingredients: list[IngredientOut]
    from_pantry: list[PantryIngredientOut]

    @classmethod
    def of(cls, view: WishesView) -> WishesOut:
        return cls(
            week_start=view.week_start,
            tags=list(view.tags),
            words=list(view.words),
            ingredients=[IngredientOut.of(item) for item in view.ingredients],
            from_pantry=[PantryIngredientOut.of(item) for item in view.from_pantry],
        )


class IngredientInBody(BaseModel):
    """One ingredient to use: a catalog id **or** a text."""

    model_config = ConfigDict(extra="forbid")

    ingredient_id: str | None = Field(default=None, min_length=1)
    text: str | None = None

    @field_validator("text")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_text(value)
        if not 1 <= len(cleaned) <= MAX_INGREDIENT_TEXT:
            raise ValueError(f"text must have 1 to {MAX_INGREDIENT_TEXT} characters")
        return cleaned

    @model_validator(mode="after")
    def _one_of(self) -> IngredientInBody:
        if (self.ingredient_id is None) == (self.text is None):
            raise ValueError("exactly one of ingredient_id and text")
        return self


class WishesIn(BaseModel):
    """Body of ``PUT /api/wishes``: the whole state of the week."""

    model_config = ConfigDict(extra="forbid")

    tags: list[str] = Field(max_length=MAX_TAGS * 2)
    words: list[str] = Field(max_length=MAX_WORDS * 2)
    ingredients: list[IngredientInBody] = Field(max_length=MAX_INGREDIENTS)

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str]) -> list[str]:
        tags = clean_tags(value)
        if len(tags) > MAX_TAGS or any(len(tag) > MAX_TAG_LENGTH for tag in tags):
            raise ValueError(f"at most {MAX_TAGS} tags of {MAX_TAG_LENGTH} characters")
        return list(tags)

    @field_validator("words")
    @classmethod
    def _words(cls, value: list[str]) -> list[str]:
        words = clean_words(value)
        if len(words) > MAX_WORDS or any(len(word) > MAX_WORD_LENGTH for word in words):
            raise ValueError(f"at most {MAX_WORDS} words of {MAX_WORD_LENGTH} characters")
        return list(words)


# --- helpers ---------------------------------------------------------------------------


def _http(error: WishesError | PlanError) -> HTTPException:
    return HTTPException(
        status_code=error.status, detail={"code": error.code, "params": error.params}
    )


def _monday(today: dt.date, week: dt.date | None) -> dt.date:
    monday = week_start(today) if week is None else week
    try:
        check_week(monday)
    except PlanError as error:
        raise _http(error) from None
    return monday


# --- routes ----------------------------------------------------------------------------


@router.get("/wishes")
def get_wishes(session: SessionDep, today: Today, week: Week = None) -> WishesOut:
    """The wishes of a week (default: the week of ``today``) with the automatic ones."""
    monday = _monday(today, week)
    return WishesOut.of(service.read_wishes(session, today, monday))


@router.put("/wishes")
def put_wishes(body: WishesIn, session: SessionDep, today: Today, week: Week = None) -> WishesOut:
    """Replace the wishes of a week (tags, words, ingredients to use)."""
    monday = _monday(today, week)
    ingredients = [
        IngredientIn(ingredient_id=i.ingredient_id, text=i.text) for i in body.ingredients
    ]
    try:
        view = service.save_wishes(
            session, today, monday, tags=body.tags, words=body.words, ingredients=ingredients
        )
    except WishesError as error:
        raise _http(error) from None
    return WishesOut.of(view)
