"""Parser preview and line corrections: `POST /api/ingredients/parse`, `PUT .../aliases`."""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.db import get_engine
from app.models.recipes import IngredientAlias
from tests.recipes_helpers import Q, create_recipe


def _preview(client: TestClient, text: str) -> list[dict[str, object]]:
    response = client.post("/api/ingredients/parse", json={"text": text})
    assert response.status_code == 200, response.text
    lines: list[dict[str, object]] = response.json()["lines"]
    return lines


def _display(amount: float, unit: str) -> dict[str, object]:
    return {"amount": amount, "unit": unit, "whole": int(amount), "fraction": None, "exact": None}


def test_preview_gives_sections_quantities_and_recognition(client: TestClient) -> None:
    lines = _preview(
        client,
        "## Per la base\n200 g di farina\n\n- 2 zucchine\nPer la crema:\n"
        "panna (facoltativa)\nsale q.b.\n200 g di zucchinette",
    )
    assert lines == [
        {
            "group": "Per la base",
            "raw_text": "200 g di farina",
            "quantity": 200.0,
            "unit": "g",
            "ingredient_id": "flour",
            "ingredient": {"id": "flour", "name_it": "farina 00", "name_en": "all-purpose flour"},
            "note": "",
            "optional": False,
            "display": _display(200.0, "g"),
        },
        {
            "group": "Per la base",
            "raw_text": "- 2 zucchine",
            "quantity": 2.0,
            "unit": "piece",
            "ingredient_id": "zucchini",
            "ingredient": {"id": "zucchini", "name_it": "zucchina", "name_en": "zucchini"},
            "note": "",
            "optional": False,
            "display": _display(2.0, "piece"),
        },
        {
            "group": "Per la crema",
            "raw_text": "panna (facoltativa)",
            "quantity": None,
            "unit": None,
            "ingredient_id": "cream",
            "ingredient": {"id": "cream", "name_it": "panna", "name_en": "cream"},
            "note": "",
            "optional": True,
            "display": None,
        },
        {
            "group": "Per la crema",
            "raw_text": "sale q.b.",
            "quantity": None,
            "unit": None,
            "ingredient_id": "salt",
            "ingredient": {"id": "salt", "name_it": "sale", "name_en": "salt"},
            "note": "q.b.",
            "optional": False,
            "display": None,
        },
        {
            "group": "Per la crema",
            "raw_text": "200 g di zucchinette",
            "quantity": 200.0,
            "unit": "g",
            "ingredient_id": None,
            "ingredient": None,
            "note": "",
            "optional": False,
            "display": _display(200.0, "g"),
        },
    ]


def test_preview_is_the_same_as_the_saved_lines_and_saves_nothing(client: TestClient) -> None:
    text = "## Impasto\n300 g di farina 00\n3 uova\n## Ripieno\nRicotta: 250 g\nnoce moscata q.b."
    preview = _preview(client, text)
    assert client.get(f"/api/recipes?{Q}").json() == {"items": []}
    saved = create_recipe(client, ingredients_text=text)["ingredients"]
    keys = (
        "group",
        "raw_text",
        "quantity",
        "unit",
        "ingredient_id",
        "ingredient",
        "note",
        "optional",
    )
    # ``display`` is only in the preview (the recipe gives it for the shown servings).
    assert [{key: line[key] for key in keys} for line in preview] == [
        {key: line[key] for key in keys} for line in saved
    ]


def test_preview_shows_converted_quantities_rounded_and_the_saved_line_stays_exact(
    client: TestClient,
) -> None:
    """FIX-26 (collaudo finale): the preview showed "453,6 g", "425,25 g", "226,8 g"."""
    text = (
        "1 lb. ground beef\n1 15oz. can diced tomatoes\n8 oz. elbow macaroni\n"
        "2 cups beef broth\n1/2 tsp salt\n2 green onions"
    )
    shown = {}
    for line in _preview(client, text):
        display = line["display"]
        assert isinstance(display, dict)
        shown[line["raw_text"]] = (
            line["quantity"],
            (display["amount"], display["unit"], display["fraction"]),
        )
    assert shown == {
        "1 lb. ground beef": (453.6, (450.0, "g", None)),
        "1 15oz. can diced tomatoes": (425.25, (430.0, "g", None)),
        "8 oz. elbow macaroni": (226.8, (230.0, "g", None)),
        "2 cups beef broth": (480.0, (480.0, "ml", None)),
        "1/2 tsp salt": (0.5, (0.5, "tsp", "1/2")),
        "2 green onions": (2.0, (2.0, "piece", None)),
    }
    # Only what is shown is rounded: the saved lines keep the exact conversion.
    saved = create_recipe(client, ingredients_text=text)["ingredients"]
    assert [(line["raw_text"], line["quantity"], line["unit"]) for line in saved] == [
        ("1 lb. ground beef", 453.6, "g"),
        ("1 15oz. can diced tomatoes", 425.25, "g"),
        ("8 oz. elbow macaroni", 226.8, "g"),
        ("2 cups beef broth", 480.0, "ml"),
        ("1/2 tsp salt", 0.5, "tsp"),
        ("2 green onions", 2.0, "piece"),
    ]


