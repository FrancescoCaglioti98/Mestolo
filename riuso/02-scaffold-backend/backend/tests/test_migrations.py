"""Alembic migrations (PIANO.md §8 T03).

The tests are generic: they read the revisions from ``alembic/versions`` and
the tables from the models, so they cover future migrations without changes.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import Script, ScriptDirectory
from sqlalchemy import Column, DateTime, Engine, MetaData, String, inspect
from sqlmodel import SQLModel
from sqlmodel.sql.sqltypes import UTCDateTime

import app.models  # noqa: F401  (every table in the metadata)
from app.db import DB_FILENAME, get_engine
from app.migrations import (
    BACKEND_DIR,
    alembic_config,
    current_revision,
    head_revision,
    include_object,
    upgrade_to_head,
)
from app.models.shopping import DEFAULT_AISLES


def _revisions_base_to_head() -> list[Script]:
    script = ScriptDirectory.from_config(alembic_config())
    return list(reversed(list(script.walk_revisions())))


REVISIONS = _revisions_base_to_head()


def _schema(engine: Engine) -> dict[str, str]:
    """Every object of the database (tables, indexes, triggers) with its SQL."""
    with engine.connect() as connection:
        rows = connection.exec_driver_sql(
            "SELECT type || ':' || name, COALESCE(sql, '') FROM sqlite_master"
            # sqlite_sequence: SQLite's own bookkeeping of AUTOINCREMENT (T15); it is
            # created on demand and can never be dropped, so it is not part of a migration.
            " WHERE name != 'sqlite_sequence'"
        ).all()
    return {name: sql for name, sql in rows}


def _user_tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def test_there_is_exactly_one_head() -> None:
    """Two branches adding a migration in parallel leave two heads: rebase one of them."""
    script = ScriptDirectory.from_config(alembic_config())
    assert len(script.get_heads()) == 1, script.get_heads()
    assert REVISIONS, "no migrations found"
    assert REVISIONS[0].down_revision is None


def test_upgrade_head_on_empty_database() -> None:
    engine = get_engine()
    assert current_revision(engine) is None

    upgrade_to_head(engine)

    assert current_revision(engine) == head_revision()
    model_tables = set(SQLModel.metadata.tables)
    assert model_tables <= _user_tables(engine)
    assert {
        "app_meta",
        "person",
        "recipe",
        "recipe_ingredient",
        "recipe_step",
        "cook_log",
        "meal_slot",
        "shopping_list",
        "shopping_item",
        "aisle",
    } <= model_tables


def test_upgrade_head_is_idempotent() -> None:
    engine = get_engine()
    upgrade_to_head(engine)
    before = _schema(engine)
    upgrade_to_head(engine)
    assert _schema(engine) == before


def test_first_migration_leaves_tables_of_later_tasks_out() -> None:
    """PIANO.md §8 T03: each later task creates its own tables and columns."""
    engine = get_engine()
    command.upgrade(alembic_config(engine), "0001")
    tables = _user_tables(engine)
    for later in (
        "setting",
        "custom_ingredient",
        "ingredient_alias",
        "aisle_override",
        "staple",
        "pantry_item",
        "product",
    ):
        assert later not in tables
    columns = {c["name"] for c in inspect(engine).get_columns("recipe_ingredient")}
    assert "product_id" not in columns


@pytest.mark.parametrize("revision", REVISIONS, ids=lambda r: r.revision)
def test_each_migration_upgrade_downgrade_upgrade(revision: Script) -> None:
    """For every migration: upgrade -> downgrade -1 -> upgrade, with the same schema each time."""
    engine = get_engine()
    config = alembic_config(engine)
    previous = revision.down_revision
    assert previous is None or isinstance(previous, str), "merge revisions are not expected"

    if previous is not None:
        command.upgrade(config, previous)
    schema_before = _schema(engine)

    command.upgrade(config, revision.revision)
    assert current_revision(engine) == revision.revision
    schema_after = _schema(engine)

    command.downgrade(config, "-1")
    assert current_revision(engine) == previous
    if previous is None:
        # Back to base: only the alembic bookkeeping table may remain.
        assert _user_tables(engine) <= {"alembic_version"}
    else:
        assert _schema(engine) == schema_before

    command.upgrade(config, revision.revision)
    assert current_revision(engine) == revision.revision
    assert _schema(engine) == schema_after


def test_downgrade_to_base_removes_everything(engine: Engine) -> None:
    command.downgrade(alembic_config(engine), "base")
    assert _user_tables(engine) <= {"alembic_version"}
    with engine.connect() as connection:
        leftovers = connection.exec_driver_sql(
            "SELECT type, name FROM sqlite_master"
            " WHERE tbl_name NOT IN ('alembic_version', 'sqlite_sequence')"
        ).all()
    assert leftovers == []


def test_models_match_migrations(engine: Engine) -> None:
    """The models and the migrated database agree: a schema change without a migration fails."""
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"include_object": include_object, "compare_type": True},
        )
        differences = compare_metadata(context, SQLModel.metadata)
    assert differences == []


def test_models_check_detects_a_column_without_migration(engine: Engine) -> None:
    """The check above is not vacuous: a column added to a model without migration is reported."""
    changed = MetaData(naming_convention=SQLModel.metadata.naming_convention)
    for table in SQLModel.metadata.tables.values():
        table.to_metadata(changed)
    changed.tables["person"].append_column(Column("nickname", String(), nullable=True))
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object": include_object})
        differences = compare_metadata(context, changed)
    assert [(d[0], d[3].name) for d in differences] == [("add_column", "nickname")]


def test_every_datetime_column_rejects_naive_values() -> None:
    """Every datetime column of every table uses UTCDateTime (no NaiveDatetime or DateTime)."""
    datetime_columns = [
        column
        for table in SQLModel.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, DateTime | UTCDateTime)
    ]
    assert datetime_columns, "expected some datetime columns"
    for column in datetime_columns:
        assert isinstance(column.type, UTCDateTime), f"{column.table.name}.{column.name}"


def test_starting_aisles_in_order(engine: Engine) -> None:
    with engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT key, position FROM aisle ORDER BY position").all()
    assert [key for key, _ in rows] == list(DEFAULT_AISLES)
    assert [position for _, position in rows] == list(range(len(DEFAULT_AISLES)))


def test_fts_table_and_triggers_exist_at_head(engine: Engine) -> None:
    """A later migration that rebuilds recipe tables must recreate the FTS triggers."""
    schema = _schema(engine)
    assert "table:recipe_fts" in schema
    for table in ("recipe", "ingredient", "step"):
        for event in ("ai", "au", "ad"):
            assert f"trigger:recipe_fts_{table}_{event}" in schema


def test_alembic_command_line_upgrade_head(data_dir: Path) -> None:
    """The real command ``alembic upgrade head`` on an empty database of MESTOLO_DATA_DIR."""
    env = {**os.environ, "MESTOLO_DATA_DIR": str(data_dir)}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Running upgrade  -> 0001" in result.stderr
    assert (data_dir / DB_FILENAME).exists()
    assert current_revision(get_engine()) == head_revision()
