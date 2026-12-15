"""Recipe book API (T10, PIANO.md §4.1, §4.3): ``/api/recipes`` and the recipe photo.

Thin router: the rules are in ``app.domain.recipes`` (categories, quick filter, tags,
stats, search terms), ``app.domain.scaling`` (servings) and the parser; the database
work is in ``app.services.recipes`` and ``app.services.recipe_photos``. Contract in
``docs/API.md`` ("Ricette"). Every route that returns a recipe needs the client's
``?today=YYYY-MM-DD``: the statistics and "mai cucinate" depend on it.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.api.ingredient_lines import IngredientRef
from app.db import SessionDep
from app.domain.catalog import Catalog
from app.domain.ingredient_parser import TextLine, sections_to_text
from app.domain.limits import MAX_SERVINGS
from app.domain.recipes import (
    MAX_TAG_LENGTH,
    MAX_TAGS,
    RECIPE_CATEGORIES,
    RecipeFilters,
    clean_tags,
    is_upcoming,
    recipe_stats,
    total_minutes,
)
from app.domain.scaling import scale_lines
from app.models.recipes import Recipe
from app.services import recipe_photos as photos
from app.services import recipes as service
from app.services.catalog import get_catalog
from app.services.recipe_lines import parsed_line
from app.services.recipe_photos import PhotoError, PhotoErrorKind

router = APIRouter(tags=["recipes"])

MAX_TITLE = 200
MAX_NOTES = 10_000
MAX_URL = 2_000
MAX_INGREDIENTS_TEXT = 20_000
MAX_STEPS_TEXT = 50_000
MAX_MINUTES = 1_440
MAX_QUERY = 200
#: The photo URL carries its version (``?v=``): the file behind it never changes.
PHOTO_CACHE_CONTROL = "public, max-age=31536000, immutable"


def _check_category(value: str) -> str:
    if value not in RECIPE_CATEGORIES:
        raise ValueError(f"unknown category, expected one of {', '.join(RECIPE_CATEGORIES)}")
    return value


Category = Annotated[str, AfterValidator(_check_category)]
Today = Annotated[dt.date, Query(description="The client's local date (YYYY-MM-DD)")]
RecipeIdPath = Annotated[int, Path(ge=1)]


# --- schemas ---------------------------------------------------------------------------


class DisplayQuantityOut(BaseModel):
    amount: float
    unit: str
    whole: int
    fraction: str | None
    exact: float | None


class AmountSplitOut(BaseModel):
    label: str
    amount_first: bool
    keeps_unit: bool


class RecipeLineOut(BaseModel):
    id: int
    position: int
    group: str
    raw_text: str
    quantity: float | None
    unit: str | None
    ingredient_id: str | None
    ingredient: IngredientRef | None
    note: str
    optional: bool
    display: DisplayQuantityOut | None
    scaled: bool
    split: AmountSplitOut | None


class StepOut(BaseModel):
    id: int
    position: int
    group: str
    text: str


class StatsOut(BaseModel):
    times_cooked: int
    last_cooked_on: dt.date | None
    liked: int
    disliked: int
    stars_avg: float | None
    stars_count: int


class RecipeSummaryOut(BaseModel):
    id: int
    title: str
    category: str
    tags: list[str]
    servings: int
    prep_min: int | None
    cook_min: int | None
    total_min: int | None
    difficulty: str | None
    photo_url: str | None
    is_favorite: bool
    to_try: bool
    times_cooked: int
    last_cooked_on: dt.date | None


class RecipeOut(RecipeSummaryOut):
    notes: str
    source_url: str | None
    to_try_since: dt.datetime | None
    language: str
    created_at: dt.datetime
    updated_at: dt.datetime
    shown_servings: int
    ingredients: list[RecipeLineOut]
    steps: list[StepOut]
    ingredients_text: str
    steps_text: str
    stats: StatsOut
    future_meals: int


class RecipeList(BaseModel):
    items: list[RecipeSummaryOut]


class StringList(BaseModel):
    items: list[str]


class RecipeIn(BaseModel):
    """Body of ``POST``/``PUT /api/recipes``: ingredients and steps as pasted text."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=MAX_TITLE * 2)
    category: Category
    servings: int = Field(ge=1, le=MAX_SERVINGS)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS * 2)
    prep_min: int | None = Field(default=None, ge=0, le=MAX_MINUTES)
    cook_min: int | None = Field(default=None, ge=0, le=MAX_MINUTES)
    difficulty: Literal["easy", "medium", "hard"] | None = None
    notes: str = Field(default="", max_length=MAX_NOTES)
    source_url: str | None = Field(default=None, max_length=MAX_URL)
    language: Literal["it", "en"] | None = None
    ingredients_text: str = Field(default="", max_length=MAX_INGREDIENTS_TEXT)
    steps_text: str = Field(default="", max_length=MAX_STEPS_TEXT)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value or len(value) > MAX_TITLE:
            raise ValueError(f"title must have 1 to {MAX_TITLE} characters")
        return value

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str]) -> list[str]:
        tags = clean_tags(value)
        if len(tags) > MAX_TAGS or any(len(tag) > MAX_TAG_LENGTH for tag in tags):
            raise ValueError(f"at most {MAX_TAGS} tags of {MAX_TAG_LENGTH} characters")
        return list(tags)

    def to_input(self) -> service.RecipeInput:
        return service.RecipeInput(
            title=self.title,
            category=self.category,
            servings=self.servings,
            tags=self.tags,
            prep_min=self.prep_min,
            cook_min=self.cook_min,
            difficulty=self.difficulty,
            notes=self.notes,
            source_url=self.source_url,
            language=self.language,
            ingredients_text=self.ingredients_text,
            steps_text=self.steps_text,
        )


