"""Wishes of the week, pure rules (T23, PIANO.md §4.4, ``app/domain/wishes.py``).

The automatic ingredients to use come from the real estimate (``pantry.estimate``):
expiring within ``EXPIRY_SOON_DAYS`` (D4), fresh "in casa" in the last
``FRESH_NEAR_END_DAYS`` (D12) days of the typical shelf life; never a finished product,
one answered "to buy" or one whose estimate reached zero.
"""

import datetime as dt

import pytest

from app.domain import pantry
from app.domain.pantry import EXPIRY_SOON_DAYS, FRESH_NEAR_END_DAYS, Event, Product, Use
from app.domain.proposals import IngredientToUse
from app.domain.wishes import (
    ChosenIngredient,
    PantryToUse,
    clean_words,
    pantry_to_use,
    proposal_wishes,
    to_use,
    unique_ingredients,
    week_in_reach,
)

MON = dt.date(2027, 9, 6)


def day(offset: int) -> dt.date:
    return MON + dt.timedelta(days=offset)


def product(key: str = "mozzarella", **overrides: object) -> Product:
    values: dict[str, object] = {
        "item_key": key,
        "kind": "fresh",
        "is_stock": False,
        "unit": "piece",
        "margin": pantry.INITIAL_MARGIN,
        "shelf_life_days": 10,
    }
    values.update(overrides)
    return Product(**values)  # type: ignore[arg-type]


def reason_on(
    item: Product, today: dt.date, events: tuple[Event, ...] = (), uses: tuple[Use, ...] = ()
) -> str | None:
    found = to_use(
        item, pantry.estimate(item, events or (Event("purchase", MON),), uses, today), today
    )
    return None if found is None else found.reason


def test_words_split_on_commas_and_drop_duplicates_ignoring_case_and_accents() -> None:
    words = clean_words(["  pesce, qualcosa   al forno ", "Pesce", "", "caffe", "caffè", " , "])
    assert words == ("pesce", "qualcosa al forno", "caffe")


def test_chosen_ingredients_are_unique_by_product_key() -> None:
    items = unique_ingredients(
        [
            ChosenIngredient(ingredient_id="zucchini"),
            ChosenIngredient(text="Erbette  di campo"),
            ChosenIngredient(text="erbette di campo"),
            ChosenIngredient(ingredient_id="zucchini"),
        ]
    )
    assert [item.key for item in items] == ["zucchini", "erbette di campo"]


@pytest.mark.parametrize(
    ("days_left", "expected"),
    [
        (EXPIRY_SOON_DAYS + 1, None),
        (EXPIRY_SOON_DAYS, "expiring_soon"),
        (0, "expiring_soon"),
        (-1, None),  # expired: not "to use" any more
    ],
)
def test_an_expiry_date_within_the_window_makes_the_product_to_use(
    days_left: int, expected: str | None
) -> None:
    today = day(2)
    item = product(expires_on=today + dt.timedelta(days=days_left), shelf_life_days=60)
    assert reason_on(item, today) == expected


@pytest.mark.parametrize(
    ("days_left", "expected"),
    [
        (FRESH_NEAR_END_DAYS + 1, None),
        (FRESH_NEAR_END_DAYS, "fresh_near_end"),
        (1, "fresh_near_end"),
        (0, None),  # the shelf life has passed: "incerto", the pantry will ask
    ],
)
def test_a_fresh_product_in_its_last_days_is_to_use(days_left: int, expected: str | None) -> None:
    item = product(shelf_life_days=5)
    today = MON + dt.timedelta(days=5 - days_left)
    assert reason_on(item, today) == expected


def test_the_end_of_the_shelf_life_counts_from_the_last_alignment() -> None:
    item = product(shelf_life_days=5)
    events = (Event("purchase", MON), Event("have", day(3)))
    assert reason_on(item, day(4), events) is None
    found = to_use(item, pantry.estimate(item, events, (), day(6)), day(6))
    assert found == PantryToUse("mozzarella", "fresh_near_end", day(8))


