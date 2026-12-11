"""Alembic from code: configuration, ``upgrade_to_head`` and autogenerate helpers.

The migrations live in ``backend/alembic/versions``. They run:
- at startup, from the ``db.migrate`` hook (priority 10, ``app.hooks.database``);
- from the command line, in ``backend/``: ``uv run alembic upgrade head``
  (the database is the one of ``MESTOLO_DATA_DIR``, see ``alembic/env.py``).

Migrations do not import application code, with one exception: the helpers
of this module meant for migrations (``recipe_fts_triggers_suspended``,
``rebuild_recipe_fts``). They do not encode the schema and must stay backward
compatible.

New migration (in ``backend/``)::

    uv run alembic revision --autogenerate --rev-id 0002 -m "add something"

then review the generated file (autogenerate ignores the FTS5 table and its
triggers, see ``include_object``) and run ``make test``: ``tests/test_migrations.py``
checks upgrade/downgrade of every revision and that models = migrations.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine

BACKEND_DIR = Path(__file__).resolve().parent.parent
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
SCRIPT_LOCATION = BACKEND_DIR / "alembic"

# Tables created by the migrations but not described by the models:
# the FTS5 table of the recipes and its shadow tables (recipe_fts_data, ...).
UNMODELLED_TABLE_PREFIXES = ("recipe_fts",)
# Name prefix of the triggers that keep recipe_fts in sync (migration 0001):
# recipe_fts_recipe_{ai,au,ad} and recipe_fts_ingredient_{ai,au,ad}.
RECIPE_FTS_TRIGGER_PREFIX = "recipe_fts_"


def alembic_config(engine: Engine | None = None) -> Config:
    """Alembic configuration; with ``engine`` the migrations run on that engine."""
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(SCRIPT_LOCATION))
    if engine is not None:
        config.attributes["engine"] = engine
    return config


def upgrade_to_head(engine: Engine) -> None:
    """Apply every pending migration (``alembic upgrade head``) to ``engine``'s database."""
    command.upgrade(alembic_config(engine), "head")


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


@contextmanager
def recipe_fts_triggers_suspended(bind: Connection) -> Iterator[None]:
    """Drop the recipe FTS triggers for the duration of the block, then restore and reindex.

    **Required** in a migration that rebuilds ``recipe`` or ``recipe_ingredient``
    with a batch "move and copy" (``drop_column``, ``alter_column``, a new foreign
    key or constraint, ``recreate="always"``, ...). The triggers of each of these
    tables read the other one, so SQLite refuses the final ``ALTER TABLE ...
    RENAME`` of the batch ("error in trigger recipe_fts_...: no such table")
    while they exist (LEZIONI.md §5). Usage in a migration::

        from app.migrations import recipe_fts_triggers_suspended

        def upgrade() -> None:
            with recipe_fts_triggers_suspended(op.get_bind()):
                with op.batch_alter_table("recipe_ingredient") as batch_op:
                    batch_op.alter_column("note", nullable=True)

    The helper does not encode the schema: it saves the ``CREATE TRIGGER``
    statements found in the database, drops them, runs the block, re-creates
    them as they were and rebuilds the whole index (``recipe_fts`` emptied, then
    every recipe refreshed through its ``AFTER UPDATE`` trigger). A migration
    that redefines the FTS table or triggers themselves must not run inside this
    block. It needs a database connection (not available in offline ``--sql`` mode).
    """
    triggers = bind.exec_driver_sql(
        "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' "
        "AND substr(name, 1, ?) = ? ORDER BY name",
        (len(RECIPE_FTS_TRIGGER_PREFIX), RECIPE_FTS_TRIGGER_PREFIX),
    ).all()
    for name, _sql in triggers:
        bind.exec_driver_sql(f'DROP TRIGGER "{name}"')
    yield
    for _name, sql in triggers:
        bind.exec_driver_sql(sql)
    rebuild_recipe_fts(bind)


def rebuild_recipe_fts(bind: Connection) -> None:
    """Rebuild the whole search index from the recipe tables, through the triggers."""
    bind.exec_driver_sql("DELETE FROM recipe_fts")
    bind.exec_driver_sql("UPDATE recipe SET title = title")


def include_object(
    obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any
) -> bool:
    """Autogenerate filter: ignore the tables that are not in the models (FTS5)."""
    table_name = name if type_ == "table" else getattr(getattr(obj, "table", None), "name", None)
    return not (table_name and table_name.startswith(UNMODELLED_TABLE_PREFIXES))


def render_item(type_: str, obj: Any, autogen_context: Any) -> str | bool:
    """Render SQLModel column types as plain SQLAlchemy types in generated migrations.

    Migrations must not depend on application code that may change later.
    """
    if type_ == "type":
        from sqlmodel.sql.sqltypes import AutoString, UTCDateTime

        if isinstance(obj, UTCDateTime):
            return "sa.DateTime(timezone=True)"
        if isinstance(obj, AutoString):
            return "sa.String()"
    return False
