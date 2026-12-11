"""Alembic environment.

Database: the engine passed by ``app.migrations.upgrade_to_head`` (startup hook,
tests) or, from the command line, the SQLite file in ``MESTOLO_DATA_DIR``
(``app.db.database_path``), with the same pragmas as the application.

Foreign keys are switched off while the migrations run (SQLite batch
operations rebuild tables, which would otherwise cascade deletes) and
checked with ``PRAGMA foreign_key_check`` before switching them back on.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Engine
from sqlmodel import SQLModel

import app.models  # noqa: F401  (registers every table in the metadata)
from app.config import get_settings
from app.db import create_db_engine, database_path
from app.migrations import include_object, render_item

config = context.config
target_metadata = SQLModel.metadata


def _engine() -> tuple[Engine, bool]:
    """The engine to migrate and whether this module created it (and must dispose it)."""
    engine = config.attributes.get("engine")
    if isinstance(engine, Engine):
        return engine, False
    # Command line: configure logging from alembic.ini (never when called from the app).
    if config.config_file_name is not None:
        fileConfig(config.config_file_name, disable_existing_loggers=False)
    return create_db_engine(database_path(get_settings())), True


def run_migrations_offline() -> None:
    context.configure(
        url=f"sqlite:///{database_path(get_settings())}",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        include_object=include_object,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine, owned = _engine()
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            try:
                context.configure(
                    connection=connection,
                    target_metadata=target_metadata,
                    render_as_batch=True,
                    include_object=include_object,
                    render_item=render_item,
                )
                with context.begin_transaction():
                    context.run_migrations()
                connection.commit()
                violations = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise RuntimeError(f"foreign key violations after migrating: {violations}")
            finally:
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    finally:
        if owned:
            engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
