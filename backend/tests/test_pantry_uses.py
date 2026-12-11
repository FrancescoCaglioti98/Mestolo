"""Uses of the done meals and need until Sunday (T31, ``app.domain.pantry_uses``)."""

import datetime as dt

import pytest

from app.domain.pantry import TEXT_PRODUCT_SHELF_LIFE_DAYS, Use
from app.domain.pantry_uses import (
    StoredProduct,
    amount_level,
    catalog_product,
    horizon_needs,
    meal_uses,
    tab_of,
    text_product,
)
from app.domain.shopping import PlannedMeal
from app.domain.types import ParsedLine
from app.services.catalog import get_catalog

MON = dt.date(2026, 12, 14)
TUE = MON + dt.timedelta(days=1)
WED = MON + dt.timedelta(days=2)

RICE = ParsedLine("200 g di riso", 200, "g", "rice")


def meal(
    on: dt.date,
    *lines: ParsedLine,
    kind: str = "recipe",
    servings: int = 4,
    skipped: bool = False,
    cooked: bool = False,
    slot_id: int = 1,
) -> PlannedMeal:
    return PlannedMeal(
        slot_id=slot_id,
        on=on,
        meal="dinner",
        kind=kind,
        recipe_title="Risotto",
        recipe_servings=2,
        servings=servings,
        lines=lines or (RICE,),
        skipped=skipped,
        cooked=cooked,
    )


def test_a_done_meal_uses_the_dose_scaled_to_its_servings_in_the_product_unit() -> None:
    uses = meal_uses([meal(MON)], TUE, get_catalog())
    assert uses == {"rice": (Use(MON, 400.0, "plan"),)}


@pytest.mark.parametrize(
    ("planned", "why"),
    [
        (meal(WED), "future meal"),
        (meal(TUE), "today's meal, not cooked yet"),
        (meal(MON, skipped=True), "skipped meal"),
        (meal(MON, kind="leftover"), "leftovers: the origin already used the whole dose"),
        (meal(MON, kind="empty"), "no recipe"),
    ],
)
def test_meals_that_are_not_done_use_nothing(planned: PlannedMeal, why: str) -> None:
    assert meal_uses([planned], TUE, get_catalog()) == {}, why


def test_a_meal_of_today_cooked_with_the_cooking_mode_is_used() -> None:
    assert meal_uses([meal(TUE, cooked=True)], TUE, get_catalog())["rice"][0].on == TUE


def test_unconvertible_and_to_taste_lines_give_uses_without_quantity() -> None:
    lines = (
        ParsedLine("2 pezzi di riso", 2, "piece", "rice"),  # rice has no weight per piece
        ParsedLine("sale q.b.", None, None, "salt", note="q.b."),
    )
    uses = meal_uses([meal(MON, *lines)], TUE, get_catalog())
    assert uses["rice"] == (Use(MON, None, "plan"),)
    assert uses["salt"] == (Use(MON, None, "plan", to_taste=True),)


def test_a_line_with_a_known_part_and_an_unknown_part_scales_and_counts_the_unknown() -> None:
    lines = (RICE, ParsedLine("2 pezzi di riso", 2, "piece", "rice"))
    uses = meal_uses([meal(MON, *lines)], TUE, get_catalog())["rice"]
    assert [u.amount for u in uses] == [pytest.approx(400.0), None]


def test_optional_unrecognized_and_water_lines_are_not_tracked() -> None:
    lines = (
        ParsedLine("parmigiano (facoltativo)", 30, "g", "parmigiano_reggiano", optional=True),
        ParsedLine("200 g di erbette di campo", 200, "g", None),
        ParsedLine("1 l di acqua", 1000, "ml", "water"),
    )
    assert meal_uses([meal(MON, *lines)], TUE, get_catalog()) == {}


def test_off_plan_cooking_counts_with_its_source_up_to_today() -> None:
    cooking = [meal(MON, cooked=True), meal(WED, cooked=True)]
    uses = meal_uses([], TUE, get_catalog(), cooking=cooking)
    assert uses == {"rice": (Use(MON, 400.0, "cooking"),)}


def test_horizon_needs_sum_the_meals_from_today_to_sunday() -> None:
    meals = [
        meal(MON, slot_id=1),  # done: not needed any more
        meal(TUE, slot_id=2),  # today, not cooked: needed
        meal(WED, ParsedLine("sale q.b.", None, None, "salt"), slot_id=3),
        meal(WED, slot_id=4, skipped=True),
        meal(MON + dt.timedelta(days=7), slot_id=5),  # next week
    ]
    assert horizon_needs(meals, TUE, get_catalog()) == {"rice": pytest.approx(400.0), "salt": None}


def test_products_of_the_catalog_and_of_text() -> None:
    stored = StoredProduct("rice", "long_life", True, "g", 1.2)
    product = catalog_product(stored, get_catalog().get("rice"))  # type: ignore[arg-type]
    assert (product.shelf_life_days, product.usual_package) == (
        730,
        get_catalog().get("rice").usual_package,  # type: ignore[union-attr]
    )
    text = text_product(StoredProduct("erbette di campo", "fresh", False, "piece", 1.15))
    assert (text.shelf_life_days, text.usual_package) == (TEXT_PRODUCT_SHELF_LIFE_DAYS, None)


@pytest.mark.parametrize(
    ("amount", "reference", "package", "level"),
    [
        (250, 1000, 500, 0.25),
        (250, None, 500, 0.5),
        (250, 0, 500, 0.5),
        (2000, 1000, None, 1.0),
        (None, 1000, None, None),
        (250, None, None, None),
    ],
)
def test_amount_level(
    amount: float | None, reference: float | None, package: float | None, level: float | None
) -> None:
    assert amount_level(amount, reference, package) == level


def test_tabs() -> None:
    assert [tab_of("fresh", True), tab_of("fresh", False), tab_of("long_life", False)] == [
        "stock",
        "fresh",
        "long_life",
    ]