def test_preview_of_empty_or_too_long_text(client: TestClient) -> None:
    assert _preview(client, "") == []
    assert _preview(client, "\n  \n## Solo una sezione\n") == []
    assert client.post("/api/ingredients/parse", json={"text": "x" * 20_001}).status_code == 422
    assert client.post("/api/ingredients/parse", json={}).status_code == 422


def test_correction_becomes_an_alias_for_every_recipe(client: TestClient) -> None:
    first = create_recipe(client, title="Prima", ingredients_text="200 g di zucchinette\n2 uova")
    second = create_recipe(client, title="Seconda", ingredients_text="300 g zucchinette (piccole)")
    assert client.get(f"/api/recipes?{Q}&q=courgette").json() == {"items": []}

    response = client.put(
        f"/api/ingredients/aliases?{Q}",
        json={"line": "200 g di zucchinette", "ingredient_id": "zucchini"},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "name": "zucchinette",
        "ingredient_id": "zucchini",
        "lines_updated": 2,
    }

    for recipe in (first, second):
        line = client.get(f"/api/recipes/{recipe['id']}?{Q}").json()["ingredients"][0]
        assert line["ingredient_id"] == "zucchini"
    # The quantities are untouched, the search by ingredient follows the correction.
    assert (
        client.get(f"/api/recipes/{second['id']}?{Q}").json()["ingredients"][0]["quantity"] == 300
    )
    titles = [r["title"] for r in client.get(f"/api/recipes?{Q}&q=courgette").json()["items"]]
    assert sorted(titles) == ["Prima", "Seconda"]
    # The preview and the next saves use the alias too.
    assert _preview(client, "1 kg di zucchinette")[0]["ingredient_id"] == "zucchini"
    third = create_recipe(client, title="Terza", ingredients_text="zucchinette")
    assert third["ingredients"][0]["ingredient_id"] == "zucchini"


def test_nessuno_leaves_the_line_unrecognized_everywhere(client: TestClient) -> None:
    recipe = create_recipe(client, ingredients_text="1 noce di burro\n2 zucchine")
    assert recipe["ingredients"][1]["ingredient_id"] == "zucchini"
    response = client.put(
        f"/api/ingredients/aliases?{Q}", json={"line": "2 zucchine", "ingredient_id": None}
    )
    assert response.json() == {"name": "zucchine", "ingredient_id": None, "lines_updated": 1}
    lines = client.get(f"/api/recipes/{recipe['id']}?{Q}").json()["ingredients"]
    assert (lines[0]["ingredient_id"], lines[1]["ingredient_id"]) == ("butter", None)
    assert _preview(client, "3 zucchine")[0]["ingredient_id"] is None

    # A new correction replaces the alias.
    client.put(
        f"/api/ingredients/aliases?{Q}", json={"line": "zucchine", "ingredient_id": "zucchini"}
    )
    with Session(get_engine()) as session:
        alias = session.get(IngredientAlias, "zucchine")
        assert alias is not None and alias.ingredient_id == "zucchini"
    assert (
        client.get(f"/api/recipes/{recipe['id']}?{Q}").json()["ingredients"][1]["ingredient_id"]
        == "zucchini"
    )


def test_alias_errors(client: TestClient) -> None:
    unknown = client.put(
        f"/api/ingredients/aliases?{Q}", json={"line": "2 zucchine", "ingredient_id": "unicorn"}
    )
    assert unknown.status_code == 400
    assert unknown.json()["detail"] == {"code": "ingredient_not_found", "params": {"id": "unicorn"}}
    no_name = client.put(
        f"/api/ingredients/aliases?{Q}", json={"line": "q.b.", "ingredient_id": "salt"}
    )
    assert no_name.status_code == 400
    assert no_name.json()["detail"] == {"code": "line_without_name", "params": {}}
    assert (
        client.put(
            f"/api/ingredients/aliases?{Q}", json={"line": "", "ingredient_id": None}
        ).status_code
        == 422
    )
    assert client.put(f"/api/ingredients/aliases?{Q}", json={"line": "uova"}).status_code == 422
    with Session(get_engine()) as session:
        assert session.get(IngredientAlias, "zucchine") is None
