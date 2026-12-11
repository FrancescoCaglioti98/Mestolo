"""Catalog API (``GET /api/ingredients``) and the ``catalog.load`` startup hook."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.catalog import CatalogError
from app.lifecycle import registry
from app.main import create_app
from app.services import catalog as catalog_service


@pytest.fixture
def reset_catalog_cache() -> Iterator[None]:
    """Tests that load another file must not leave it in the cache for the others."""
    catalog_service.get_catalog.cache_clear()
    yield
    catalog_service.get_catalog.cache_clear()


def test_catalog_hook_runs_at_startup_after_the_migrations(client: TestClient) -> None:
    hooks = {hook.name: hook.priority for hook in registry.ordered()}
    assert hooks["catalog.load"] == 20
    assert "catalog.load" in client.app.state.startup_hooks_ran  # type: ignore[attr-defined]


@pytest.mark.usefixtures("reset_catalog_cache")
def test_app_does_not_start_with_an_invalid_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = catalog_service.CATALOG_PATH.read_text(encoding="utf-8")
    bad = tmp_path / "ingredients.yaml"
    # an entry without `kind` (PIANO.md §3: kind and shelf_life_days on every entry)
    bad.write_text(good.replace("kind: fresh, ", "", 1), encoding="utf-8")
    monkeypatch.setattr(catalog_service, "CATALOG_PATH", bad)

    with (
        pytest.raises(CatalogError, match="missing required keys \\['kind'\\]"),
        TestClient(create_app()),
    ):
        pass


def test_search_by_italian_and_english_name(client: TestClient) -> None:
    response = client.get("/api/ingredients", params={"q": "zucchine"})
    assert response.status_code == 200
    items = response.json()["items"]
    assert items[0]["id"] == "zucchini"

    english = client.get("/api/ingredients", params={"q": "courgette"}).json()["items"]
    assert english[0]["id"] == "zucchini"


def test_search_ranks_the_generic_term_first_and_respects_the_limit(client: TestClient) -> None:
    items = client.get("/api/ingredients", params={"q": "olio", "limit": 3}).json()["items"]
    assert len(items) == 3
    assert items[0]["id"] == "olive_oil"


def test_search_without_query_lists_the_catalog(client: TestClient) -> None:
    items = client.get("/api/ingredients", params={"limit": 500}).json()["items"]
    assert len(items) >= 404
    default = client.get("/api/ingredients").json()["items"]
    assert len(default) == 20


def test_search_with_no_match_is_empty(client: TestClient) -> None:
    assert client.get("/api/ingredients", params={"q": "zzzz"}).json() == {"items": []}


@pytest.mark.parametrize("limit", [0, 501])
def test_search_limit_out_of_range_is_a_validation_error(client: TestClient, limit: int) -> None:
    assert client.get("/api/ingredients", params={"limit": limit}).status_code == 422


def test_get_one_ingredient_with_every_field(client: TestClient) -> None:
    response = client.get("/api/ingredients/rice")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "rice"
    assert body["name_it"] == "riso"
    assert body["kind"] == "long_life"
    assert body["usual_package"] == {"amount": 1000.0, "unit": "g"}
    assert body["stock_candidate"] is True
    assert set(body) == {
        "id",
        "name_it",
        "name_en",
        "synonyms_it",
        "synonyms_en",
        "aisle",
        "default_unit",
        "scale_type",
        "kind",
        "shelf_life_days",
        "density_g_per_ml",
        "piece_weight_g",
        "purchase_unit",
        "purchase_unit_g",
        "package_size",
        "usual_package",
        "stock_candidate",
    }


def test_fresh_ingredient_without_usual_package(client: TestClient) -> None:
    body = client.get("/api/ingredients/basil").json()
    assert body["kind"] == "fresh"
    assert body["usual_package"] is None
    assert body["purchase_unit"] == "bunch"


def test_unknown_ingredient_is_a_coded_404(client: TestClient) -> None:
    response = client.get("/api/ingredients/unicorn_meat")
    assert response.status_code == 404
    assert response.json() == {
        "detail": {"code": "ingredient_not_found", "params": {"id": "unicorn_meat"}}
    }
