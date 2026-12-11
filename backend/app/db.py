"""SQLite engine and per-request sessions.

- The database is a single SQLite file in the data folder (``MESTOLO_DATA_DIR``).
- Every connection gets the same pragmas: WAL journal, foreign keys enforced,
  a busy timeout (see ``_apply_pragmas``).
- The engine is cached; tests reset it with ``reset_engine()`` (the
  ``tests/conftest.py`` fixtures do it for every test).
- Routers get a session per request with the ``SessionDep`` dependency::

      from app.db import SessionDep

      @router.get("/aisles")
      def list_aisles(session: SessionDep) -> list[Aisle]:
          return list(session.exec(select(Aisle).order_by(Aisle.position)).all())

The schema is never created here: Alembic migrations own it (``app.migrations``).
"""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy import Engine, event
from sqlmodel import Session, create_engine

from app.config import Settings, get_settings

DB_FILENAME = "mestolo.db"
# Milliseconds a connection waits for a lock held by another one before failing.
BUSY_TIMEOUT_MS = 5000


def database_path(settings: Settings) -> Path:
    """Path of the SQLite file inside the data folder."""
    return settings.data_dir / DB_FILENAME


def database_url(path: Path) -> str:
    return f"sqlite:///{path}"


def _apply_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()


def create_db_engine(path: Path) -> Engine:
    """Create an engine on the SQLite file ``path`` (its folder is created if missing)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(database_url(path), connect_args={"check_same_thread": False})
    event.listen(engine, "connect", _apply_pragmas)
    return engine


@lru_cache
def get_engine() -> Engine:
    """The application engine, on the database of the configured data folder."""
    return create_db_engine(database_path(get_settings()))


def reset_engine() -> None:
    """Dispose the cached engine (if any) so the next ``get_engine()`` reads the settings again."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_engine.cache_clear()


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, closed at the end of the request."""
    with Session(get_engine()) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
