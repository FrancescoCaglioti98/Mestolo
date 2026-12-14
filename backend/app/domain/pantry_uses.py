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
- D11 (``DONE_MEAL_DOSE_RULE``): a done meal whose recipe changed afterwards counts
  with the recipe **as it was when it was cooked**. The service keeps the old versions
  (``PastDose``, written before every change for the meals ``past_dose_certainty``
  names) and passes them in ``past_doses``; ``dose_versions`` says which versions the
  meal may have used and ``meal_uses`` counts, product by product, the one that uses
  the most (``join_uses``): when the day of the change does not tell (a change on the
  day of the meal, or the re-analysis at startup), the estimate stays the lower one.
- ``horizon_needs``: the need of the meals from ``today`` to Sunday (the list's horizon)
  in the product unit, ``None`` when no line quantifies it: the amount of a
  "ce l'ho" / "abbastanza" answer and the ``need`` of ``pantry.calibrate`` (rule 5).
  ``next_day_needs``: the same for the meals of today and tomorrow (urgent questions).
- ``catalog_product``, ``text_product``: the ``pantry.Product`` of a stored product.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

from app.domain.catalog import Ingredient
from app.domain.pantry import (
    DONE_MEAL_DOSE_RULE,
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
    RECIPE_SLOT,
    NeedEntry,
    PlannedMeal,
    ShoppingCatalog,
    meals_in_horizon,
    plan_need,
)
from app.domain.types import ParsedLine, SlotId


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


@dataclass(frozen=True, slots=True)
class PastDose:
    """A version of the recipe of a meal kept before a change of its lines or servings.

    ``certain``: the meal surely used this version (the change came on a later day, or
    after the meal was cooked); otherwise it may also have used a later one.
    """

    recipe_servings: int
    lines: tuple[ParsedLine, ...]
    certain: bool


def past_dose_certainty(on: date, cooked: bool, change_day: date | None) -> bool | None:
    """Whether a meal of a recipe keeps the version before a change made on ``change_day``
    (the client's day; ``None`` = unknown, the re-analysis at startup).

    ``True``: the meal surely used it (cooked already, or a day before the change);
    ``False``: it may have (the day of the change, not cooked yet; or the day is
    unknown: in doubt every meal keeps it); ``None``: the change applies to the meal (a
    later day). Skipped meals keep it too: "saltato" can be undone.
    """
    if cooked:
        return True
    if change_day is None or on == change_day:
        return False
    return True if on < change_day else None


def dose_versions(meal: PlannedMeal, doses: Sequence[PastDose]) -> tuple[PlannedMeal, ...]:
    """The versions of the recipe a done meal may have used (D11, ``DONE_MEAL_DOSE_RULE``).

    (a) "as_cooked": the kept versions, plus the current recipe unless one of them is
    certain; (b) "lowest_estimate": the kept versions and the current recipe;
    (c) "current": the current recipe only. Each version is scaled to the meal's own
    ``servings`` (changing the servings of a past meal stays valid).
    """
    if DONE_MEAL_DOSE_RULE == "current" or not doses:
        return (meal,)
    kept = tuple(
        replace(meal, recipe_servings=max(1, dose.recipe_servings), lines=dose.lines)
        for dose in doses
    )
    if DONE_MEAL_DOSE_RULE == "as_cooked" and any(dose.certain for dose in doses):
        return kept
    return (*kept, meal)


def join_uses(versions: Sequence[Sequence[Use]], on: date, source: UseSource) -> list[Use]:
    """The uses of one product by one meal when it may have used several versions: the
    largest known amount, plus a use without quantity and a "q.b." use if any version
    has one (in doubt the estimate is lower and the confidence too)."""
    if len(versions) == 1:
        return list(versions[0])
    known = [
        max((use.amount for use in uses if use.amount is not None), default=0.0)
        for uses in versions
        if any(use.amount is not None for use in uses)
    ]
    found = [u for uses in versions for u in uses]
    joined = [Use(on, max(known), source)] if known else []
    if any(u.amount is None and not u.to_taste for u in found):
        joined.append(Use(on, None, source))
    if any(u.to_taste for u in found):
        joined.append(Use(on, None, source, to_taste=True))
    return joined


#: The uses of a dose of a recipe, without their day: (lines, recipe servings, meal
#: servings, source) → ``item_key`` → uses (T60: a year of meals repeats the same recipes).
_UsesCache = dict[tuple[tuple[ParsedLine, ...], int, int, UseSource], dict[str, list[Use]]]


def _uses_of(
    meal: PlannedMeal,
    catalog: ShoppingCatalog,
    source: UseSource,
    cache: _UsesCache | None = None,
) -> dict[str, list[Use]]:
    """The uses of one meal. They depend only on the dose (lines and servings), not on the
    meal: with ``cache`` (one per call, the catalog does not change) each dose is computed
    once and dated with the day of the meal."""
    if cache is None:
        return _dose_uses(meal, catalog, source)
    key = (meal.lines, meal.recipe_servings, meal.servings, source)
    found = cache.get(key)
    if found is None:
        found = cache[key] = _dose_uses(meal, catalog, source)
    return {item: [replace(use, on=meal.on) for use in uses] for item, uses in found.items()}


def _dose_uses(
    meal: PlannedMeal, catalog: ShoppingCatalog, source: UseSource
) -> dict[str, list[Use]]:
    found: dict[str, list[Use]] = {}
    for entry in plan_need((meal,), catalog):
        if entry.ingredient_id is None or entry.ingredient_id in NEVER_SHOPPED:
            continue
        ingredient = catalog.get(entry.ingredient_id)
        if ingredient is None:
            continue
        found.setdefault(entry.key, []).extend(_entry_uses(entry, ingredient, meal.on, source))
    return found


def _done_meal_uses(
    meal: PlannedMeal,
    doses: Sequence[PastDose],
    catalog: ShoppingCatalog,
    source: UseSource,
    into: dict[str, list[Use]],
    cache: _UsesCache | None = None,
) -> None:
    by_version = [
        _uses_of(version, catalog, source, cache) for version in dose_versions(meal, doses)
    ]
    for key in dict.fromkeys(k for uses in by_version for k in uses):
        versions = [uses.get(key, []) for uses in by_version]
        into.setdefault(key, []).extend(join_uses(versions, meal.on, source))


def uses_by_meal(
    meals: Iterable[PlannedMeal],
    today: date,
    catalog: ShoppingCatalog,
    *,
    past_doses: Mapping[SlotId, Sequence[PastDose]] | None = None,
) -> dict[SlotId, dict[str, tuple[Use, ...]]]:
    """Slot id → ``item_key`` → the uses of that **done** meal (the cards of T50 need to
    know which products each meal used). ``meal_uses`` is the same, joined by product."""
    doses = past_doses or {}
    cache: _UsesCache = {}
    found: dict[SlotId, dict[str, tuple[Use, ...]]] = {}
    for meal in meals:
        if is_done(MealRecord(meal.on, meal.kind, meal.skipped, meal.cooked), today):
            own: dict[str, list[Use]] = {}
            _done_meal_uses(meal, doses.get(meal.slot_id, ()), catalog, "plan", own, cache)
            found[meal.slot_id] = {key: tuple(uses) for key, uses in own.items()}
    return found


def join_meal_uses(
    by_meal: Mapping[SlotId, Mapping[str, Sequence[Use]]],
    today: date,
    catalog: ShoppingCatalog,
    *,
    cooking: Iterable[PlannedMeal] = (),
) -> dict[str, tuple[Use, ...]]:
    """``item_key`` → the uses of every done meal of ``by_meal`` and of the off-plan
    cooking (``source="cooking"``), by day."""
    found: dict[str, list[Use]] = {}
    for uses in by_meal.values():
        for key, items in uses.items():
            found.setdefault(key, []).extend(items)
    cache: _UsesCache = {}
    for meal in cooking:
        if meal.on <= today:
            _done_meal_uses(meal, (), catalog, "cooking", found, cache)
    return {key: tuple(sorted(uses, key=lambda u: u.on)) for key, uses in found.items()}


def meal_uses(
    meals: Iterable[PlannedMeal],
    today: date,
    catalog: ShoppingCatalog,
    *,
    cooking: Iterable[PlannedMeal] = (),
    past_doses: Mapping[SlotId, Sequence[PastDose]] | None = None,
) -> dict[str, tuple[Use, ...]]:
    """``item_key`` → the uses of the done meals (and of the off-plan cooking), by day.

    ``past_doses``: the versions of the recipe kept for a meal before a change (D11).
    """
    by_meal = uses_by_meal(meals, today, catalog, past_doses=past_doses)
    return join_meal_uses(by_meal, today, catalog, cooking=cooking)


def horizon_needs(
    meals: Iterable[PlannedMeal], today: date, catalog: ShoppingCatalog
) -> dict[str, float | None]:
    """``item_key`` → the need from ``today`` to Sunday in the product unit (``None`` = no
    quantity: only "q.b." lines or units that do not convert). Unrecognized lines and
    water are left out (the pantry does not track them)."""
    return product_needs(meals_in_horizon(meals, today), catalog)


def next_day_needs(
    meals: Iterable[PlannedMeal], today: date, catalog: ShoppingCatalog
) -> dict[str, float | None]:
    """The need of the meals of ``today`` and of the day after (PIANO.md §4.8 rule 12,
    the urgent questions of the home, T51): ``recipe`` meals not skipped and not cooked
    yet, even when tomorrow is in the next week. Same shape as ``horizon_needs``."""
    last = today + timedelta(days=1)
    window = [
        meal
        for meal in meals
        if meal.kind == RECIPE_SLOT
        and not meal.skipped
        and not meal.cooked
        and today <= meal.on <= last
    ]
    return product_needs(window, catalog)


def product_needs(
    meals: Iterable[PlannedMeal], catalog: ShoppingCatalog
) -> dict[str, float | None]:
    """``item_key`` → the need of **all** ``meals`` in the product unit (filter them first)."""
    needs: dict[str, float | None] = {}
    for entry in plan_need(meals, catalog):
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
