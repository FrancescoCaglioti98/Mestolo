"""Typed settings stored in the ``setting`` table (PIANO.md §3, "Impostazioni")."""

import pytest
from pydantic import ValidationError
from sqlmodel import Session, select

from app.models.settings import Setting
from app.services.settings import AppSettings, read_settings, update_settings


def test_defaults_without_any_row(session: Session) -> None:
    settings = read_settings(session)
    assert settings == AppSettings(household_size=1, language="it", bring_list=None)
    assert session.exec(select(Setting)).all() == []


def test_update_saves_only_the_given_keys_with_their_types(session: Session) -> None:
    update_settings(session, household_size=3, bring_list="Casa")
    session.expire_all()

    settings = read_settings(session)
    assert settings.household_size == 3
    assert settings.bring_list == "Casa"
    assert settings.language == "it"
    assert {row.key: row.value for row in session.exec(select(Setting)).all()} == {
        "household_size": 3,
        "bring_list": "Casa",
    }

    update_settings(session, household_size=2, bring_list=None)
    session.expire_all()
    assert read_settings(session) == AppSettings(household_size=2, bring_list=None)


@pytest.mark.parametrize(
    "changes",
    [{"household_size": 0}, {"language": "fr"}, {"allergies": ["milk"]}],
    ids=["household_size<1", "unknown language", "unknown key"],
)
def test_invalid_changes_are_rejected_before_writing(
    session: Session, changes: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        update_settings(session, **changes)
    assert session.exec(select(Setting)).all() == []
