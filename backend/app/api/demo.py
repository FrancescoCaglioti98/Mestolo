"""Demo data API (T53, PIANO.md §8): ``POST /api/demo``, the "Carica dati di esempio" button.

The route runs the same loader as ``make seed-demo`` (``app.services.demo``), which goes
through the **public API** of this very application, in process (``httpx2.ASGITransport``):
no database write of its own. Contract in ``docs/API.md`` ("Dati di esempio").
"""

from __future__ import annotations

import asyncio

import httpx2
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.api.recipes import Today
from app.services import demo as service

router = APIRouter(tags=["demo"])

#: Base URL of the in-process client (never resolved: the transport calls the app).
_IN_PROCESS_URL = "http://mestolo.internal"


class DemoReportOut(BaseModel):
    recipes: int
    meals: int
    ratings: int
    pantry: int


def _lock(request: Request) -> asyncio.Lock:
    """One load at a time per application (a double tap must not run it twice at once)."""
    lock = getattr(request.app.state, "demo_lock", None)
    if lock is None:
        lock = request.app.state.demo_lock = asyncio.Lock()
    return lock


@router.post("/demo")
async def load_demo(request: Request, today: Today) -> DemoReportOut:
    """Load the demo data relative to the client's ``today`` (idempotent)."""
    transport = httpx2.ASGITransport(app=request.app, raise_app_exceptions=False)
    async with (
        _lock(request),
        httpx2.AsyncClient(transport=transport, base_url=_IN_PROCESS_URL) as client,
    ):
        try:
            report = await service.seed_demo(client, today)
        except service.RecipeBookNotEmptyError as error:
            raise HTTPException(
                status_code=409,
                detail={"code": "recipe_book_not_empty", "params": {"recipes": error.recipes}},
            ) from error
        except service.DemoApiError as error:
            raise HTTPException(
                status_code=500,
                detail={
                    "code": "demo_failed",
                    "params": {"step": f"{error.method} {error.path}", "status": error.status},
                },
            ) from error
    return DemoReportOut(
        recipes=report.recipes, meals=report.meals, ratings=report.ratings, pantry=report.pantry
    )