def test_a_long_life_product_is_to_use_only_for_its_expiry_date() -> None:
    item = product("rice", kind="long_life", unit="g", shelf_life_days=1)
    assert reason_on(item, day(1), (Event("purchase", MON, 1000.0),)) is None


@pytest.mark.parametrize(
    "answer",
    [Event("finished", day(1)), Event("fresh_finished", day(1)), Event("to_buy", day(1))],
)
def test_a_product_answered_finished_or_to_buy_is_never_to_use(answer: Event) -> None:
    item = product(expires_on=day(3))
    assert reason_on(item, day(2), (Event("purchase", MON), answer)) is None


def test_a_product_whose_estimate_reached_zero_is_not_to_use() -> None:
    item = product(expires_on=day(3), unit="g")
    events = (Event("purchase", MON, 200.0),)
    assert reason_on(item, day(2), events, (Use(day(1), 150.0),)) == "expiring_soon"
    assert reason_on(item, day(2), events, (Use(day(1), 200.0),)) is None


def test_expiring_wins_over_the_end_of_the_shelf_life() -> None:
    item = product(shelf_life_days=3, expires_on=day(4))
    found = to_use(item, pantry.estimate(item, (Event("purchase", MON),), (), day(2)), day(2))
    assert found == PantryToUse("mozzarella", "expiring_soon", day(4))


@pytest.mark.parametrize(
    ("today", "week", "expected"),
    [
        (MON, MON, True),
        (day(6), MON, True),
        (MON, day(7), False),  # Monday + 5 = Saturday: next week is out of reach
        (day(1), day(7), False),  # Tuesday + 5 = Sunday
        (day(2), day(7), True),  # Wednesday + 5 = next Monday
        (day(7), MON, False),  # a past week
        (MON, day(14), False),
    ],
)
def test_the_automatic_ingredients_belong_to_the_weeks_in_reach(
    today: dt.date, week: dt.date, expected: bool
) -> None:
    assert week_in_reach(week, today) is expected


def test_pantry_to_use_skips_the_chosen_and_the_weeks_out_of_reach_and_sorts_by_date() -> None:
    today = day(1)
    items = [
        product("ricotta", expires_on=day(5)),
        product("mozzarella", expires_on=day(3)),
        product("basil", shelf_life_days=3),
        product("yogurt", expires_on=day(30), shelf_life_days=60),
    ]
    pairs = [(p, pantry.estimate(p, (Event("purchase", MON),), (), today)) for p in items]
    found = pantry_to_use(pairs, today, MON, chosen={"ricotta"})
    assert [(f.item_key, f.reason, f.until) for f in found] == [
        ("basil", "fresh_near_end", day(3)),
        ("mozzarella", "expiring_soon", day(3)),
    ]
    assert pantry_to_use(pairs, today, day(14)) == ()


def test_proposal_wishes_join_chosen_and_automatic_ingredients_without_duplicates() -> None:
    wishes = proposal_wishes(
        ["pesce"],
        ["al forno"],
        [ChosenIngredient(ingredient_id="zucchini"), ChosenIngredient(text="Erbette di campo")],
        [
            (PantryToUse("mozzarella", "expiring_soon", day(3)), "mozzarella"),
            (PantryToUse("burrata pugliese", "fresh_near_end", day(2)), None),
            (PantryToUse("zucchini", "fresh_near_end", day(2)), "zucchini"),
        ],
    )
    assert wishes.tags == ("pesce",)
    assert wishes.words == ("al forno",)
    assert wishes.ingredients_to_use == (
        IngredientToUse(ingredient_id="zucchini"),
        IngredientToUse(text="Erbette di campo"),
        IngredientToUse(ingredient_id="mozzarella"),
        IngredientToUse(text="burrata pugliese"),
    )
