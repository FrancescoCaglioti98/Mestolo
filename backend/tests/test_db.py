"""Database: engine, per-request session, startup migration, tables and recipe search.

PIANO.md §8 T05 and §3 (data model), §4.1 (search).
"""

import datetime as dt
import importlib
import itertools
import textwrap
from pathlib import Path
from types import ModuleType

import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError, StatementError
from sqlmodel import Session, SQLModel, select

from app.db import DB_FILENAME, get_engine
from app.lifecycle import registry
from app.main import create_app
from app.migrations import (
    current_revision,
    head_revision,
    rebuild_recipe_fts,
    recipe_fts_triggers_suspended,
)
from app.models.pantry import PantryEvent
from app.models.plan import MealCard, MealSlot
from app.models.recipes import Recipe, RecipeIngredient, RecipeStep
from app.models.shopping import ShoppingManualItem

ROME = dt.timezone(dt.timedelta(hours=1))


def _recipe(**fields: object) -> Recipe:
    values: dict[str, object] = {
        "title": "Risotto alle zucchine",
        "category": "primo",
        "servings": 2,
        "language": "it",
    }
    values.update(fields)
    return Recipe.model_validate(values)


def _add_recipe(session: Session, **fields: object) -> Recipe:
    recipe = _recipe(**fields)
    session.add(recipe)
    session.commit()
    session.refresh(recipe)
    return recipe


def _add_line(
    session: Session, recipe: Recipe, position: int, raw_text: str, **fields: object
) -> RecipeIngredient:
    assert recipe.id is not None
    line = RecipeIngredient.model_validate(
        {"recipe_id": recipe.id, "position": position, "raw_text": raw_text, **fields}
    )
    session.add(line)
    session.commit()
    session.refresh(line)
    return line


def _search(session: Session, query: str) -> list[int]:
    rows = session.connection().exec_driver_sql(
        "SELECT rowid FROM recipe_fts WHERE recipe_fts MATCH ? ORDER BY rowid", (query,)
    )
    return [row[0] for row in rows]


# --- engine and sessions ---------------------------------------------------------------


def test_connections_use_wal_and_foreign_keys(engine: Engine, data_dir: Path) -> None:
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000
    # The database is a file in the data folder of the test (MESTOLO_DATA_DIR).
    assert (data_dir / DB_FILENAME).exists()


def test_startup_hook_migrates_the_database(client: TestClient) -> None:
    """The real application runs ``db.migrate`` (priority 10) before every other hook."""
    hooks = registry.ordered()
    migrate = next(hook for hook in hooks if hook.name == "db.migrate")
    assert migrate.priority == 10
    assert hooks[0].name == "db.migrate"
    assert "db.migrate" in client.app.state.startup_hooks_ran  # type: ignore[attr-defined]
    assert current_revision(get_engine()) == head_revision()


_counter = itertools.count()


def _api_package(root: Path, source: str) -> ModuleType:
    name = f"_db_api_pkg_{next(_counter)}"
    pkg = root / name
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "aisles.py").write_text(textwrap.dedent(source))
    return importlib.import_module(name)


def test_session_dep_gives_one_session_per_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(tmp_path))
    api_pkg = _api_package(
        tmp_path,
        """
        from fastapi import APIRouter
        from sqlmodel import select

        from app.db import SessionDep
        from app.models.shopping import Aisle

        router = APIRouter()
        # Strong references, not id(): a freed session's address can be reused.
        SEEN: list[object] = []

        @router.get("/aisles")
        def aisles(session: SessionDep) -> list[str]:
            SEEN.append(session)
            return [a.key for a in session.exec(select(Aisle).order_by(Aisle.position)).all()]
        """,
    )
    with TestClient(create_app(api_pkg=api_pkg)) as client:
        first = client.get("/api/aisles")
        client.get("/api/aisles")
    assert first.status_code == 200
    assert first.json()[:3] == ["produce", "bakery", "meat"]
    seen = importlib.import_module(f"{api_pkg.__name__}.aisles").SEEN
    assert len(seen) == 2 and seen[0] is not seen[1]


# --- datetimes -------------------------------------------------------------------------


def test_naive_datetime_is_rejected(session: Session) -> None:
    naive = dt.datetime(2026, 12, 14, 18)  # noqa: DTZ001 (on purpose)
    session.add(PantryEvent(item_key="rice", type="purchase", at=naive, source="list"))
    with pytest.raises(StatementError, match="timezone"):
        session.commit()


def test_aware_datetime_comes_back_in_utc(session: Session) -> None:
    event = PantryEvent(
        item_key="rice",
        type="purchase",
        at=dt.datetime(2026, 12, 14, 18, tzinfo=ROME),
        source="list",
    )
    session.add(event)
    session.commit()
    session.expire_all()
    stored = session.get(PantryEvent, event.id)
    assert stored is not None
    assert stored.at == dt.datetime(2026, 12, 14, 17, tzinfo=dt.UTC)
    assert stored.at.utcoffset() == dt.timedelta(0)


# --- tables ----------------------------------------------------------------------------

