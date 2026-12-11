"""Inputs of the pantry estimate from the plan (T31, PIANO.md §4.8 "Ingressi del dominio").

Pure functions, no I/O, no clock: ``today`` is always an argument. The service reads the
plan slots (``shopping.PlannedMeal``, the same shape the shopping list uses) and the
catalog; here we decide which meals consume what. The estimate itself is
``app.domain.pantry.estimate``.

- ``meal_uses``: one ``pantry.Use`` per **done** meal (``recipes.is_done``: a ``recipe``
  slot, not skipped, before ``today`` or cooked) and per product of its lines, with the
  recipe dose scaled to the meal's servings, in the product unit (T08 ``aggregate``).
  Skipped meals, leftovers (their dose is the origin's), future meals, optional lines,
  unrecognized lines (not tracked, §4.3) and water (``NEVER_SHOPPED``) give no use. A
  part that cannot be converted into the product unit gives a use without quantity
  (rule 2); a "q.b." or pinch line a use without quantity with ``to_taste`` (D9).
  Off-plan cooking (the cooking mode, T52) comes in ``cooking`` with ``source="cooking"``.
- ``horizon_needs``: the need of the meals from ``today`` to Sunday (the list's horizon)
  in the product unit, ``None`` when no line quantifies it: the amount of a
  "ce l'ho" / "abbastanza" answer and the ``need`` of ``pantry.calibrate`` (rule 5).
- ``catalog_product``, ``text_product``: the ``pantry.Product`` of a stored product.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from app.domain.catalog import Ingredient
from app.domain.pantry import (
    TEXT_PRODUCT_SHELF_LIFE_DAYS,
    Kind,
    Product,
    Unit,
    Use,
    UseSource,
)
from app.domain.recipes import MealRecord, is_done
from app.domain.shopping import (
    NEVER_SHOPPED,
    NeedEntry,
    PlannedMeal,
    ShoppingCatalog,
    meals_in_horizon,
    plan_need,
)


@dataclass(frozen=True, slots=True)
class StoredProduct:
    """The columns of a ``pantry_product`` row that the estimate needs."""

    item_key: str
    kind: Kind
    is_stock: bool
    unit: Unit
    margin: float
    expires_on: date | None = None


def _entry_uses(entry: NeedEntry, ingredient: Ingredient, on: date, source: UseSource) -> list[Use]:
    uses: list[Use] = []
    amounts = list(entry.amounts)
    if amounts and amounts[0].unit == ingredient.default_unit:
        uses.append(Use(on, amounts.pop(0).quantity, source))
    # Whatever is left cannot be converted into the product unit: an unknown amount.
    uses.extend(Use(on, None, source) for _ in amounts[:1])
    if entry.to_taste:
        uses.append(Use(on, None, source, to_taste=True))
    return uses


def _uses_of(
    meal: PlannedMeal, catalog: ShoppingCatalog, source: UseSource, into: dict[str, list[Use]]
) -> None:
    for entry in plan_need((meal,), catalog):
        if entry.ingredient_id is None or entry.ingredient_id in NEVER_SHOPPED:
            continue
        ingredient = catalog.get(entry.ingredient_id)
        if ingredient is None:
            continue
        into.setdefault(entry.key, []).extend(_entry_uses(entry, ingredient, meal.on, source))


def meal_uses(
    meals: Iterable[PlannedMeal],
    today: date,
    catalog: ShoppingCatalog,
    *,
    cooking: Iterable[PlannedMeal] = (),
) -> dict[str, tuple[Use, ...]]:
    """``item_key`` → the uses of the done meals (and of the off-plan cooking), by day."""
    found: dict[str, list[Use]] = {}
    for meal in meals:
        if is_done(MealRecord(meal.on, meal.kind, meal.skipped, meal.cooked), today):
            _uses_of(meal, catalog, "plan", found)
    for meal in cooking:
        if meal.on <= today:
            _uses_of(meal, catalog, "cooking", found)
    return {key: tuple(sorted(uses, key=lambda u: u.on)) for key, uses in found.items()}


def horizon_needs(
    meals: Iterable[PlannedMeal], today: date, catalog: ShoppingCatalog
) -> dict[str, float | None]:
    """``item_key`` → the need from ``today`` to Sunday in the product unit (``None`` = no
    quantity: only "q.b." lines or units that do not convert). Unrecognized lines and
    water are left out (the pantry does not track them)."""
    needs: dict[str, float | None] = {}
    for entry in plan_need(meals_in_horizon(meals, today), catalog):
        if entry.ingredient_id is None or entry.ingredient_id in NEVER_SHOPPED:
            continue
        ingredient = catalog.get(entry.ingredient_id)
        if ingredient is None:
            continue
        first = entry.amounts[0] if entry.amounts else None
        needs[entry.key] = (
            first.quantity if first is not None and first.unit == ingredient.default_unit else None
        )
    return needs


def catalog_product(stored: StoredProduct, ingredient: Ingredient) -> Product:
    """The estimate's input for a catalog product: shelf life and usual pack from the
    catalog, kind and stock flag as the user set them."""
    return Product(
        item_key=stored.item_key,
        kind=stored.kind,
        is_stock=stored.is_stock,
        unit=stored.unit,
        margin=stored.margin,
        shelf_life_days=ingredient.shelf_life_days,
        usual_package=ingredient.usual_package,
        expires_on=stored.expires_on,
    )


def text_product(stored: StoredProduct) -> Product:
    """The estimate's input for a product known only by its text (no usual pack)."""
    return Product(
        item_key=stored.item_key,
        kind=stored.kind,
        is_stock=stored.is_stock,
        unit=stored.unit,
        margin=stored.margin,
        shelf_life_days=TEXT_PRODUCT_SHELF_LIFE_DAYS,
        expires_on=stored.expires_on,
    )


def amount_level(
    amount: float | None, reference: float | None, package: float | None
) -> float | None:
    """Fill of the bar in the page: ``amount`` over the last aligned amount (or the usual
    pack when that is missing or zero), between 0 and 1; ``None`` when unknown."""
    if amount is None:
        return None
    base = reference if reference is not None and reference > 0 else package
    if base is None or base <= 0:
        return None
    return max(0.0, min(1.0, amount / base))


def tab_of(kind: Kind, is_stock: bool) -> str:
    """The page tab of a product: ``stock``, else ``fresh`` / ``long_life`` (§4.8)."""
    return "stock" if is_stock else kind
