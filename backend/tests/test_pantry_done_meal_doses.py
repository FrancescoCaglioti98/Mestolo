"""A done meal counts with its recipe as it was when it was cooked (FIX-12, PIANO.md §0 D11).

Through the real API (and the startup re-analysis): editing a recipe, correcting the
recognition of a line or re-analysing the lines with a new parser never raises the
estimate of the pantry for the meals already done (§4.8: in doubt lower, never
higher); the change applies to the meals that come after it. The editing cases of the
wave-6 verifier are in ``test_verify_ondata6.py``.

Week: Monday 14 to Sunday 20 December 2026; the meals are dinners for 4 of a risotto
"200 g di riso" for 2 (400 g a meal, times ``INITIAL_MARGIN``).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.domain.pantry import INITIAL_MARGIN
from app.models.plan import MealDose
from app.models.recipes import RecipeIngredient
from app.models.settings import Setting
from app.services.catalog import get_catalog
from app.services.recipe_lines import ANALYSIS_STATE_KEY, reanalyze_if_needed
from tests.recipes_helpers import create_recipe

MON = dt.date(2026, 12, 14)
TUE, WED, THU = (MON + dt.timedelta(days=n) for n in (1, 2, 3))
M = 1.15  # INITIAL_MARGIN, checked below
MEAL = 400 * M  # one dinner of the risotto as saved
BOUGHT = 2000.0


def _rice(client: TestClient, today: dt.date) -> float:
    response = client.get(f"/api/pantry/product?today={today}&key=rice")
    assert response.status_code == 200, response.text
    amount: float = response.json()["amount"]
    return amount


def _setup(client: TestClient) -> tuple[int, int]:
    """2 kg of rice bought on Monday, the risotto planned for Monday's dinner."""
    assert INITIAL_MARGIN == M
    recipe = create_recipe(
        client, title="Risotto D11", servings=2, ingredients_text="200 g di riso"
    )
    response = client.post(
        f"/api/pantry/products?today={MON}",
        json={"ingredient_id": "rice", "quantity": {"amount": BOUGHT, "unit": "g"}},
    )
    assert response.status_code == 201, response.text
    slot_id = _plan(client, recipe["id"], MON)
    assert _rice(client, TUE) == pytest.approx(BOUGHT - MEAL)
    return recipe["id"], slot_id


def _plan(client: TestClient, recipe_id: int, on: dt.date, today: dt.date = MON) -> int:
    slots = client.get(f"/api/plan?today={today}&week={MON}").json()["slots"]
    slot_id: int = next(
        s["id"] for s in slots if s["date"] == on.isoformat() and s["meal"] == "dinner"
    )
    response = client.patch(
        f"/api/plan/slots/{slot_id}?today={today}",
        json={"recipe_id": recipe_id, "people": 4, "servings": 4},
    )
    assert response.status_code == 200, response.text
    return slot_id


def _edit(client: TestClient, recipe_id: int, today: dt.date, **changes: Any) -> None:
    current = client.get(f"/api/recipes/{recipe_id}?today={today}").json()
    body = {
        key: current[key]
        for key in ("title", "category", "servings", "tags", "ingredients_text", "steps_text")
    }
    response = client.put(f"/api/recipes/{recipe_id}?today={today}", json={**body, **changes})
    assert response.status_code == 200, response.text


def test_correcting_the_recognition_after_the_meal_does_not_raise_the_estimate(
    client: TestClient,
) -> None:
    _setup(client)
    # "That was not rice": the line becomes unrecognized in every recipe.
    response = client.put(
        f"/api/ingredients/aliases?today={TUE}",
        json={"line": "200 g di riso", "ingredient_id": None},
    )
    assert response.status_code == 200, response.text
    assert _rice(client, TUE) == pytest.approx(BOUGHT - MEAL)
    assert _rice(client, THU) == pytest.approx(BOUGHT - MEAL)


