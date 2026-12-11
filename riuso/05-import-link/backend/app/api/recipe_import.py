"""Import from a URL (T14): draft of a recipe read from a web page, and its image.

Contract in ``docs/API.md`` ("Import da URL (T14)"). Nothing is saved by
``POST /api/recipes/import``: the draft is shown in the editor and saved with
``POST /api/recipes`` (so the lines pass from the parser and the restrictions engine
like every recipe); the downloaded image is then attached with
``PUT /api/recipes/{id}/photo/import``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.recipes import PhotoOut, photo_url
from app.db import SessionDep
from app.domain.recipe_import import check_import_url
from app.models.recipe import Recipe
from app.services.recipe_import import (
    Fetcher,
    ImportFailedError,
    import_from_url,
    import_image_path,
    real_fetcher,
    take_import_image,
)
from app.services.recipe_photos import PHOTO_MEDIA_TYPE
from app.services.recipes import set_photo

router = APIRouter(tags=["recipes"])


def fetcher_dependency() -> Fetcher:
    """The fetcher of the pages (replaced in the tests: never the network there)."""
    return real_fetcher


FetcherDep = Annotated[Fetcher, Depends(fetcher_dependency)]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ImportIn(_Strict):
    url: str = Field(max_length=10_000)


class ImageTokenIn(_Strict):
    token: str = Field(max_length=100)


class DuplicateOut(BaseModel):
    id: int
    title: str


class ImportDraftOut(BaseModel):
    source_url: str
    title: str
    description: str
    language: str
    servings: int
    prep_min: int | None
    cook_min: int | None
    tags: list[str]
    image_url: str | None
    image_token: str | None
    image_preview_url: str | None
    ingredients_text: str
    steps_text: str
    duplicates: list[DuplicateOut]


def _image_not_found(token: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "import_image_not_found", "params": {"token": token[:100]}},
    )


@router.post("/recipes/import")
def post_import(body: ImportIn, session: SessionDep, fetcher: FetcherDep) -> ImportDraftOut:
    """Read the recipe of a web page and return it as a draft (nothing saved)."""
    checked = check_import_url(body.url)
    if checked.problem is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "invalid_url", "params": {"problem": checked.problem.value}},
        )
    try:
        draft = import_from_url(session, checked.url, fetcher)
    except ImportFailedError as error:
        params: dict[str, str | int] = {"reason": error.reason}
        if error.status is not None:
            params["status"] = error.status
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "import_failed", "params": params},
        ) from None
    recipe = draft.recipe
    token = draft.image_token
    return ImportDraftOut(
        source_url=draft.source_url,
        title=recipe.title,
        description=recipe.description,
        language=recipe.language,
        servings=recipe.servings,
        prep_min=recipe.prep_min,
        cook_min=recipe.cook_min,
        tags=list(recipe.tags),
        image_url=recipe.image_url,
        image_token=token,
        image_preview_url=None if token is None else f"/api/recipes/import/images/{token}",
        ingredients_text=draft.ingredients_text,
        steps_text=draft.steps_text,
        duplicates=[DuplicateOut(id=d.id, title=d.title) for d in draft.duplicates],
    )


@router.get("/recipes/import/images/{token}")
def get_import_image(token: Annotated[str, Path(max_length=100)]) -> FileResponse:
    """The image downloaded with a draft (WebP), until it is attached to a recipe."""
    path = import_image_path(token)
    if path is None:
        raise _image_not_found(token)
    return FileResponse(path, media_type=PHOTO_MEDIA_TYPE, headers={"Cache-Control": "no-store"})


@router.put("/recipes/{recipe_id}/photo/import")
def put_import_image(
    recipe_id: Annotated[int, Path(ge=1)], body: ImageTokenIn, session: SessionDep
) -> PhotoOut:
    """Make the image downloaded with a draft the photo of the recipe."""
    recipe = session.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "recipe_not_found", "params": {"id": recipe_id}},
        )
    relative = take_import_image(recipe_id, body.token)
    if relative is None:
        raise _image_not_found(body.token)
    recipe = set_photo(session, recipe, relative)
    url = photo_url(recipe)
    assert url is not None
    return PhotoOut(photo_url=url)