class RecipeFlagsIn(BaseModel):
    """Body of ``PATCH /api/recipes/{id}``: the quick actions of the recipe page."""

    model_config = ConfigDict(extra="forbid")

    is_favorite: StrictBool | None = None
    to_try: StrictBool | None = None


class PhotoOut(BaseModel):
    photo_url: str


# --- helpers ---------------------------------------------------------------------------


def _not_found(recipe_id: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "recipe_not_found", "params": {"id": recipe_id}},
    )


def _load(session: SessionDep, recipe_id: int) -> Recipe:
    recipe = service.load_recipe(session, recipe_id)
    if recipe is None:
        raise _not_found(recipe_id)
    return recipe


def _summary(recipe: Recipe, times: int, last: dt.date | None) -> RecipeSummaryOut:
    assert recipe.id is not None
    return RecipeSummaryOut(
        id=recipe.id,
        title=recipe.title,
        category=recipe.category,
        tags=list(recipe.tags),
        servings=recipe.servings,
        prep_min=recipe.prep_min,
        cook_min=recipe.cook_min,
        total_min=total_minutes(recipe.prep_min, recipe.cook_min),
        difficulty=recipe.difficulty,
        photo_url=service.photo_url(recipe),
        is_favorite=recipe.is_favorite,
        to_try=recipe.to_try,
        times_cooked=times,
        last_cooked_on=last,
    )


def _recipe_out(
    session: SessionDep, catalog: Catalog, recipe: Recipe, today: dt.date, servings: int | None
) -> RecipeOut:
    assert recipe.id is not None
    rows = service.ingredient_rows(session, recipe.id)
    steps = service.step_rows(session, recipe.id)
    shown = servings or recipe.servings
    scaled = scale_lines([parsed_line(row) for row in rows], catalog, recipe.servings, shown)
    meals = service.meals_by_recipe(session, recipe.id).get(recipe.id, [])
    stats = recipe_stats(meals, service.rating_records(session, recipe.id), today)
    lines = []
    for row, line in zip(rows, scaled, strict=True):
        assert row.id is not None
        ingredient = None if row.ingredient_id is None else catalog.get(row.ingredient_id)
        lines.append(
            RecipeLineOut(
                id=row.id,
                position=row.position,
                group=row.group,
                raw_text=row.raw_text,
                quantity=row.quantity,
                unit=row.unit,
                ingredient_id=row.ingredient_id,
                ingredient=None if ingredient is None else IngredientRef.of(ingredient),
                note=row.note,
                optional=row.optional,
                display=None
                if line.display is None
                else DisplayQuantityOut.model_validate(line.display, from_attributes=True),
                scaled=line.scaled,
                split=None
                if line.split is None
                else AmountSplitOut.model_validate(line.split, from_attributes=True),
            )
        )
    return RecipeOut(
        **_summary(recipe, stats.times_cooked, stats.last_cooked_on).model_dump(),
        notes=recipe.notes,
        source_url=recipe.source_url,
        to_try_since=recipe.to_try_since,
        language=recipe.language,
        created_at=recipe.created_at,
        updated_at=recipe.updated_at,
        shown_servings=shown,
        ingredients=lines,
        steps=[
            StepOut(id=s.id or 0, position=s.position, group=s.group, text=s.text) for s in steps
        ],
        ingredients_text=sections_to_text(
            (TextLine(group=r.group, text=r.raw_text) for r in rows), "ingredients"
        ),
        steps_text=sections_to_text((TextLine(group=s.group, text=s.text) for s in steps), "steps"),
        stats=StatsOut.model_validate(stats, from_attributes=True),
        future_meals=sum(1 for meal in meals if is_upcoming(meal, today)),
    )


# --- recipes ---------------------------------------------------------------------------


@router.get("/recipes/categories")
def get_categories() -> StringList:
    """The recipe categories (D5), in their order."""
    return StringList(items=list(RECIPE_CATEGORIES))


@router.get("/recipes/tags")
def get_tags(session: SessionDep) -> StringList:
    """The tags in use, the most used first (suggestions of the editor and of the wishes)."""
    return StringList(items=list(service.tags_in_use(session)))


