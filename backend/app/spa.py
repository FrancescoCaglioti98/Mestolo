"""Serve the compiled SPA from FastAPI (contract: docs/API.md, "Servizio della SPA compilata").

- ``GET`` of an existing file in the static folder → the file, with its content type;
- ``GET`` of any other path **not** under ``/api`` (deep link, ``/recipes/1``) → ``index.html``;
- any undefined path under ``/api`` → the normal FastAPI 404 JSON, never ``index.html``;
- no path traversal outside the folder (``StaticFiles`` resolves paths and refuses escapes).

If the folder does not exist or has no ``index.html`` nothing is mounted and only ``/api`` is
served (in development the SPA is served by Vite).
"""

from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, Response
from starlette.routing import Match, Mount
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

INDEX_FILE = "index.html"
API_SEGMENT = "api"
# index.html must be revalidated on every load, so that a new image is picked up at once.
INDEX_CACHE_CONTROL = "no-cache"


def is_api_path(path: str) -> bool:
    """True for ``/api`` and everything below it (``/apix`` is not an API path)."""
    first = path.lstrip("/").split("/", 1)[0]
    return first == API_SEGMENT


class SPAStaticFiles(StaticFiles):
    """Static files with a fallback to ``index.html`` for unknown paths (client-side routes)."""

    def __init__(self, directory: Path) -> None:
        super().__init__(directory=directory, html=True)
        self.index_path = Path(directory) / INDEX_FILE

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            response = FileResponse(self.index_path, media_type="text/html")
        if isinstance(response, FileResponse) and Path(response.path).name == INDEX_FILE:
            response.headers["Cache-Control"] = INDEX_CACHE_CONTROL
        return response


class SPAMount(Mount):
    """Catch-all mount that never claims ``/api`` paths.

    Unknown ``/api`` paths therefore fall through to the router's normal 404 JSON, and a wrong
    method on an existing API route still gets 405 instead of being swallowed by the SPA.
    """

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        if scope["type"] != "http" or is_api_path(scope["path"]):
            return Match.NONE, {}
        return super().matches(scope)


def has_spa(static_dir: Path) -> bool:
    return (static_dir / INDEX_FILE).is_file()


def mount_spa(app: FastAPI, static_dir: Path) -> bool:
    """Mount the SPA at ``/`` if ``static_dir`` contains ``index.html``; return whether it did.

    Must be called **after** the API routers are included, so that they take precedence.
    """
    if not has_spa(static_dir):
        return False
    app.router.routes.append(SPAMount("/", app=SPAStaticFiles(static_dir.resolve()), name="spa"))
    return True
