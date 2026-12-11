"""Recipe tables (PIANO.md §3, "Ricette").

Search (PIANO.md §4.1) uses the FTS5 table ``recipe_fts``, created by the
migrations and kept in sync by triggers (``app.migrations``, "Recipe search"):
it indexes the title, the tags, the text of the lines and the catalog names and
synonyms of the mapped lines (``RecipeIngredient.catalog_terms``).
"""

import datetime as dt

from sqlalchemy import Column, ForeignKey, Integer
from sqlmodel import Field, SQLModel

from app.models.base import json_list_column, utcnow
from app.models.enums import MappingSource

DEFAULT_LEFTOVER_DAYS = 2


class Recipe(SQLModel, table=True):
    __tablename__ = "recipe"

    id: int | None = Field(default=None, primary_key=True)
    title: str
    # One of RECIPE_CATEGORIES (D5, app/domain/recipes.py).
    category: str
    tags: list[str] = Field(default_factory=list, sa_column=json_list_column())
    servings: int
    prep_min: int | None = None
    cook_min: int | None = None
    # Difficulty (easy|medium|hard) or None.
    difficulty: str | None = None
    notes: str = ""
    # File name of the photo in the data folder.
    photo: str | None = None
    source_url: str | None = None
    source_url_normalized: str | None = Field(default=None, index=True)
    is_favorite: bool = False
    to_try: bool = False
    to_try_since: dt.datetime | None = None
    leftover_days: int = DEFAULT_LEFTOVER_DAYS
    # Language of the recipe text ("it" or "en").
    language: str
    created_at: dt.datetime = Field(default_factory=utcnow)
    updated_at: dt.datetime = Field(default_factory=utcnow, sa_column_kwargs={"onupdate": utcnow})
    # Set when the user deletes the recipe (PIANO.md §4.1): the row, its lines and its
    # ratings stay, so the past meals keep their recipe (statistics, pantry uses of
    # §4.8), but the recipe is hidden everywhere (docs/DECISIONI.md, FIX-8).
    deleted_at: dt.datetime | None = None


class RecipeIngredient(SQLModel, table=True):
    __tablename__ = "recipe_ingredient"

    id: int | None = Field(default=None, primary_key=True)
    recipe_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("recipe.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    position: int
    # Section title ("" = no section).
    group: str = ""
    raw_text: str
    quantity: float | None = None
    unit: str | None = None
    # Catalog id; None = not recognized.
    ingredient_id: str | None = Field(default=None, index=True)
    mapping_source: str = MappingSource.PARSER
    note: str = ""
    optional: bool = False
    # Catalog names and synonyms (it + en) of ``ingredient_id``, space separated, for
    # the search only ("" when not recognized). Written by the recipes service with
    # every change of ``ingredient_id`` and by the re-parse hook when the catalog
    # changes (docs/DECISIONI.md, T05).
    catalog_terms: str = ""


class RecipeStep(SQLModel, table=True):
    __tablename__ = "recipe_step"

    id: int | None = Field(default=None, primary_key=True)
    recipe_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("recipe.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    position: int
    group: str = ""
    text: str


class Rating(SQLModel, table=True):
    __tablename__ = "rating"

    id: int | None = Field(default=None, primary_key=True)
    recipe_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("recipe.id", ondelete="CASCADE"), nullable=False, index=True
        )
    )
    slot_id: int | None = Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey("meal_slot.id", ondelete="SET NULL"), nullable=True, index=True
        ),
    )
    date: dt.date
    # Verdict (liked|disliked).
    verdict: str
    # 1-5.
    stars: int | None = None
    # Effort (easy|right|too_complex).
    effort: str | None = None
    notes: str | None = None
    make_again: bool | None = None


class IngredientAlias(SQLModel, table=True):
    """The user's correction of a line: normalized text -> catalog id (None = "nessuno")."""

    __tablename__ = "ingredient_alias"

    text: str = Field(primary_key=True)
    ingredient_id: str | None = None
