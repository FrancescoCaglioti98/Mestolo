"""Wave-10 verifier (CLAUDE.md, "Verifica di fine ondata", point 7): adversarial tests on
the pantry estimate after **T60** (performance: the uses of a dose computed once per call
and re-dated, recipes and lines read in two queries, events read as columns) and after
**FIX-16** (D15 b: 7-day pause of the rhythm question after "Abbastanza" / "ce l'ho").

PIANO.md §1 and §4.8: "in doubt the estimate is lower, never higher"; a product never
becomes "finito" without an explicit answer. Each test tries to make the pantry trust a
product more than is safe, or to finish one silently:

1. (Hypothesis, domain) the cached uses of ``uses_by_meal`` / ``join_meal_uses`` are the
   uses computed meal by meal without the cache, for any plan where the same doses repeat
   on different days, with kept doses (D11) and off-plan cooking: the cache never moves a
   use to another day nor drops one (a use moved before a purchase would vanish from the
   estimate, which would then be higher);
2. (API) the same dose eaten on two days around a purchase that realigns the estimate
   (planned meals, and off-plan cooking): the meal after the purchase is subtracted;
3. (API, D15) "Abbastanza" on a stock whose rhythm is due, then planned meals use it up
   during the pause: the stock stays in "Controlla prima di uscire" every day until a
   purchase (never "basta", never "da comprare" without an answer, never "finito"), the
   estimate never exceeds the answer minus the exact doses eaten, and the home still asks
   when the meals need it (``needed_soon``) and when the estimate reaches zero. No meal
   on Tuesday: on Monday the only question is the rhythm one.

Week of the tests: Monday 8 to Sunday 14 January 2029.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.pantry import Use
from app.domain.pantry_uses import (
    PastDose,
    _done_meal_uses,
    join_meal_uses,
    uses_by_meal,
)
from app.domain.recipes import MealRecord, is_done
from app.domain.shopping import PlannedMeal
from app.domain.types import ParsedLine, SlotId
from app.services.catalog import get_catalog
from tests.recipes_helpers import create_recipe

MON = dt.date(2029, 1, 8)
TUE = MON + dt.timedelta(days=1)
WED = MON + dt.timedelta(days=2)
THU = MON + dt.timedelta(days=3)
FRI = MON + dt.timedelta(days=4)
SAT = MON + dt.timedelta(days=5)


# --- helpers -----------------------------------------------------------------------------


def plan(client: TestClient, recipe_id: int, on: dt.date, meal: str = "dinner") -> int:
    monday = on - dt.timedelta(days=on.weekday())
    slots = client.get(f"/api/plan?today={MON}&week={monday}").json()["slots"]
    sid: int = next(s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == meal)
    body = {"recipe_id": recipe_id, "people": 2, "servings": 2}
    response = client.patch(f"/api/plan/slots/{sid}?today={MON}", json=body)
    assert response.status_code == 200, response.text
    return sid


def buy(client: TestClient, key: str, today: dt.date, grams: float) -> None:
    body = {"ingredient_id": key, "quantity": {"amount": grams, "unit": "g"}}
    response = client.post(f"/api/pantry/products?today={today}", json=body)
    assert response.status_code == 201, response.text


def cook_off_plan(client: TestClient, recipe_id: int, today: dt.date) -> None:
    body = {"recipe_id": recipe_id, "servings": 2}
    response = client.post(f"/api/cooking/finish?today={today}", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["slot_id"] is None  # off-plan: a cooking session, not a meal


def answer(client: TestClient, key: str, today: dt.date, **body: Any) -> dict[str, Any]:
    response = client.post(f"/api/pantry/product/events?today={today}&key={quote(key)}", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def product(client: TestClient, key: str, today: dt.date) -> dict[str, Any]:
    response = client.get(f"/api/pantry/product?today={today}&key={quote(key)}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def section(client: TestClient, key: str, today: dt.date) -> str | None:
    """``"check"`` (Controlla prima di uscire), ``"buy"``, or ``None`` (not in the list)."""
    data = client.get(f"/api/shopping?today={today}").json()
    if any(item["key"] == key for item in data["check"]):
        return "check"
    if any(item["key"] == key for aisle in data["aisles"] for item in aisle["items"]):
        return "buy"
    return None


def questions(client: TestClient, today: dt.date) -> dict[str, str]:
    response = client.get(f"/api/home?today={today}")
    assert response.status_code == 200, response.text
    return {q["item_key"]: q["reason"] for q in response.json()["questions"]}


# --- 1. the cache of the uses (T60) -----------------------------------------------------------

LINES = (
    ParsedLine("300 g di riso", 300, "g", "rice"),
    ParsedLine("2 zucchine", 2, None, "zucchini"),
    ParsedLine("200 ml di latte", 200, "ml", "milk"),
    ParsedLine("sale q.b.", None, None, "salt", note="q.b."),
    ParsedLine("1 cucchiaio di farina", 1, "tbsp", "flour"),
    ParsedLine("100 g di parmigiano", 100, "g", "parmesan", optional=True),
)
DOSES = st.tuples(st.lists(st.sampled_from(LINES), min_size=1, max_size=4), st.integers(1, 4))
WEEK0 = dt.date(2029, 1, 1)


@st.composite
def kitchens(
    draw: st.DrawFn,
) -> tuple[list[PlannedMeal], dict[SlotId, list[PastDose]], list[PlannedMeal], dt.date]:
    """A plan where few doses repeat on many days, some kept doses (D11), off-plan cooking."""
    recipes = draw(st.lists(DOSES, min_size=1, max_size=3))
    meals: list[PlannedMeal] = []
    kept: dict[SlotId, list[PastDose]] = {}
    for slot_id in range(1, draw(st.integers(1, 14)) + 1):
        lines, recipe_servings = draw(st.sampled_from(recipes))
        meal = PlannedMeal(
            slot_id=SlotId(slot_id),
            on=WEEK0 + dt.timedelta(days=draw(st.integers(0, 20))),
            meal=draw(st.sampled_from(["lunch", "dinner"])),
            kind=draw(st.sampled_from(["recipe", "recipe", "recipe", "leftover"])),
            recipe_servings=recipe_servings,
            servings=draw(st.integers(1, 4)),
            lines=tuple(lines),
            skipped=draw(st.booleans()) and draw(st.booleans()),
            cooked=draw(st.booleans()) and draw(st.booleans()),
        )
        meals.append(meal)
        if draw(st.booleans()) and draw(st.booleans()):
            old_lines, old_servings = draw(st.sampled_from(recipes))
            kept[meal.slot_id] = [PastDose(old_servings, tuple(old_lines), draw(st.booleans()))]
    cooking = [
        PlannedMeal(
            slot_id=SlotId(1000 + n),
            on=WEEK0 + dt.timedelta(days=draw(st.integers(0, 20))),
            meal="dinner",
            kind="recipe",
            recipe_servings=recipe_servings,
            servings=draw(st.integers(1, 4)),
            lines=tuple(lines),
            cooked=True,
        )
        for n, (lines, recipe_servings) in enumerate(
            draw(st.lists(st.sampled_from(recipes), max_size=4))
        )
    ]
    today = WEEK0 + dt.timedelta(days=draw(st.integers(0, 22)))
    return meals, kept, cooking, today


@settings(max_examples=150, derandomize=True, database=None, deadline=None)
@given(kitchens())
def test_cached_uses_are_the_uses_computed_meal_by_meal(
    kitchen: tuple[list[PlannedMeal], dict[SlotId, list[PastDose]], list[PlannedMeal], dt.date],
) -> None:
    meals, kept, cooking, today = kitchen
    catalog = get_catalog()

    expected_by_meal: dict[SlotId, dict[str, tuple[Use, ...]]] = {}
    for meal in meals:
        if is_done(MealRecord(meal.on, meal.kind, meal.skipped, meal.cooked), today):
            own: dict[str, list[Use]] = {}
            _done_meal_uses(meal, kept.get(meal.slot_id, ()), catalog, "plan", own)  # no cache
            expected_by_meal[meal.slot_id] = {k: tuple(v) for k, v in own.items()}
    by_meal = uses_by_meal(meals, today, catalog, past_doses=kept)
    assert by_meal == expected_by_meal

    expected: dict[str, list[Use]] = {}
    for uses in expected_by_meal.values():
        for key, items in uses.items():
            expected.setdefault(key, []).extend(items)
    for meal in cooking:
        if meal.on <= today:
            _done_meal_uses(meal, (), catalog, "cooking", expected)  # no cache
    joined = join_meal_uses(by_meal, today, catalog, cooking=cooking)
    assert {k: sorted(v, key=repr) for k, v in joined.items()} == {
        k: sorted(v, key=repr) for k, v in expected.items()
    }
    for in_order in joined.values():  # still in day order (the estimate folds them in order)
        assert [u.on for u in in_order] == sorted(u.on for u in in_order)


# --- 2. the same dose on two days around a purchase (T60) -------------------------------------


@pytest.mark.parametrize("how", ["plan", "cooking"])
def test_the_same_dose_after_a_realigning_purchase_is_subtracted(
    client: TestClient, how: str
) -> None:
    recipe = create_recipe(
        client, title="Risotto bianco", servings=2, ingredients_text="300 g di riso"
    )
    # First purchase 20 days before: by Tuesday the confidence is no longer "high", so the
    # Tuesday purchase realigns to exactly 1000 g (rule 1: nothing carried).
    buy(client, "rice", MON - dt.timedelta(days=20), 1000)
    if how == "plan":
        plan(client, recipe["id"], MON)
        plan(client, recipe["id"], THU)
    else:
        cook_off_plan(client, recipe["id"], MON)
    buy(client, "rice", TUE, 1000)
    if how == "cooking":
        cook_off_plan(client, recipe["id"], THU)

    friday = product(client, "rice", FRI)
    # Thursday's 300 g (same recipe, same servings as Monday's) come after the purchase:
    # the estimate is at most 1000 - 300 (P1), whatever the margin.
    assert friday["amount"] is not None and friday["amount"] <= 700 + 1e-9, friday
    assert friday["status"] != "finito", friday


# --- 3. D15: the pause and the meals that use the stock up (FIX-16) --------------------------


def test_enough_on_a_due_stock_then_meals_use_it_up_during_the_pause(
    client: TestClient,
) -> None:
    recipe = create_recipe(
        client, title="Riso al forno", servings=2, ingredients_text="500 g di riso"
    )
    plan(client, recipe["id"], WED)
    plan(client, recipe["id"], FRI)
    response = client.post(
        f"/api/pantry/stock-proposal/confirm?today={MON - dt.timedelta(days=30)}",
        json={"ingredient_id": "rice"},
    )
    assert response.status_code == 201, response.text
    for days_before in (28, 14):  # rhythm 14 days: due from day 13 after the last purchase
        buy(client, "rice", MON - dt.timedelta(days=days_before), 300)

    assert questions(client, MON).get("rice") == "rhythm_due"
    after = answer(client, "rice", MON, type="enough", source="question")
    assert after["amount"] is not None
    answered = after["amount"]

    eaten = {WED: 500.0, FRI: 500.0}  # exact doses (2 servings of a 2-serving recipe)
    asked: dict[dt.date, str] = {}
    for n in range(1, 14):
        day = MON + dt.timedelta(days=n)
        state = product(client, "rice", day)
        assert state["status"] != "finito", (day, state)
        exact = sum(grams for on, grams in eaten.items() if on < day)
        if state["amount"] is not None:  # P1 from the answer: never above it minus the doses
            assert state["amount"] <= max(0.0, answered - exact) + 1e-9, (day, state)
        # D15 (b): in "Controlla" until a purchase; never "da comprare" without an answer.
        assert section(client, "rice", day) == "check", (day, state)
        reason = questions(client, day).get("rice")
        if reason is not None:
            asked[day] = reason
    # During the pause the home still asks when Friday's meal needs more than is left
    # (Thursday and Friday) and when the estimate reaches zero (Saturday).
    assert asked.get(THU) == "needed_soon", asked
    assert asked.get(FRI) == "needed_soon", asked
    assert asked.get(SAT) == "estimate_zero", asked
