"""Settings of the menu in the navigation bar: ``GET`` and ``PATCH /api/settings``.

Thin router over ``app.services.settings`` (types and defaults live in ``AppSettings``).
``bring_available`` only says whether the Bring! credentials are configured on the
server; the credentials themselves never appear. Contract in ``docs/API.md``.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import bring_configured
from app.db import SessionDep
from app.services.plan import follow_household
from app.services.settings import AppSettings, read_settings, update_settings

router = APIRouter(tags=["settings"])


class SettingsOut(BaseModel):
    household_size: int
    language: Literal["it", "en"]
    bring_list: str | None
    bring_available: bool

    @classmethod
    def of(cls, settings: AppSettings) -> "SettingsOut":
        return cls(
            household_size=settings.household_size,
            language=settings.language,
            bring_list=settings.bring_list,
            bring_available=bring_configured(),
        )


class SettingsPatch(BaseModel):
    """Only the keys present in the body change. Values are checked by ``AppSettings``."""

    model_config = ConfigDict(extra="forbid")

    household_size: int | None = None
    language: str | None = None
    bring_list: str | None = None


@router.get("/settings")
def get_settings(session: SessionDep) -> SettingsOut:
    return SettingsOut.of(read_settings(session))


@router.patch("/settings")
def patch_settings(body: SettingsPatch, session: SessionDep) -> SettingsOut:
    changes = {key: getattr(body, key) for key in body.model_fields_set}
    if "bring_list" in changes:
        name = (changes["bring_list"] or "").strip()
        changes["bring_list"] = name or None
    before = read_settings(session).household_size
    try:
        updated = update_settings(session, **changes)
    except ValidationError as error:
        key = str(error.errors()[0]["loc"][0])
        raise HTTPException(
            status_code=400, detail={"code": "invalid_setting", "params": {"key": key}}
        ) from error
    # The empty plan slots that still have the old default of people follow (T20).
    follow_household(session, before, updated.household_size)
    return SettingsOut.of(updated)
