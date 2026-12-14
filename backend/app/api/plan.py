"""Weekly plan API (T20, PIANO.md §4.5): ``/api/plan``.

Thin router over ``app.services.plan`` (rules in ``app.domain.plan`` and
``app.domain.leftovers``). Every route that depends on the day needs the client's
``?today=YYYY-MM-DD``. Contract in ``docs/API.md`` ("Piano").
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from app.api.recipes import Today
from app.db import SessionDep
from app.domain.limits import MAX_SERVINGS
from app.domain.plan import MAX_GUEST_NAME_LENGTH, MAX_GUEST_NAMES, clean_guest_names, week_start
from app.domain.recipes import total_minutes
from app.models.recipes import Recipe
from app.services import plan as service
from app.services.catalog import get_catalog
from app.services.plan import PlanError, SlotView
from app.services.recipes import photo_url

router = APIRouter(tags=["plan"])

SlotIdPath = Annotated[int, Path(ge=1)]


# --- schemas ---------------------------------------------------------------------------


class MealRefOut(BaseModel):
    date: dt.date
    meal: str


class LeftoverOfOut(MealRefOut):
    slot_id: int


class SlotRecipeOut(BaseModel):
    id: int
    title: str
    category: str
    photo_url: str | None
    total_min: int | None
    deleted: bool


class DraftOut(BaseModel):
    """The Proponimi draft of an empty slot (T25): the recipe and the positive reasons."""

    recipe: SlotRecipeOut
    reasons: list[dict[str, Any]]


def _recipe_out(recipe: Recipe) -> SlotRecipeOut:
    assert recipe.id is not None
    deleted = recipe.deleted_at is not None
    return SlotRecipeOut(
        id=recipe.id,
        title=recipe.title,
        category=recipe.category,
        photo_url=None if deleted else photo_url(recipe),
        total_min=total_minutes(recipe.prep_min, recipe.cook_min),
        deleted=deleted,
    )


def _reason_out(reason: Any) -> dict[str, Any]:
    """A stored reason ``{"code", "params"}``; an ingredient of the catalog gets its names
    (data for the UI's sentence, never a sentence)."""
    code = str(reason.get("code", "")) if isinstance(reason, dict) else ""
    raw = reason.get("params") if isinstance(reason, dict) else None
    params: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    ingredient_id = params.get("ingredient_id")
    if isinstance(ingredient_id, str):
        ingredient = get_catalog().get(ingredient_id)
        if ingredient is not None:
            params["name_it"] = ingredient.name_it
            params["name_en"] = ingredient.name_en
    return {"code": code, "params": params}


class LeftoversOut(BaseModel):
    spare_servings: int
    until: dt.date
    target: MealRefOut | None
    slot_ids: list[int]


class SlotOut(BaseModel):
    id: int
    date: dt.date
    meal: str
    kind: str
    recipe: SlotRecipeOut | None
    people: int
    guest_names: list[str]
    servings: int
    skipped: bool
    cooked_at: dt.datetime | None
    done: bool
    can_skip: bool
    leftovers: LeftoversOut | None
    leftover_of: LeftoverOfOut | None
    leftover_issue: str | None
    draft_recipe_id: int | None
    draft_reasons: list[object]
    draft: DraftOut | None

    @classmethod
    def of(cls, view: SlotView) -> SlotOut:
        slot, recipe = view.slot, view.recipe
        assert slot.id is not None
        recipe_out = None
        if recipe is not None and recipe.id is not None:
            recipe_out = _recipe_out(recipe)
        draft = None
        if view.draft is not None:
            draft = DraftOut(
                recipe=_recipe_out(view.draft),
                reasons=[_reason_out(reason) for reason in slot.draft_reasons],
            )
        leftovers = None
        if view.leftovers is not None:
            target = view.leftovers.target
            leftovers = LeftoversOut(
                spare_servings=view.leftovers.spare_servings,
                until=view.leftovers.until,
                target=None if target is None else MealRefOut(date=target.on, meal=target.meal),
                slot_ids=view.leftovers.slot_ids,
            )
        origin = view.origin
        return cls(
            id=slot.id,
            date=slot.date,
            meal=slot.meal,
            kind=slot.kind,
            recipe=recipe_out,
            people=slot.people,
            guest_names=list(slot.guest_names),
            servings=slot.servings,
            skipped=slot.skipped,
            cooked_at=slot.cooked_at,
            done=view.done,
            can_skip=view.can_skip,
            leftovers=leftovers,
            leftover_of=None
            if origin is None or origin.id is None
            else LeftoverOfOut(slot_id=origin.id, date=origin.date, meal=origin.meal),
            leftover_issue=view.leftover_issue,
            draft_recipe_id=slot.draft_recipe_id,
            draft_reasons=list(slot.draft_reasons),
            draft=draft,
        )


class WeekOut(BaseModel):
    week_start: dt.date
    slots: list[SlotOut]


class SlotList(BaseModel):
    items: list[SlotOut]


class SlotChangeOut(BaseModel):
    slot: SlotOut
    flagged_leftovers: list[SlotOut]


class LeftoversIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_slot_id: int | None = Field(default=None, ge=1)


class LeftoversPutOut(BaseModel):
    slot: SlotOut
    origin: SlotOut


class StringList(BaseModel):
    items: list[str]


class PastWeekOut(BaseModel):
    week_start: dt.date
    meals: int
    titles: list[str]


class PastWeekList(BaseModel):
    items: list[PastWeekOut]


class RepeatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_week: dt.date
    target_week: dt.date


class RepeatOut(BaseModel):
    copied: int
    leftovers_copied: int
    week: WeekOut


class SlotPatch(BaseModel):
    """Body of ``PATCH /api/plan/slots/{id}``: only the keys present change."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["empty", "recipe", "free", "out"] | None = None
    recipe_id: int | None = Field(default=None, ge=1)
    people: int | None = Field(default=None, ge=1, le=MAX_SERVINGS)
    servings: int | None = Field(default=None, ge=1, le=MAX_SERVINGS)
    guest_names: list[str] | None = Field(default=None, max_length=MAX_GUEST_NAMES * 2)
    skipped: StrictBool | None = None

    @field_validator("guest_names")
    @classmethod
    def _names(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        names = clean_guest_names(value)
        if len(names) > MAX_GUEST_NAMES or any(len(n) > MAX_GUEST_NAME_LENGTH for n in names):
            raise ValueError(
                f"at most {MAX_GUEST_NAMES} guest names of {MAX_GUEST_NAME_LENGTH} characters"
            )
        return list(names)

    @model_validator(mode="after")
    def _not_empty(self) -> SlotPatch:
        if not self.model_fields_set:
            raise ValueError("the body must change at least one key")
        for key in self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self

    def to_changes(self) -> service.SlotChanges:
        return service.SlotChanges(
            kind=self.kind,
            recipe_id=self.recipe_id,
            people=self.people,
            servings=self.servings,
            guest_names=self.guest_names,
            skipped=self.skipped,
        )


# --- helpers ---------------------------------------------------------------------------


def _http(error: PlanError) -> HTTPException:
    return HTTPException(
        status_code=error.status, detail={"code": error.code, "params": error.params}
    )


def _week_out(session: SessionDep, monday: dt.date, today: dt.date) -> WeekOut:
    views = service.read_week(session, monday, today)
    return WeekOut(week_start=monday, slots=[SlotOut.of(v) for v in views])


# --- routes ----------------------------------------------------------------------------


@router.get("/plan")
def get_week(
    session: SessionDep, today: Today, week: Annotated[dt.date | None, Query()] = None
) -> WeekOut:
    """The 14 slots of a week (default: the week of ``today``), created if missing."""
    monday = week_start(today) if week is None else week
    try:
        service.check_week(monday)
    except PlanError as error:
        raise _http(error) from None
    return _week_out(session, monday, today)


@router.get("/plan/upcoming")
def get_upcoming(session: SessionDep, today: Today) -> SlotList:
    """The next 14 meals from ``today`` ("Aggiungi al piano")."""
    return SlotList(items=[SlotOut.of(v) for v in service.read_upcoming(session, today)])


@router.get("/plan/guest-names")
def get_guest_names(session: SessionDep) -> StringList:
    return StringList(items=list(service.guest_names(session)))


@router.get("/plan/past-weeks")
def get_past_weeks(session: SessionDep, today: Today) -> PastWeekList:
    weeks = service.past_weeks(session, today)
    return PastWeekList(
        items=[PastWeekOut(week_start=w.week_start, meals=w.meals, titles=w.titles) for w in weeks]
    )


@router.patch("/plan/slots/{slot_id}")
def patch_slot(
    slot_id: SlotIdPath, body: SlotPatch, session: SessionDep, today: Today
) -> SlotChangeOut:
    try:
        slot, flagged = service.update_slot(
            session, service.get_slot(session, slot_id), body.to_changes(), today
        )
    except PlanError as error:
        session.rollback()
        raise _http(error) from None
    views = service.describe(session, [slot, *flagged], today)
    return SlotChangeOut(
        slot=SlotOut.of(views[0]), flagged_leftovers=[SlotOut.of(v) for v in views[1:]]
    )


@router.post("/plan/slots/{slot_id}/leftovers")
def post_leftovers(
    slot_id: SlotIdPath,
    session: SessionDep,
    today: Today,
    body: Annotated[LeftoversIn | None, Body()] = None,
) -> LeftoversPutOut:
    """ "Metti negli avanzi": the first suitable empty slot, or the chosen one."""
    target_id = None if body is None else body.target_slot_id
    try:
        origin = service.get_slot(session, slot_id)
        target = service.put_leftovers(session, origin, target_id, today)
    except PlanError as error:
        session.rollback()
        raise _http(error) from None
    views = service.describe(session, [target, origin], today)
    return LeftoversPutOut(slot=SlotOut.of(views[0]), origin=SlotOut.of(views[1]))


@router.post("/plan/repeat")
def post_repeat(body: RepeatIn, session: SessionDep, today: Today) -> RepeatOut:
    """ "Ripeti una settimana passata": copy into the empty slots of the target week."""
    try:
        done = service.repeat_week(session, body.source_week, body.target_week, today)
    except PlanError as error:
        session.rollback()
        raise _http(error) from None
    return RepeatOut(
        copied=done.copied,
        leftovers_copied=done.leftovers_copied,
        week=_week_out(session, body.target_week, today),
    )
