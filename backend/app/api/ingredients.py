"""Ingredient catalog, read only: ``GET /api/ingredients`` and ``GET /api/ingredients/{id}``.

Search boxes of the recipe editor (correcting a line), the pantry ("Aggiungi") and the
wishes ("ingredienti da usare") use the list with ``q``. Contract in ``docs/API.md``.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.domain.catalog import Catalog, Ingredient
from app.services.catalog import get_catalog

router = APIRouter(tags=["ingredients"])

SEARCH_LIMIT_DEFAULT = 20
SEARCH_LIMIT_MAX = 500


class UsualPackageOut(BaseModel):
    amount: float
    unit: str


class IngredientOut(BaseModel):
    id: str
    name_it: str
    name_en: str
    synonyms_it: list[str]
    synonyms_en: list[str]
    aisle: str
    default_unit: str
    scale_type: str
    kind: str
    shelf_life_days: int
    density_g_per_ml: float | None
    piece_weight_g: float | None
    purchase_unit: str | None
    purchase_unit_g: float | None
    package_size: int | None
    usual_package: UsualPackageOut | None
    stock_candidate: bool

    @classmethod
    def of(cls, ingredient: Ingredient) -> "IngredientOut":
        package = ingredient.usual_package
        return cls(
            id=ingredient.id,
            name_it=ingredient.name_it,
            name_en=ingredient.name_en,
            synonyms_it=list(ingredient.synonyms_it),
            synonyms_en=list(ingredient.synonyms_en),
            aisle=ingredient.aisle,
            default_unit=ingredient.default_unit,
            scale_type=ingredient.scale_type,
            kind=ingredient.kind,
            shelf_life_days=ingredient.shelf_life_days,
            density_g_per_ml=ingredient.density_g_per_ml,
            piece_weight_g=ingredient.piece_weight_g,
            purchase_unit=ingredient.purchase_unit,
            purchase_unit_g=ingredient.purchase_unit_g,
            package_size=ingredient.package_size,
            usual_package=None
            if package is None
            else UsualPackageOut(amount=package.amount, unit=package.unit),
            stock_candidate=ingredient.stock_candidate,
        )


class IngredientList(BaseModel):
    items: list[IngredientOut]


CatalogDep = Annotated[Catalog, Depends(get_catalog)]


@router.get("/ingredients")
def search_ingredients(
    catalog: CatalogDep,
    q: str = "",
    limit: Annotated[int, Query(ge=1, le=SEARCH_LIMIT_MAX)] = SEARCH_LIMIT_DEFAULT,
) -> IngredientList:
    """Entries whose names or synonyms (it/en) contain ``q``, best match first."""
    found = catalog.search(q, limit=limit)
    return IngredientList(items=[IngredientOut.of(i) for i in found])


@router.get("/ingredients/{ingredient_id}")
def get_ingredient(ingredient_id: str, catalog: CatalogDep) -> IngredientOut:
    ingredient = catalog.get(ingredient_id)
    if ingredient is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "ingredient_not_found", "params": {"id": ingredient_id}},
        )
    return IngredientOut.of(ingredient)
