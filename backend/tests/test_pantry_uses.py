"""Uses of the done meals and need until Sunday (T31, ``app.domain.pantry_uses``)."""

import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.pantry import TEXT_PRODUCT_SHELF_LIFE_DAYS, Use
from app.domain.pantry_uses import (
    PastDose,
    StoredProduct,
    amount_level,
    catalog_product,
    horizon_needs,
    join_uses,
    meal_uses,
    next_day_needs,
    past_dose_certainty,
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


def test_next_day_needs_are_the_meals_of_today_and_tomorrow_even_in_the_next_week() -> None:
    sunday = MON + dt.timedelta(days=6)
    next_monday = MON + dt.timedelta(days=7)
    meals = [
        meal(sunday, slot_id=1),  # today: needed
        meal(sunday, slot_id=2, cooked=True),  # cooked already: not needed
        meal(next_monday, ParsedLine("sale q.b.", None, None, "salt"), slot_id=3),  # tomorrow
        meal(next_monday, slot_id=4, skipped=True),
        meal(next_monday + dt.timedelta(days=1), slot_id=5),  # the day after tomorrow
        meal(sunday, slot_id=6, kind="leftover"),
    ]
    needs = next_day_needs(meals, sunday, get_catalog())
    assert needs == {"rice": pytest.approx(400.0), "salt": None}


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


# --- D11: the recipe of a done meal as it was when it was cooked (FIX-12) -------------

LESS_RICE = ParsedLine("100 g di riso", 100, "g", "rice")
MORE_RICE = ParsedLine("300 g di riso", 300, "g", "rice")
PASTA = ParsedLine("200 g di pasta", 200, "g", "pasta")


def _kept(*lines: ParsedLine, certain: bool, servings: int = 2) -> PastDose:
    return PastDose(recipe_servings=servings, lines=lines, certain=certain)


@pytest.mark.parametrize(
    ("on", "cooked", "change_day", "expected"),
    [
        (MON, False, TUE, True),  # the meal came before the change
        (TUE, True, TUE, True),  # cooked already (cooking mode) when the change came
        (TUE, False, TUE, False),  # same day, not cooked: either version
        (MON, False, None, False),  # startup re-analysis: the day is unknown
        (WED, False, None, False),
        (WED, False, TUE, None),  # a later meal: the change applies
    ],
)
def test_which_meals_keep_the_dose_before_a_change(
    on: dt.date, cooked: bool, change_day: dt.date | None, expected: bool | None
) -> None:
    assert past_dose_certainty(on, cooked, change_day) is expected


def test_a_done_meal_counts_with_the_version_it_surely_used() -> None:
    # Current recipe: 100 g for 2; the meal was cooked with 200 g for 2 (kept, certain).
    uses = meal_uses(
        [meal(MON, LESS_RICE)], TUE, get_catalog(), past_doses={1: (_kept(RICE, certain=True),)}
    )
    assert uses == {"rice": (Use(MON, 400.0, "plan"),)}


def test_kept_versions_scale_to_the_servings_of_the_meal() -> None:
    # The recipe was for 2 (200 g), now it is for 4; the meal is for 6.
    uses = meal_uses(
        [meal(MON, servings=6)], TUE, get_catalog(), past_doses={1: (_kept(RICE, certain=True),)}
    )
    assert uses == {"rice": (Use(MON, 600.0, "plan"),)}


@pytest.mark.parametrize("current", [LESS_RICE, MORE_RICE], ids=["smaller", "larger"])
def test_when_the_version_is_uncertain_the_meal_counts_the_larger_dose(
    current: ParsedLine,
) -> None:
    uses = meal_uses(
        [meal(MON, current)], TUE, get_catalog(), past_doses={1: (_kept(RICE, certain=False),)}
    )
    assert uses == {"rice": (Use(MON, max(400.0, 2 * (current.quantity or 0)), "plan"),)}


def test_an_uncertain_change_of_ingredient_counts_both_products() -> None:
    uses = meal_uses(
        [meal(MON, PASTA)], TUE, get_catalog(), past_doses={1: (_kept(RICE, certain=False),)}
    )
    assert uses == {"rice": (Use(MON, 400.0, "plan"),), "pasta": (Use(MON, 400.0, "plan"),)}


def test_kept_versions_do_not_touch_meals_that_are_not_done_nor_the_need() -> None:
    kept = {1: (_kept(MORE_RICE, certain=True),)}
    assert meal_uses([meal(WED)], TUE, get_catalog(), past_doses=kept) == {}
    assert horizon_needs([meal(WED)], TUE, get_catalog()) == {"rice": 400.0}


@pytest.mark.parametrize(
    ("rule", "expected"),
    [("as_cooked", 400.0), ("lowest_estimate", 600.0), ("current", 600.0)],
)
def test_the_d11_rule_is_one_constant(
    monkeypatch: pytest.MonkeyPatch, rule: str, expected: float
) -> None:
    """D11 (a) by default; (b) and (c) only change ``DONE_MEAL_DOSE_RULE``."""
    monkeypatch.setattr("app.domain.pantry_uses.DONE_MEAL_DOSE_RULE", rule)
    uses = meal_uses(
        [meal(MON, MORE_RICE)], TUE, get_catalog(), past_doses={1: (_kept(RICE, certain=True),)}
    )
    assert uses == {"rice": (Use(MON, expected, "plan"),)}


_one_version = st.tuples(
    st.none() | st.floats(min_value=0, max_value=5000, allow_nan=False),
    st.booleans(),
    st.booleans(),
).map(
    lambda v: [
        *([Use(MON, v[0])] if v[0] is not None else []),
        *([Use(MON, None)] if v[1] else []),
        *([Use(MON, None, to_taste=True)] if v[2] else []),
    ]
)


@given(st.lists(_one_version, min_size=1, max_size=4))
def test_joined_uses_never_use_less_than_any_version(versions: list[list[Use]]) -> None:
    joined = join_uses(versions, MON, "plan")
    known = [u.amount for u in joined if u.amount is not None]
    assert len(known) <= 1
    for uses in versions:
        for use in uses:
            if use.amount is not None:
                assert known and known[0] >= use.amount
            elif use.to_taste:
                assert any(u.to_taste for u in joined)
            else:
                assert any(u.amount is None and not u.to_taste for u in joined)