# PIANO.md §3, field by field, plus ids, the recipe timestamps and
# recipe_ingredient.catalog_terms (search, PIANO.md §4.1). A field that no flow of
# PIANO.md uses does not belong to the schema (PIANO.md §9, point 8): a task adding a
# column adds it here too, for the flow that needs it.
EXPECTED_COLUMNS: dict[str, set[str]] = {
    "recipe": {
        "id", "title", "category", "tags", "servings", "prep_min", "cook_min", "difficulty",
        "notes", "photo", "source_url", "source_url_normalized", "is_favorite", "to_try",
        "to_try_since", "leftover_days", "language", "created_at", "updated_at", "deleted_at",
    },
    "recipe_ingredient": {
        "id", "recipe_id", "position", "group", "raw_text", "quantity", "unit",
        "ingredient_id", "mapping_source", "note", "optional", "catalog_terms",
    },
    "recipe_step": {"id", "recipe_id", "position", "group", "text"},
    "rating": {
        "id", "recipe_id", "slot_id", "date", "verdict", "stars", "effort", "notes",
        "make_again",
    },
    "ingredient_alias": {"text", "ingredient_id"},
    "meal_slot": {
        "id", "date", "meal", "kind", "recipe_id", "leftover_of_slot_id", "people",
        "guest_names", "servings", "skipped", "cooked_at", "draft_recipe_id",
        "draft_reasons", "draft_rejected",
    },
    "week_wishes": {"id", "week_start", "tags", "words", "ingredients_to_use"},
    "meal_card": {"id", "slot_id", "answered_at", "dismissed_at"},
    # FIX-12 (D11): the recipe of a done meal as it was before a change.
    "meal_dose": {"id", "slot_id", "recipe_id", "recipe_servings", "lines", "certain"},
    # T52: a "Cucina ora" outside the plan (PIANO.md §4.10) with the dose it used (D11).
    "cooking_session": {
        "id", "recipe_id", "date", "cooked_at", "servings", "recipe_servings", "lines",
        "rating_id", "dismissed_at",
    },
    "shopping_manual_item": {"id", "label", "ingredient_id", "aisle", "created_at", "done_at"},
    "shopping_cart": {"id", "item_key", "date", "pantry_event_id"},
    "aisle": {"key", "position"},
    "aisle_override": {"item_key", "aisle"},
    "pantry_product": {
        "id", "item_key", "kind", "is_stock", "stock_state", "margin", "expires_on", "unit",
    },
    # FIX-14: the product's fields before the event, for its undo.
    "pantry_event": {
        "id", "item_key", "type", "amount", "at", "source", "margin_before",
        "expires_on_before",
    },
    "product": {
        "barcode", "name", "package_amount", "package_unit", "ingredient_id", "fetched_at",
    },
    "setting": {"key", "value"},
}  # fmt: skip


def test_tables_are_exactly_those_of_the_data_model(engine: Engine) -> None:
    """Every table of PIANO.md §3 with exactly its fields; the catalog is not a table."""
    assert set(SQLModel.metadata.tables) == set(EXPECTED_COLUMNS)
    inspector = sa.inspect(engine)
    for table, columns in EXPECTED_COLUMNS.items():
        assert {c["name"] for c in inspector.get_columns(table)} == columns, table
    # ingredient_id is a catalog slug: never a foreign key.
    for table in inspector.get_table_names():
        for fk in inspector.get_foreign_keys(table):
            assert "ingredient_id" not in fk["constrained_columns"], table


def test_list_columns_save_in_place_changes(session: Session) -> None:
    recipe = _add_recipe(session, tags=["veloce"])
    recipe.tags.append("pesce")
    session.add(recipe)
    session.commit()
    session.expire_all()
    stored = session.get(Recipe, recipe.id)
    assert stored is not None and stored.tags == ["veloce", "pesce"]


def test_deleting_a_recipe_removes_its_lines_and_steps_and_frees_the_slots(
    session: Session,
) -> None:
    recipe = _add_recipe(session)
    assert recipe.id is not None
    _add_line(session, recipe, 0, "300 g di riso")
    session.add(RecipeStep(recipe_id=recipe.id, position=0, text="Tostare il riso."))
    slot = MealSlot(
        date=dt.date(2026, 12, 15),
        meal="dinner",
        kind="recipe",
        recipe_id=recipe.id,
        people=1,
        servings=1,
    )
    session.add(slot)
    session.commit()

    session.delete(recipe)
    session.commit()
    session.expire_all()

    assert session.exec(select(RecipeIngredient)).all() == []
    assert session.exec(select(RecipeStep)).all() == []
    stored_slot = session.get(MealSlot, slot.id)
    assert stored_slot is not None and stored_slot.recipe_id is None


def test_one_slot_per_date_and_meal(session: Session) -> None:
    day = dt.date(2026, 12, 15)
    session.add(MealSlot(date=day, meal="lunch", people=1, servings=1))
    session.add(MealSlot(date=day, meal="dinner", people=1, servings=1))
    session.commit()
    session.add(MealSlot(date=day, meal="dinner", people=2, servings=2))
    with pytest.raises(IntegrityError):
        session.commit()


