"""Re-parse of the saved recipe lines when the catalog or the parser change (T07, PIANO.md §2).

Startup hook ``recipes.reparse`` (priority 25) and ``app.services.recipe_lines``,
on a temporary database: a line recognized by the parser is parsed again, a line
corrected by the user keeps its ingredient.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.domain.catalog import Catalog, parse_catalog
from app.lifecycle import registry
from app.main import create_app
from app.models.enums import MappingSource
from app.models.recipes import IngredientAlias, Recipe, RecipeIngredient
from app.models.settings import Setting
from app.services.catalog import get_catalog
from app.services.recipe_lines import (
    ANALYSIS_STATE_KEY,
    analysis_fingerprint,
    reanalyze_if_needed,
    reanalyze_lines,
)
from app.services.settings import read_settings


def _recipe(session: Session) -> Recipe:
    recipe = Recipe(title="Risotto alle zucchine", category="primo", servings=2, language="it")
    session.add(recipe)
    session.commit()
    session.refresh(recipe)
    return recipe


def _line(session: Session, recipe: Recipe, position: int, raw_text: str, **fields: object) -> int:
    assert recipe.id is not None
    line = RecipeIngredient.model_validate(
        {"recipe_id": recipe.id, "position": position, "raw_text": raw_text, **fields}
    )
    session.add(line)
    session.commit()
    assert line.id is not None
    return line.id


def _get(session: Session, line_id: int) -> RecipeIngredient:
    session.expire_all()
    line = session.get(RecipeIngredient, line_id)
    assert line is not None
    return line


def _search(session: Session, query: str) -> list[int]:
    rows = session.connection().exec_driver_sql(
        "SELECT rowid FROM recipe_fts WHERE recipe_fts MATCH ? ORDER BY rowid", (query,)
    )
    return [row[0] for row in rows]


def _stale_lines(session: Session) -> tuple[Recipe, int, int]:
    """A parser line saved by an older parser (unrecognized) and a line the user corrected."""
    recipe = _recipe(session)
    parser_line = _line(session, recipe, 0, "400 g di zucchine, a rondelle")
    user_line = _line(
        session,
        recipe,
        1,
        "2 spicchi d'aglio",
        quantity=2,
        unit="clove",
        ingredient_id="shallot",
        mapping_source=MappingSource.USER,
        catalog_terms="vecchio",
    )
    return recipe, parser_line, user_line


def _other_catalog() -> Catalog:
    """A catalog where "zucchine" is a different entry (a new catalog version)."""
    return parse_catalog(
        {
            "schema_version": 1,
            "ingredients": [
                {
                    "id": "courgette",
                    "name_it": "zucchine",
                    "name_en": "courgette",
                    "aisle": "produce",
                    "default_unit": "g",
                    "scale_type": "linear",
                    "kind": "fresh",
                    "shelf_life_days": 7,
                }
            ],
        }
    )


def test_parser_line_is_parsed_again_and_user_line_keeps_its_ingredient(
    session: Session,
) -> None:
    recipe, parser_line, user_line = _stale_lines(session)
    assert _search(session, "courgette*") == []

    changed = reanalyze_lines(session, get_catalog())

    line = _get(session, parser_line)
    assert (line.ingredient_id, line.quantity, line.unit, line.note) == (
        "zucchini",
        400,
        "g",
        "a rondelle",
    )
    assert "zucchina" in line.catalog_terms and "courgette" in line.catalog_terms
    user = _get(session, user_line)
    assert (user.ingredient_id, user.quantity, user.unit, user.mapping_source) == (
        "shallot",
        2,
        "clove",
        MappingSource.USER,
    )
    # Only the search terms of the user's line follow the catalog.
    assert "scalogno" in user.catalog_terms
    assert changed == 2
    # The search index follows ``catalog_terms`` (triggers of T05).
    assert _search(session, "courgette*") == [recipe.id]


def test_aliases_are_applied_and_nessuno_unmaps_a_parser_line(session: Session) -> None:
    recipe = _recipe(session)
    dado = _line(session, recipe, 0, "1 dado", ingredient_id="vegetable_stock_cube")
    olio = _line(session, recipe, 1, "olio q.b.")
    session.add(IngredientAlias(text="dado", ingredient_id=None))
    session.add(IngredientAlias(text="olio", ingredient_id="seed_oil"))
    session.commit()

    reanalyze_lines(session, get_catalog())

    line = _get(session, dado)
    assert (line.ingredient_id, line.quantity, line.unit, line.catalog_terms) == (
        None,
        1,
        "piece",
        "",
    )
    line = _get(session, olio)
    assert (line.ingredient_id, line.note) == ("seed_oil", "q.b.")


def test_reanalysis_runs_only_when_catalog_or_parser_change(session: Session) -> None:
    catalog = get_catalog()
    _, parser_line, _ = _stale_lines(session)

    assert reanalyze_if_needed(session, catalog) is True
    state = session.get(Setting, ANALYSIS_STATE_KEY)
    assert state is not None and state.value == analysis_fingerprint(catalog)
    assert _get(session, parser_line).ingredient_id == "zucchini"

    # Same catalog and parser: nothing is parsed again.
    line = _get(session, parser_line)
    line.ingredient_id = "eggplant"
    session.add(line)
    session.commit()
    assert reanalyze_if_needed(session, catalog) is False
    assert _get(session, parser_line).ingredient_id == "eggplant"

    # A new catalog version: the lines are parsed again with it.
    other = _other_catalog()
    assert analysis_fingerprint(other) != analysis_fingerprint(catalog)
    assert reanalyze_if_needed(session, other) is True
    line = _get(session, parser_line)
    assert (line.ingredient_id, line.catalog_terms) == ("courgette", "zucchine courgette")


def test_analysis_state_is_not_a_user_setting(session: Session) -> None:
    reanalyze_if_needed(session, get_catalog())
    assert ANALYSIS_STATE_KEY not in read_settings(session).model_dump()


def test_startup_hook_reparses_the_saved_lines(engine: Engine) -> None:
    with Session(engine) as session:
        _, parser_line, user_line = _stale_lines(session)

    with TestClient(create_app()) as client:
        ran = client.app.state.startup_hooks_ran  # type: ignore[attr-defined]

    hooks = {hook.name: hook.priority for hook in registry.ordered()}
    assert hooks["recipes.reparse"] == 25
    assert ran.index("catalog.load") < ran.index("recipes.reparse")
    with Session(engine) as session:
        assert _get(session, parser_line).ingredient_id == "zucchini"
        assert _get(session, user_line).ingredient_id == "shallot"
        rows = session.exec(select(Setting).where(Setting.key == ANALYSIS_STATE_KEY)).all()
        assert [row.value for row in rows] == [analysis_fingerprint(get_catalog())]
