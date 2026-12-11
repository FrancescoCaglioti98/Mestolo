"""Startup hook of the database: Alembic migrations (priority 10, PIANO.md §2)."""

from app.db import get_engine
from app.lifecycle import startup_hook
from app.migrations import upgrade_to_head


@startup_hook(priority=10, name="db.migrate")
def migrate_database() -> None:
    """Apply the pending Alembic migrations (``alembic upgrade head``)."""
    upgrade_to_head(get_engine())
