"""Application settings stored in the ``setting`` table (PIANO.md §3, "Impostazioni").

``AppSettings`` lists every key with its type and default; nothing else is read
or written. A key never written has its default (no row is created for it).
Rows whose key starts with ``internal.`` are internal state of other services
(e.g. ``app.services.recipe_lines``): they are not settings and are ignored here.

    from app.services.settings import read_settings, update_settings

    household = read_settings(session).household_size
    update_settings(session, household_size=2)

Secrets never go here: the Bring! credentials live only in environment variables
(PIANO.md §4.12); ``bring_list`` is only the name of the chosen list.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, col, select

from app.domain.limits import MAX_SERVINGS
from app.models.settings import Setting

Language = Literal["it", "en"]


class AppSettings(BaseModel):
    """Every setting with its type and default."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # People at the table by default (default of MealSlot.people, PIANO.md §4.5).
    household_size: int = Field(default=1, ge=1, le=MAX_SERVINGS)
    # Language of the UI.
    language: Language = "it"
    # Bring! list chosen in the settings (T43); None = not chosen yet.
    bring_list: str | None = None


SETTING_KEYS: tuple[str, ...] = tuple(AppSettings.model_fields)


def read_settings(session: Session) -> AppSettings:
    """The current settings: stored values over the defaults (unknown keys are ignored)."""
    rows = session.exec(select(Setting).where(col(Setting.key).in_(SETTING_KEYS))).all()
    return AppSettings.model_validate({row.key: row.value for row in rows})


def update_settings(session: Session, **changes: Any) -> AppSettings:
    """Validate and save ``changes`` (only the given keys), commit and return the new settings.

    Raises ``pydantic.ValidationError`` for an unknown key or a value of the wrong
    type, before anything is written.
    """
    current = read_settings(session)
    updated = AppSettings.model_validate({**current.model_dump(), **changes})
    for key in changes:
        value = getattr(updated, key)
        row = session.get(Setting, key)
        if row is None:
            session.add(Setting(key=key, value=value))
        else:
            row.value = value
            session.add(row)
    session.commit()
    return updated
