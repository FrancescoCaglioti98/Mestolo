"""Startup hooks of the database: migrations (priority 10) and the owner profile (priority 30)."""

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.db import get_engine
from app.lifecycle import startup_hook
from app.migrations import upgrade_to_head
from app.models.person import OWNER_DEFAULT_NAME, Person


@startup_hook(priority=10, name="db.migrate")
def migrate_database() -> None:
    """Apply the pending Alembic migrations (``alembic upgrade head``)."""
    upgrade_to_head(get_engine())


def _find_owner(session: Session) -> Person | None:
    return session.exec(select(Person).where(col(Person.is_owner).is_(True))).first()


def ensure_owner_profile(session: Session) -> Person:
    """Return the owner profile, creating "Io" if there is none (idempotent).

    If another process creates the owner at the same moment, the unique index
    ``uq_person_single_owner`` rejects the second insert: the owner just
    created by the other process is read back instead.
    """
    owner = _find_owner(session)
    if owner is not None:
        return owner
    owner = Person(name=OWNER_DEFAULT_NAME, is_owner=True)
    session.add(owner)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = _find_owner(session)
        if existing is None:
            raise
        return existing
    session.refresh(owner)
    return owner


@startup_hook(priority=30, name="people.owner")
def create_owner_profile() -> None:
    with Session(get_engine()) as session:
        ensure_owner_profile(session)