@router.get("/recipes")
def list_recipes(
    session: SessionDep,
    today: Today,
    q: Annotated[str, Query(max_length=MAX_QUERY)] = "",
    favorite: bool = False,
    to_try: bool = False,
    quick: bool = False,
    never_cooked: bool = False,
    category: Annotated[Category | None, Query()] = None,
) -> RecipeList:
    """Search by name and ingredient, with the quick filters (PIANO.md §4.1)."""
    filters = RecipeFilters(
        favorite=favorite,
        to_try=to_try,
        quick=quick,
        never_cooked=never_cooked,
        category=category,
    )
    found = service.search_recipes(session, query=q, filters=filters, today=today)
    return RecipeList(items=[_summary(f.recipe, f.times_cooked, f.last_cooked_on) for f in found])


@router.get("/recipes/{recipe_id}")
def get_recipe(
    recipe_id: RecipeIdPath,
    session: SessionDep,
    today: Today,
    servings: Annotated[int | None, Query(ge=1, le=MAX_SERVINGS)] = None,
) -> RecipeOut:
    return _recipe_out(session, get_catalog(), _load(session, recipe_id), today, servings)


@router.post("/recipes", status_code=status.HTTP_201_CREATED)
def create_recipe(body: RecipeIn, session: SessionDep, today: Today) -> RecipeOut:
    catalog = get_catalog()
    recipe = service.create_recipe(session, catalog, body.to_input())
    return _recipe_out(session, catalog, recipe, today, None)


@router.put("/recipes/{recipe_id}")
def update_recipe(
    recipe_id: RecipeIdPath, body: RecipeIn, session: SessionDep, today: Today
) -> RecipeOut:
    catalog = get_catalog()
    recipe = service.update_recipe(
        session, catalog, _load(session, recipe_id), body.to_input(), today
    )
    return _recipe_out(session, catalog, recipe, today, None)


@router.patch("/recipes/{recipe_id}")
def patch_recipe(
    recipe_id: RecipeIdPath, body: RecipeFlagsIn, session: SessionDep, today: Today
) -> RecipeOut:
    recipe = service.set_flags(
        session, _load(session, recipe_id), is_favorite=body.is_favorite, to_try=body.to_try
    )
    return _recipe_out(session, get_catalog(), recipe, today, None)


@router.delete("/recipes/{recipe_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recipe(recipe_id: RecipeIdPath, session: SessionDep, today: Today) -> Response:
    """Hide the recipe and empty its upcoming meals (``future_meals``); history stays."""
    service.delete_recipe(session, _load(session, recipe_id), today)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- photo -----------------------------------------------------------------------------

_PHOTO_ERRORS: dict[PhotoErrorKind, int] = {
    PhotoErrorKind.too_large: status.HTTP_413_CONTENT_TOO_LARGE,
    PhotoErrorKind.unsupported: status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    PhotoErrorKind.invalid: status.HTTP_422_UNPROCESSABLE_CONTENT,
}


def _photo_error(kind: PhotoErrorKind) -> HTTPException:
    params: dict[str, object] = {}
    if kind is PhotoErrorKind.too_large:
        params = {"max_bytes": photos.MAX_PHOTO_BYTES, "max_pixels": photos.MAX_PHOTO_PIXELS}
    elif kind is PhotoErrorKind.unsupported:
        params = {"allowed": photos.ALLOWED_TYPES_PARAM}
    return HTTPException(
        status_code=_PHOTO_ERRORS[kind], detail={"code": kind.value, "params": params}
    )


async def _read_limited(request: Request, limit: int) -> bytes:
    """The request body, refused as soon as it exceeds ``limit`` bytes (also when chunked)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise _photo_error(PhotoErrorKind.too_large)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise _photo_error(PhotoErrorKind.too_large)
        chunks.append(chunk)
    return b"".join(chunks)


@router.put("/recipes/{recipe_id}/photo")
async def put_photo(recipe_id: RecipeIdPath, request: Request, session: SessionDep) -> PhotoOut:
    """The body is the image file (raw bytes): converted to WebP and stored."""
    recipe = _load(session, recipe_id)
    data = await _read_limited(request, photos.MAX_PHOTO_BYTES)
    try:
        webp = await run_in_threadpool(photos.convert_photo, data)
    except PhotoError as error:
        raise _photo_error(error.kind) from None
    relative = photos.write_photo_file(recipe_id, webp)
    recipe = service.set_photo(session, recipe, relative)
    url = service.photo_url(recipe)
    assert url is not None
    return PhotoOut(photo_url=url)


@router.get("/recipes/{recipe_id}/photo")
def get_photo(recipe_id: RecipeIdPath, session: SessionDep) -> FileResponse:
    path = photos.photo_path(_load(session, recipe_id))
    if path is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "photo_not_found", "params": {"id": recipe_id}},
        )
    return FileResponse(
        path, media_type=photos.PHOTO_MEDIA_TYPE, headers={"Cache-Control": PHOTO_CACHE_CONTROL}
    )


@router.delete("/recipes/{recipe_id}/photo", status_code=status.HTTP_204_NO_CONTENT)
def delete_photo(recipe_id: RecipeIdPath, session: SessionDep) -> Response:
    recipe = _load(session, recipe_id)
    if recipe.photo is not None:
        service.set_photo(session, recipe, None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
