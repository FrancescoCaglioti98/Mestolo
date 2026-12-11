"""Router discovery and ordered startup hooks (PIANO.md §2, "Architettura")."""

import importlib
import itertools
import textwrap
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from app.lifecycle import HookRegistry
from app.main import create_app, discover_routers

_counter = itertools.count()


def _make_package(root: Path, files: dict[str, str]) -> ModuleType:
    """Create an importable package under ``root`` with a unique name and import it."""
    name = f"_fake_pkg_{next(_counter)}"
    pkg = root / name
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    for filename, source in files.items():
        (pkg / filename).write_text(textwrap.dedent(source))
    return importlib.import_module(name)


ROUTER_MODULE = """
    from fastapi import APIRouter

    router = APIRouter()

    @router.get("/{path}")
    def handler() -> dict[str, str]:
        return {{"module": "{module}"}}
"""


@pytest.fixture
def pkg_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.syspath_prepend(str(tmp_path))
    return tmp_path


def test_real_api_package_exposes_health() -> None:
    from app import api

    names = [name for name, _ in discover_routers(api)]
    assert "app.api.health" in names


def test_modules_with_router_are_mounted_under_api(pkg_root: Path) -> None:
    api_pkg = _make_package(
        pkg_root,
        {
            "alpha.py": ROUTER_MODULE.format(path="alpha", module="alpha"),
            "beta.py": ROUTER_MODULE.format(path="beta", module="beta"),
            "no_router.py": "VALUE = 1\n",
            "_private.py": ROUTER_MODULE.format(path="private", module="private"),
        },
    )
    hooks_pkg = _make_package(pkg_root, {})
    app = create_app(api_pkg=api_pkg, hooks_pkg=hooks_pkg, hook_registry=HookRegistry())

    with TestClient(app) as client:
        assert client.get("/api/alpha").json() == {"module": "alpha"}
        assert client.get("/api/beta").json() == {"module": "beta"}
        # Not mounted outside /api, and private modules are skipped.
        assert client.get("/alpha").status_code == 404
        assert client.get("/api/private").status_code == 404


def test_router_attribute_must_be_an_apirouter(pkg_root: Path) -> None:
    api_pkg = _make_package(pkg_root, {"fake.py": "router = 'not a router'\n"})
    assert discover_routers(api_pkg) == []


def test_hooks_run_in_priority_order_at_startup(pkg_root: Path) -> None:
    calls: list[str] = []
    registry = HookRegistry()
    registry.register(25, "lines.reparse", lambda: calls.append("lines.reparse"))
    registry.register(10, "db.migrate", lambda: calls.append("db.migrate"))

    async def load_catalog() -> None:
        calls.append("catalog.load")

    registry.register(20, "catalog.load", load_catalog)
    # Same priority: ordered by name.
    registry.register(20, "a.same_priority", lambda: calls.append("a.same_priority"))

    app = create_app(
        api_pkg=_make_package(pkg_root, {}),
        hooks_pkg=_make_package(pkg_root, {}),
        hook_registry=registry,
    )
    assert calls == []  # nothing runs before startup
    with TestClient(app):
        pass
    assert calls == ["db.migrate", "a.same_priority", "catalog.load", "lines.reparse"]
    assert app.state.startup_hooks_ran == calls


def test_hook_modules_are_imported_and_register_hooks(
    pkg_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = HookRegistry()
    monkeypatch.setattr("app.lifecycle.registry", registry)
    hooks_pkg = _make_package(
        pkg_root,
        {
            "seed.py": """
                from app.lifecycle import startup_hook

                RAN: list[str] = []

                @startup_hook(priority=25, name="seed.run")
                def run() -> None:
                    RAN.append("seed.run")
            """,
        },
    )
    app = create_app(
        api_pkg=_make_package(pkg_root, {}), hooks_pkg=hooks_pkg, hook_registry=registry
    )
    with TestClient(app):
        pass
    seed = importlib.import_module(f"{hooks_pkg.__name__}.seed")
    assert seed.RAN == ["seed.run"]


def test_reregistering_a_name_replaces_the_hook() -> None:
    registry = HookRegistry()
    registry.register(10, "x", lambda: None)
    registry.register(40, "x", lambda: None)
    assert [(h.priority, h.name) for h in registry.ordered()] == [(40, "x")]


def test_failing_hook_stops_startup(pkg_root: Path) -> None:
    registry = HookRegistry()

    def broken() -> None:
        raise RuntimeError("catalog invalid")

    registry.register(20, "catalog.load", broken)
    app = create_app(
        api_pkg=_make_package(pkg_root, {}),
        hooks_pkg=_make_package(pkg_root, {}),
        hook_registry=registry,
    )
    with pytest.raises(RuntimeError, match="catalog invalid"), TestClient(app):
        pass
