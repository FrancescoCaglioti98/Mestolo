"""Recipe lines in the editor (T10, PIANO.md §4.1, §4.3): parser preview and corrections.

- ``POST /api/ingredients/parse``: live preview of the recognition of pasted
  ingredients (sections, quantity, unit, ingredient or "non riconosciuto"); nothing saved.
  The quantity to show (``display``) is rounded with the steps of the recipe page
  (FIX-26: "450 g", not "453,6 g"); ``quantity`` stays the exact value that is saved;
- ``PUT /api/ingredients/aliases?today=``: the user corrects the ingredient of a line; the
  choice becomes an alias on the line's name and every saved line follows at once (the
  meals already cooked keep the old dose, D11).

Contract in ``docs/API.md`` ("Ricette").
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from app.db import SessionDep
from app.domain.catalog import Ingredient
from app.domain.ingredient_parser import parse_ingredients
from app.domain.scaling import DisplayQuantity, preview_quantity
from app.domain.types import ParsedLine
from app.services.catalog import get_catalog
from app.services.recipe_lines import load_aliases
from app.services.recipes import LineWithoutNameError, save_alias

router = APIRouter(tags=["recipes"])

MAX_PARSE_TEXT = 20_000
# The same parameter as ``app.api.recipes.Today`` (that module imports this one).
Today = Annotated[dt.date, Query(description="The client's local date (YYYY-MM-DD)")]
MAX_LINE = 500


class IngredientRef(BaseModel):
    """The names of the catalog entry recognized in a line."""

    id: str
    name_it: str
    name_en: str

    @classmethod
    def of(cls, ingredient: Ingredient) -> IngredientRef:
        return cls(id=ingredient.id, name_it=ingredient.name_it, name_en=ingredient.name_en)


class DisplayQuantityOut(BaseModel):
    """``DisplayQuantity`` of ``app.domain.scaling`` (docs/API.md, "Quantità")."""

    amount: float
    unit: str
    whole: int
    fraction: str | None
    exact: float | None

    @classmethod
    def of(cls, display: DisplayQuantity) -> DisplayQuantityOut:
        return cls.model_validate(display, from_attributes=True)


class ParsedLineOut(BaseModel):
    group: str
    raw_text: str
    quantity: float | None
    unit: str | None
    ingredient_id: str | None
    ingredient: IngredientRef | None
    note: str
    optional: bool
    display: DisplayQuantityOut | None

    @classmethod
    def of(cls, line: ParsedLine, ingredient: Ingredient | None) -> ParsedLineOut:
        # ``display``: rounded like the recipe page (FIX-26); ``quantity`` stays exact.
        display = (
            None
            if line.quantity is None
            else DisplayQuantityOut.of(preview_quantity(line.quantity, line.unit))
        )
        return cls(
            group=line.group,
            raw_text=line.raw_text,
            quantity=line.quantity,
            unit=line.unit,
            ingredient_id=line.ingredient_id,
            ingredient=None if ingredient is None else IngredientRef.of(ingredient),
            note=line.note,
            optional=line.optional,
            display=display,
        )


class ParseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=MAX_PARSE_TEXT)


class ParseOut(BaseModel):
    lines: list[ParsedLineOut]


class AliasIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line: str = Field(min_length=1, max_length=MAX_LINE)
    ingredient_id: str | None


class AliasOut(BaseModel):
    name: str
    ingredient_id: str | None
    lines_updated: int


@router.post("/ingredients/parse")
def parse_preview(body: ParseIn, session: SessionDep) -> ParseOut:
    """How the pasted ingredients would be saved (same parser and aliases as a save)."""
    catalog = get_catalog()
    parsed = parse_ingredients(body.text, catalog, aliases=load_aliases(session))
    return ParseOut(
        lines=[
            ParsedLineOut.of(
                p.line, None if p.line.ingredient_id is None else catalog.get(p.line.ingredient_id)
            )
            for p in parsed
        ]
    )


@router.put("/ingredients/aliases")
def put_alias(body: AliasIn, session: SessionDep, today: Today) -> AliasOut:
    """Correct the recognition of a line for every recipe (``null`` = "nessuno").

    ``today`` (the client's): the meals already cooked keep the old dose (D11).
    """
    catalog = get_catalog()
    if body.ingredient_id is not None and body.ingredient_id not in catalog:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "ingredient_not_found", "params": {"id": body.ingredient_id}},
        )
    try:
        saved = save_alias(session, catalog, body.line, body.ingredient_id, today)
    except LineWithoutNameError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "line_without_name", "params": {}},
        ) from None
    return AliasOut(
        name=saved.name, ingredient_id=saved.ingredient_id, lines_updated=saved.lines_updated
    )
