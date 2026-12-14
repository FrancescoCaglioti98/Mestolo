"""Barcode API (T32, PIANO.md §4.11): ``/api/barcodes``.

Thin router over ``app.services.barcode`` (rules in ``app.domain.barcode``). The Open
Food Facts client is a dependency (``off_client_dependency``): the tests replace it, so
they never use the network. Contract in ``docs/API.md`` ("Codice a barre").
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel

from app.api.ingredients import IngredientOut
from app.api.pantry import AddIn, PantryItemOut
from app.api.recipes import Today
from app.db import SessionDep
from app.services import barcode as service
from app.services import pantry
from app.services.barcode import BarcodeError, OffClient, OffUnavailable
from app.services.catalog import get_catalog
from app.services.pantry import PantryError

router = APIRouter(tags=["barcode"])

Code = Annotated[str, Path(min_length=1, max_length=40, description="digits read by the phone")]


def off_client_dependency() -> OffClient:
    """The Open Food Facts client (replaced in the tests: never the network there)."""
    return service.real_off_client()


OffClientDep = Annotated[OffClient, Depends(off_client_dependency)]


class PackageOut(BaseModel):
    amount: float
    unit: Literal["g", "ml", "piece"]


class BarcodeOut(BaseModel):
    barcode: str
    status: Literal["found", "unknown"]
    name: str | None
    ingredient: IngredientOut | None
    quantity: PackageOut | None


class BarcodeAddIn(AddIn):
    """Body of ``POST /api/barcodes/{code}/pantry``: "Aggiungi" without ``source``."""

    source: Literal["barcode"] = "barcode"


def _http(error: BarcodeError | PantryError) -> HTTPException:
    return HTTPException(
        status_code=error.status, detail={"code": error.code, "params": error.params}
    )


@router.get("/barcodes/{code}")
def get_barcode(code: Code, session: SessionDep, client: OffClientDep) -> BarcodeOut:
    """The product of a code: local cache, then Open Food Facts."""
    try:
        found = service.lookup(session, get_catalog(), client, code)
    except BarcodeError as error:
        raise _http(error) from None
    except OffUnavailable:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "off_unavailable", "params": {}},
        ) from None
    return BarcodeOut(
        barcode=found.barcode,
        status=found.status,
        name=found.name,
        ingredient=None if found.ingredient is None else IngredientOut.of(found.ingredient),
        quantity=None
        if found.quantity is None
        else PackageOut.model_validate(
            {"amount": found.quantity.amount, "unit": found.quantity.unit}
        ),
    )


@router.post("/barcodes/{code}/pantry", status_code=status.HTTP_201_CREATED)
def post_barcode_pantry(
    code: Code, body: BarcodeAddIn, session: SessionDep, today: Today
) -> PantryItemOut:
    """ "Aggiungi" of the product read: purchase event, code kept with the product."""
    try:
        row = service.add_to_pantry(
            session,
            today,
            code,
            ingredient_id=body.ingredient_id,
            label=body.label,
            quantity=None if body.quantity is None else body.quantity.to_quantity(),
            expires_on=body.expires_on,
        )
    except (BarcodeError, PantryError) as error:
        session.rollback()
        raise _http(error) from None
    return PantryItemOut.of(pantry.read_product(session, today, row.item_key))
