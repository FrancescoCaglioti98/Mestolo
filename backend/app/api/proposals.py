"""Proponimi API (T25, PIANO.md §4.5): ``/api/plan/proposals``.

Thin router over ``app.services.proposals`` (rules in ``app.domain.proposals``, T24).
Every route needs the client's ``?today=YYYY-MM-DD``; ``week`` is the Monday of the
shown week (default: the week of ``today``). Contract in ``docs/API.md`` ("Proponimi").
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel

from app.api.plan import SlotOut, WeekOut
from app.api.recipes import Today
from app.db import SessionDep
from app.domain.plan import week_start
from app.services import plan as plan_service
from app.services import proposals as service
from app.services.plan import PlanError

router = APIRouter(tags=["proposals"])

Week = Annotated[dt.date | None, Query(description="Monday of the week (default: today's)")]
SlotIdPath = Annotated[int, Path(ge=1)]


class ProposeOut(BaseModel):
    outcome: Literal["proposed", "no_empty_slots", "no_recipes"]
    proposed: int
    week: WeekOut


class ChangeOut(BaseModel):
    outcome: Literal["proposed", "no_other_proposal"]
    slot: SlotOut


class AcceptOut(BaseModel):
    accepted: int
    week: WeekOut


class DiscardOut(BaseModel):
    discarded: int
    week: WeekOut


def _http(error: PlanError) -> HTTPException:
    return HTTPException(
        status_code=error.status, detail={"code": error.code, "params": error.params}
    )


def _monday(today: dt.date, week: dt.date | None) -> dt.date:
    monday = week_start(today) if week is None else week
    try:
        plan_service.check_week(monday)
    except PlanError as error:
        raise _http(error) from None
    return monday


def _week_out(session: SessionDep, monday: dt.date, today: dt.date) -> WeekOut:
    views = plan_service.read_week(session, monday, today)
    return WeekOut(week_start=monday, slots=[SlotOut.of(v) for v in views])


@router.post("/plan/proposals")
def post_proposals(session: SessionDep, today: Today, week: Week = None) -> ProposeOut:
    """ "Proponimi": a new round of drafts for the empty slots of the week from today."""
    monday = _monday(today, week)
    done = service.propose(session, monday, today)
    return ProposeOut(
        outcome=done.outcome, proposed=done.proposed, week=_week_out(session, monday, today)
    )


@router.post("/plan/proposals/slots/{slot_id}/change")
def post_change(slot_id: SlotIdPath, session: SessionDep, today: Today) -> ChangeOut:
    """ "cambia": the next best recipe for one draft, never one rejected in this round."""
    try:
        slot, proposed = service.change(session, slot_id, today)
    except PlanError as error:
        session.rollback()
        raise _http(error) from None
    view = plan_service.describe(session, [slot], today)[0]
    return ChangeOut(outcome="proposed" if proposed else "no_other_proposal", slot=SlotOut.of(view))


@router.post("/plan/proposals/accept")
def post_accept(session: SessionDep, today: Today, week: Week = None) -> AcceptOut:
    """ "Accetta tutto": every shown draft of the week becomes a planned meal."""
    monday = _monday(today, week)
    accepted = service.accept_all(session, monday, today)
    return AcceptOut(accepted=accepted, week=_week_out(session, monday, today))


@router.delete("/plan/proposals")
def delete_proposals(session: SessionDep, today: Today, week: Week = None) -> DiscardOut:
    """ "Scarta le proposte": every draft of the week goes away."""
    monday = _monday(today, week)
    discarded = service.discard(session, monday)
    return DiscardOut(discarded=discarded, week=_week_out(session, monday, today))
