"""Import from a URL (T12, PIANO.md §4.2): draft of a recipe read from a web page.

Contract in ``docs/API.md`` ("Import da link (T12)"). Nothing is saved by
``POST /api/recipes/import``: the draft is shown in the editor and saved with
``POST /api/recipes`` (so the lines pass from the parser like every recipe); the
downloaded image is then attached with ``PUT /api/recipes/{id}/photo/import``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.recipes import PhotoOut
from app.db import SessionDep
from app.domain.recipe_import import check_import_url
from app.services import recipes as recipe_service
from app.services.recipe_import import (
    Fetcher,
    ImportFailedError,
    import_from_url,
    import_image_path,
    real_fetcher,
    take_import_image,
)
from app.services.recipe_photos import PHOTO_MEDIA_TYPE
from app.services.url_fetch import FetchProblem

router = APIRouter(tags=["recipes"])

#: HTTP status of ``import_failed`` by reason (docs/API.md): the site could not be read
#: → 502; an address the server may not fetch → 400; a page without a recipe → 422.
_FAILURE_STATUS: dict[str, int] = {
    FetchProblem.blocked_address.value: status.HTTP_400_BAD_REQUEST,
    FetchProblem.invalid_url.value: status.HTTP_400_BAD_REQUEST,
    FetchProblem.not_html.value: status.HTTP_422_UNPROCESSABLE_CONTENT,
    "no_recipe": status.HTTP_422_UNPROCESSABLE_CONTENT,
}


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
    language: str
    servings: int
    prep_min: int | None
    cook_min: int | None
    tags: list[str]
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
    """Read the recipe of a web page and return it as a draft (nothing saved).

    A plain ``def``: FastAPI runs it in its thread pool, so the blocking fetch (up to
    20 s) never stops the event loop.
    """
    checked = check_import_url(body.url)
    if checked.problem is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_url", "params": {"problem": checked.problem.value}},
        )
    try:
        draft = import_from_url(session, checked.url, fetcher)
    except ImportFailedError as error:
        params: dict[str, str | int] = {"reason": error.reason}
        if error.status is not None:
            params["status"] = error.status
        raise HTTPException(
            status_code=_FAILURE_STATUS.get(error.reason, status.HTTP_502_BAD_GATEWAY),
            detail={"code": "import_failed", "params": params},
        ) from None
    recipe = draft.recipe
    token = draft.image_token
    return ImportDraftOut(
        source_url=draft.source_url,
        title=recipe.title,
        language=recipe.language,
        servings=recipe.servings,
        prep_min=recipe.prep_min,
        cook_min=recipe.cook_min,
        tags=list(recipe.tags),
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
    recipe = recipe_service.load_recipe(session, recipe_id)
    if recipe is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "recipe_not_found", "params": {"id": recipe_id}},
        )
    relative = take_import_image(recipe_id, body.token)
    if relative is None:
        raise _image_not_found(body.token)
    recipe = recipe_service.set_photo(session, recipe, relative)
    url = recipe_service.photo_url(recipe)
    assert url is not None
    return PhotoOut(photo_url=url)
