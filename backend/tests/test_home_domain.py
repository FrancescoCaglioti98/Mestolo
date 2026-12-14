"""Home "Oggi" rules (T51, ``app.domain.home``, PIANO.md §4.9): what each section shows.

The API test (``test_home_api.py``) checks the same rules on the database; here the
pure functions: today's meals and "Cucina ora", **never more than 2 urgent questions
a day** with many candidates, the expiry window, the week Proponimi opens, the stocks.
"""

import datetime as dt

import pytest

from app.domain.home import (
    Expiring,
    HomeSlot,
    StockLine,
    TodayMeal,
    expiring,
    home_questions,
    proposal_week,
    stock_row,
    today_meals,
)
from app.domain.pantry import (
    EXPIRY_SOON_DAYS,
    MAX_URGENT,
    PantryState,
    Product,
    Reason,
    UrgentQuestion,
)

MON = dt.date(2028, 6, 5)
WED = MON + dt.timedelta(days=2)
SUN = MON + dt.timedelta(days=6)
NEXT_MON = MON + dt.timedelta(days=7)


def state(key: str, **fields: object) -> PantryState:
    values: dict[str, object] = {
        "kind": "long_life",
        "is_stock": False,
        "amount": 500.0,
        "confidence": "high",
        "status": "ok",
        "aligned_on": MON - dt.timedelta(days=3),
    }
    values.update(fields)
    return PantryState(item_key=key, **values)  # type: ignore[arg-type]


def product(key: str, expires_on: dt.date | None = None, kind: str = "fresh") -> Product:
    return Product(
        item_key=key,
        kind=kind,  # type: ignore[arg-type]
        is_stock=False,
        unit="g",
        margin=1.15,
        shelf_life_days=30,
        expires_on=expires_on,
    )


# --- 1. Cosa si cucina oggi --------------------------------------------------------------


def test_today_meals_are_lunch_then_dinner_with_cook_now_only_on_a_recipe() -> None:
    slots = [
        HomeSlot(2, WED, "dinner", "leftover", recipe_id=7),
        HomeSlot(1, WED, "lunch", "recipe", recipe_id=5),
    ]
    assert today_meals(slots, WED) == (
        TodayMeal(1, "lunch", "recipe", 5, can_cook=True),
        TodayMeal(2, "dinner", "leftover", 7, can_cook=False),
    )


@pytest.mark.parametrize(
    ("slot", "why"),
    [
        (HomeSlot(1, WED, "lunch", "empty"), "empty"),
        (HomeSlot(1, WED, "lunch", "free"), "free"),
        (HomeSlot(1, WED, "lunch", "out"), "out"),
        (HomeSlot(1, WED, "lunch", "recipe", recipe_id=5, skipped=True), "skipped"),
        (HomeSlot(1, WED, "lunch", "recipe", recipe_id=5, cooked=True), "cooked: it has a card"),
        (HomeSlot(1, MON, "lunch", "recipe", recipe_id=5), "another day"),
        (HomeSlot(1, WED, "lunch", "recipe", recipe_id=None), "recipe gone"),
    ],
)
def test_today_meals_hide_what_is_not_cooked_today(slot: HomeSlot, why: str) -> None:
    assert today_meals([slot], WED) == (), why


def test_a_meal_of_a_deleted_recipe_has_no_cook_now() -> None:
    slot = HomeSlot(1, WED, "dinner", "recipe", recipe_id=5, recipe_deleted=True)
    assert today_meals([slot], WED)[0].can_cook is False


# --- 3. Domande urgenti ------------------------------------------------------------------


def many_candidates() -> tuple[dict[str, PantryState], dict[str, float | None]]:
    """Five products needed today or tomorrow with a low confidence, plus three stocks
    whose purchase rhythm is due: eight candidates."""
    states = {f"needed{n}": state(f"needed{n}", confidence="low") for n in range(5)}
    for n in range(3):
        states[f"stock{n}"] = state(f"stock{n}", is_stock=True, rhythm_due=True)
    needs: dict[str, float | None] = {f"needed{n}": 100.0 for n in range(5)}
    return states, needs


def test_never_more_than_two_urgent_questions_with_many_candidates() -> None:
    states, needs = many_candidates()
    questions = home_questions(states, needs, WED)
    assert MAX_URGENT == 2
    assert questions == (
        UrgentQuestion("needed0", Reason.NEEDED_SOON),
        UrgentQuestion("needed1", Reason.NEEDED_SOON),
    )