def test_an_alias_needs_the_client_today(client: TestClient) -> None:
    body = {"line": "200 g di riso", "ingredient_id": None}
    assert client.put("/api/ingredients/aliases", json=body).status_code == 422


def test_the_reanalysis_at_startup_with_a_new_parser_does_not_raise_the_estimate(
    client: TestClient,
) -> None:
    _, slot_id = _setup(client)
    with Session(get_engine()) as session:
        # The line as an older parser had saved it: 400 g (the new one reads 200 g).
        line = session.exec(
            select(RecipeIngredient).where(RecipeIngredient.raw_text == "200 g di riso")
        ).one()
        line.quantity = 400
        session.add(line)
        session.merge(Setting(key=ANALYSIS_STATE_KEY, value="parser=0;catalog=old"))
        session.commit()
    assert _rice(client, TUE) == pytest.approx(BOUGHT - 2 * MEAL)

    with Session(get_engine()) as session:
        assert reanalyze_if_needed(session, get_catalog()) is True
        assert session.exec(select(RecipeIngredient)).one().quantity == 200
        kept = session.exec(select(MealDose).where(MealDose.slot_id == slot_id)).one()
        assert kept.certain is False  # the day of the restart is not known

    assert _rice(client, TUE) == pytest.approx(BOUGHT - 2 * MEAL)


@pytest.mark.parametrize(
    ("dose", "wednesday"),
    [("100 g di riso", 200), ("300 g di riso", 600)],
    ids=["smaller", "larger"],
)
def test_an_edit_applies_to_the_meals_after_it(
    client: TestClient, dose: str, wednesday: float
) -> None:
    recipe_id, _ = _setup(client)
    _plan(client, recipe_id, WED)
    _edit(client, recipe_id, TUE, ingredients_text=dose)
    # Monday as cooked, Wednesday with the new recipe.
    assert _rice(client, THU) == pytest.approx(BOUGHT - MEAL - wednesday * M)


@pytest.mark.parametrize(
    ("dose", "used"),
    [("100 g di riso", 400), ("300 g di riso", 600)],
    ids=["smaller", "larger"],
)
def test_an_edit_on_the_day_of_the_meal_counts_the_larger_dose(
    client: TestClient, dose: str, used: float
) -> None:
    """Edited on Wednesday, the day of the dinner: before or after cooking it? In doubt the
    estimate stays the lower one."""
    recipe_id, _ = _setup(client)
    _plan(client, recipe_id, WED)
    _edit(client, recipe_id, WED, ingredients_text=dose)
    assert _rice(client, THU) == pytest.approx(BOUGHT - MEAL - used * M)


def test_a_recipe_edited_then_deleted_keeps_counting_as_it_was(client: TestClient) -> None:
    recipe_id, _ = _setup(client)
    _edit(client, recipe_id, TUE, ingredients_text="100 g di riso", servings=4)
    assert client.delete(f"/api/recipes/{recipe_id}?today={TUE}").status_code == 204
    assert _rice(client, WED) == pytest.approx(BOUGHT - MEAL)


def test_changing_the_servings_of_the_past_meal_scales_the_dose_it_was_cooked_with(
    client: TestClient,
) -> None:
    recipe_id, slot_id = _setup(client)
    _edit(client, recipe_id, TUE, servings=4)  # same text: now half the dose a serving
    # "We were 6, not 4": explicit information on that meal.
    response = client.patch(f"/api/plan/slots/{slot_id}?today={TUE}", json={"servings": 6})
    assert response.status_code == 200, response.text
    assert _rice(client, TUE) == pytest.approx(BOUGHT - 600 * M)


def test_an_edit_that_does_not_change_the_dose_keeps_nothing(client: TestClient) -> None:
    recipe_id, _ = _setup(client)
    _edit(client, recipe_id, TUE, title="Risotto D11 (rinominato)", steps_text="Tostare il riso.")
    with Session(get_engine()) as session:
        assert session.exec(select(MealDose)).all() == []