def test_one_card_per_slot_removed_with_the_slot(session: Session) -> None:
    slot = MealSlot(date=dt.date(2026, 12, 15), meal="dinner", people=1, servings=1)
    session.add(slot)
    session.commit()
    assert slot.id is not None
    session.add(MealCard(slot_id=slot.id))
    session.commit()
    session.add(MealCard(slot_id=slot.id))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.delete(slot)
    session.commit()
    assert session.exec(select(MealCard)).all() == []


def test_manual_item_needs_a_known_aisle(session: Session) -> None:
    session.add(ShoppingManualItem(label="Carta forno", aisle="household"))
    session.commit()
    session.add(ShoppingManualItem(label="Boh", aisle="nowhere"))
    with pytest.raises(IntegrityError):
        session.commit()


# --- recipe search (FTS5) --------------------------------------------------------------


def test_search_finds_title_tags_line_text_and_catalog_names(session: Session) -> None:
    risotto = _add_recipe(session, title="Risotto cremoso", tags=["veloce"])
    _add_line(session, risotto, 0, "2 zucchine medie", ingredient_id="zucchini",
              catalog_terms="zucchina zucchine zucchini courgette")  # fmt: skip
    torta = _add_recipe(session, title="Torta salata", tags=["forno"])
    _add_line(session, torta, 0, "1 courgette grande")  # not recognized: text only
    pasta = _add_recipe(session, title="Pasta al pomodoro", tags=["pesce"])

    assert _search(session, "zucchin*") == [risotto.id]
    assert _search(session, "courgette") == [risotto.id, torta.id]
    assert _search(session, "risotto") == [risotto.id]
    assert _search(session, "tags:forno") == [torta.id]
    assert _search(session, "pesce") == [pasta.id]
    # Case and accents do not matter.
    _add_recipe(session, title="Purè di patate")
    assert len(_search(session, "PURE")) == 1


def test_search_follows_changes_and_deletions(session: Session) -> None:
    recipe = _add_recipe(session, title="Minestra")
    line = _add_line(session, recipe, 0, "1 porro")
    assert _search(session, "porro") == [recipe.id]

    # The recipes service maps the line later (or the re-parse hook does).
    line.ingredient_id = "leek"
    line.catalog_terms = "porro porri leek"
    session.add(line)
    session.commit()
    assert _search(session, "leek") == [recipe.id]

    recipe.title = "Zuppa"
    recipe.tags = ["inverno"]
    session.add(recipe)
    session.commit()
    assert _search(session, "minestra") == []
    assert _search(session, "zuppa inverno leek") == [recipe.id]

    session.delete(line)
    session.commit()
    assert _search(session, "porro") == []
    assert _search(session, "zuppa") == [recipe.id]

    session.delete(recipe)
    session.commit()
    assert _search(session, "zuppa") == []


def test_batch_migration_on_recipe_tables_with_triggers_suspended(session: Session) -> None:
    """LEZIONI.md §5: a batch rebuild of a recipe table works inside the helper, index intact."""
    recipe = _add_recipe(session, title="Lasagne")
    _add_line(session, recipe, 0, "250 g di besciamella")
    recipe_id = recipe.id
    session.close()

    with get_engine().connect() as connection:
        # As alembic/env.py does: no foreign keys while tables are rebuilt.
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        operations = Operations(MigrationContext.configure(connection))
        with recipe_fts_triggers_suspended(connection):
            with operations.batch_alter_table("recipe_ingredient", recreate="always") as batch:
                batch.add_column(sa.Column("extra", sa.String(), nullable=True))
            with operations.batch_alter_table("recipe", recreate="always") as batch:
                batch.add_column(sa.Column("extra", sa.String(), nullable=True))
        connection.commit()
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        triggers = connection.exec_driver_sql(
            "SELECT count(*) FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'recipe_fts_%'"
        ).scalar()
        found = connection.exec_driver_sql(
            "SELECT rowid FROM recipe_fts WHERE recipe_fts MATCH 'besciamella lasagne'"
        ).all()
    assert triggers == 6
    assert [row[0] for row in found] == [recipe_id]


def test_batch_migration_on_recipe_tables_fails_without_the_helper(engine: Engine) -> None:
    """The trap of LEZIONI.md §5 is real: the helper above is needed."""
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        operations = Operations(MigrationContext.configure(connection))
        with (
            pytest.raises(sa.exc.OperationalError, match="error in trigger recipe_fts_"),
            operations.batch_alter_table("recipe_ingredient", recreate="always") as batch,
        ):
            batch.add_column(sa.Column("extra", sa.String(), nullable=True))
        connection.rollback()


def test_rebuild_recipe_fts_restores_a_lost_index(session: Session) -> None:
    recipe = _add_recipe(session, title="Parmigiana")
    session.connection().exec_driver_sql("DELETE FROM recipe_fts")
    assert _search(session, "parmigiana") == []
    rebuild_recipe_fts(session.connection())
    assert _search(session, "parmigiana") == [recipe.id]