def test_the_answers_of_today_use_up_the_two_places_of_the_day() -> None:
    states, needs = many_candidates()
    states["needed0"] = state("needed0", confidence="medium", last_question_on=WED)
    assert [q.item_key for q in home_questions(states, needs, WED)] == ["needed1"]
    states["needed1"] = state("needed1", confidence="medium", last_question_on=WED)
    assert home_questions(states, needs, WED) == ()
    # The next day the places are free again (yesterday's answers do not count).
    assert len(home_questions(states, needs, WED + dt.timedelta(days=1))) == MAX_URGENT


def test_stocks_are_asked_after_the_products_needed_soon() -> None:
    states = {
        "coffee": state("coffee", is_stock=True, rhythm_due=True),
        "rice": state("rice", confidence="low"),
        "salt": state("salt", is_stock=True, status="basso"),
    }
    assert home_questions(states, {"rice": 100.0}, WED) == (
        UrgentQuestion("rice", Reason.NEEDED_SOON),
        UrgentQuestion("coffee", Reason.RHYTHM_DUE),
    )


def test_no_question_when_the_estimate_is_enough() -> None:
    states = {"rice": state("rice"), "coffee": state("coffee", is_stock=True)}
    assert home_questions(states, {"rice": 100.0}, WED) == ()


# --- 4. In scadenza ----------------------------------------------------------------------


def test_expiring_products_are_those_from_today_to_five_days_the_soonest_first() -> None:
    in_casa = state("x", kind="fresh", status="in_casa", amount=None)
    products = [
        (product("yogurt", WED + dt.timedelta(days=EXPIRY_SOON_DAYS)), in_casa),
        (product("milk", WED), in_casa),
        (product("cream", WED + dt.timedelta(days=EXPIRY_SOON_DAYS + 1)), in_casa),  # too far
        (product("ricotta", WED - dt.timedelta(days=1)), in_casa),  # expired: not "in scadenza"
        (product("basil"), in_casa),  # no expiry date
        (
            product("burrata", WED),
            state("burrata", kind="fresh", status="finito", answer="finished"),
        ),
    ]
    assert expiring(products, WED) == (
        Expiring("milk", WED),
        Expiring("yogurt", WED + dt.timedelta(days=EXPIRY_SOON_DAYS)),
    )


# --- "Proponimi qualcosa che li usa" ------------------------------------------------------


def full_week(today: dt.date) -> list[HomeSlot]:
    days = (SUN - today).days + 1
    return [
        HomeSlot(n * 2 + i, today + dt.timedelta(days=n), meal, "recipe", recipe_id=1)
        for n in range(days)
        for i, meal in enumerate(("lunch", "dinner"))
    ]


def test_proponimi_opens_the_week_of_today_while_it_has_an_empty_meal() -> None:
    assert proposal_week([], WED) == MON  # slots never read are empty
    slots = full_week(WED)
    slots[-1] = HomeSlot(99, SUN, "dinner", "empty")
    assert proposal_week(slots, WED) == MON


def test_proponimi_opens_the_next_week_when_this_one_is_full() -> None:
    assert proposal_week(full_week(WED), WED) == NEXT_MON


def test_proponimi_stays_on_this_week_when_the_next_one_is_out_of_reach() -> None:
    # On Monday the expiry window (5 days) does not reach the next week.
    assert proposal_week(full_week(MON), MON) == MON


# --- 5. Scorte ----------------------------------------------------------------------------


def test_the_stock_row_starts_from_the_stock_bought_longest_ago() -> None:
    states = {
        "rice": state("rice"),  # not a stock
        "coffee": state("coffee", is_stock=True, last_purchase_on=MON),
        "oil": state("oil", is_stock=True, last_purchase_on=MON - dt.timedelta(days=20)),
        "salt": state("salt", is_stock=True, last_purchase_on=None),
        "sugar": state("sugar", is_stock=True, stock_state="running_low"),
    }
    assert stock_row(states, {}) == (
        StockLine("salt", None, in_list=False),
        StockLine("sugar", None, in_list=True),
        StockLine("oil", MON - dt.timedelta(days=20), in_list=False),
        StockLine("coffee", MON, in_list=False),
    )
