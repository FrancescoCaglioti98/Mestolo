"""Create the FastAPI application.

- every module of ``app.api`` that exposes ``router`` is mounted under ``/api``;
- every module of ``app.hooks`` is imported so its startup hooks are registered;
- startup hooks run in priority order in the lifespan (see ``app.lifecycle``).

The compiled SPA is served by FastAPI too (``app.spa``, mounted **after** the API routers
so that they take precedence). Nothing feature-specific belongs in this file.
"""

import importlib
import pkgutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import ModuleType

from fastapi import APIRouter, FastAPI

from app import api as api_package
from app import hooks as hooks_package
from app.config import get_settings
from app.lifecycle import HookRegistry
from app.lifecycle import registry as default_registry
from app.spa import mount_spa

API_PREFIX = "/api"


def import_submodules(package: ModuleType) -> list[ModuleType]:
    """Import every direct submodule of ``package`` (sorted by name) and return them."""
    modules: list[ModuleType] = []
    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda m: m.name):
        if info.name.startswith("_"):
            continue
        modules.append(importlib.import_module(f"{package.__name__}.{info.name}"))
    return modules


def discover_routers(package: ModuleType) -> list[tuple[str, APIRouter]]:
    """Return ``(module name, router)`` for each submodule of ``package`` exposing ``router``."""
    found: list[tuple[str, APIRouter]] = []
    for module in import_submodules(package):
        router = getattr(module, "router", None)
        if isinstance(router, APIRouter):
            found.append((module.__name__, router))
    return found


def create_app(
    *,
    api_pkg: ModuleType = api_package,
    hooks_pkg: ModuleType = hooks_package,
    hook_registry: HookRegistry = default_registry,
) -> FastAPI:
    """Build the application. The parameters exist so that tests can inject their own."""
    import_submodules(hooks_pkg)
    routers = discover_routers(api_pkg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.startup_hooks_ran = await hook_registry.run_all()
        yield

    app = FastAPI(title="Mestolo", lifespan=lifespan)
    for _name, router in routers:
        app.include_router(router, prefix=API_PREFIX)
    # Last: the SPA catch-all never claims /api paths (app/spa.py).
    mount_spa(app, get_settings().static_dir)
    return app


app = create_app()
