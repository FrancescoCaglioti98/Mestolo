"""Recipe book API (T10, PIANO.md §4.1, §4.3): CRUD, servings, search, filters, stats, delete."""

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import get_engine
from app.domain.recipes import cooking_history
from app.models.recipes import Rating, RecipeIngredient, RecipeStep
from app.services import recipes as recipes_service
from tests.recipes_helpers import (
    TODAY,
    Q,
    add_rating,
    add_slot,
    create_recipe,
    get_slot,
    recipe_body,
)

SECTIONED_INGREDIENTS = (
    "## Per l'impasto\n"
    "300 g di farina 00\n"
    "3 uova\n"
    "Per il ripieno:\n"
    "2 zucchine\n"
    "Ricotta: 250 g\n"
    "sale q.b.\n"
    "\n"
    "Farina 00: 50 g"
)
SECTIONED_STEPS = "Impasto:\nImpastate farina e uova.\nRipieno:\nGrattugiate le zucchine.\n"


def _titles(client: TestClient, query: str = "") -> list[str]:
    response = client.get(f"/api/recipes?{Q}{query}")
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


def _lines(recipe_id: int) -> list[RecipeIngredient]:
    with Session(get_engine()) as session:
        statement = select(RecipeIngredient).where(RecipeIngredient.recipe_id == recipe_id)
        return list(session.exec(statement).all())


# --- create and read ----------------------------------------------------------------------


def test_recipe_written_by_hand_with_sections_category_and_tags(client: TestClient) -> None:
    created = create_recipe(
        client,
        title="  Ravioli   di zucchine ",
        category="first_course",
        tags=["Pasta fresca", "verdure", "pasta fresca"],
        difficulty="medium",
        notes="Si congelano crudi.",
        ingredients_text=SECTIONED_INGREDIENTS,
        steps_text=SECTIONED_STEPS,
    )
    assert created["title"] == "Ravioli di zucchine"
    assert created["category"] == "first_course"
    assert created["tags"] == ["pasta fresca", "verdure"]
    assert created["difficulty"] == "medium"
    assert created["language"] == "it"  # default: the language of the settings
    assert created["total_min"] == 25
    assert created["photo_url"] is None
    assert (created["is_favorite"], created["to_try"], created["to_try_since"]) == (
        False,
        False,
        None,
    )

    lines = created["ingredients"]
    assert [(line["group"], line["raw_text"]) for line in lines] == [
        ("Per l'impasto", "300 g di farina 00"),
        ("Per l'impasto", "3 uova"),
        ("Per il ripieno", "2 zucchine"),
        ("Per il ripieno", "Ricotta: 250 g"),
        ("Per il ripieno", "sale q.b."),
        ("Per il ripieno", "Farina 00: 50 g"),
    ]
    assert [line["position"] for line in lines] == list(range(6))
    zucchine = lines[2]
    assert (zucchine["quantity"], zucchine["unit"], zucchine["ingredient_id"]) == (
        2.0,
        "piece",
        "zucchini",
    )
    assert zucchine["ingredient"] == {
        "id": "zucchini",
        "name_it": "zucchina",
        "name_en": "zucchini",
    }
    assert (lines[3]["quantity"], lines[3]["unit"], lines[3]["ingredient_id"]) == (
        250.0,
        "g",
        "ricotta",
    )
    assert (lines[4]["quantity"], lines[4]["note"]) == (None, "q.b.")
    assert [(s["group"], s["text"]) for s in created["steps"]] == [
        ("Impasto", "Impastate farina e uova."),
        ("Ripieno", "Grattugiate le zucchine."),
    ]

    # Read back: the same recipe, and the editor text round-trips without losses.
    read = client.get(f"/api/recipes/{created['id']}?{Q}").json()
    assert read == created
    again = client.put(
        f"/api/recipes/{created['id']}?{Q}",
        json=recipe_body(
            title=read["title"],
            tags=read["tags"],
            difficulty="medium",
            notes=read["notes"],
            ingredients_text=read["ingredients_text"],
            steps_text=read["steps_text"],
        ),
    ).json()
    strip_ids = [{k: v for k, v in line.items() if k != "id"} for line in again["ingredients"]]
    assert strip_ids == [{k: v for k, v in line.items() if k != "id"} for line in lines]
    assert [(s["group"], s["text"]) for s in again["steps"]] == [
        (s["group"], s["text"]) for s in created["steps"]
    ]


def test_lines_store_the_catalog_terms_for_the_search(client: TestClient) -> None:
    created = create_recipe(client, ingredients_text="2 zucchine\n200 g di zucchinette")
    terms = {row.raw_text: row.catalog_terms for row in _lines(created["id"])}
    assert "courgette" in terms["2 zucchine"] and "zucchina" in terms["2 zucchine"]
    assert terms["200 g di zucchinette"] == ""  # not recognized
    assert all(row.mapping_source == "parser" for row in _lines(created["id"]))


def test_language_can_be_chosen_and_defaults_to_the_settings(client: TestClient) -> None:
    assert create_recipe(client, language="en")["language"] == "en"
    assert client.patch("/api/settings", json={"language": "en"}).status_code == 200
    assert create_recipe(client)["language"] == "en"


def test_categories_and_tags_endpoints(client: TestClient) -> None:
    assert client.get("/api/recipes/categories").json() == {
        "items": [
            "appetizer",
            "first_course",
            "main_course",
            "single_course",
            "side_dish",
            "dessert",
            "other",
        ]
    }
    assert client.get("/api/recipes/tags").json() == {"items": []}
    create_recipe(client, tags=["pesce", "forno"])
    create_recipe(client, tags=["Pesce", "veloce"])
    create_recipe(client, tags=["veloce", "estate"])
    assert client.get("/api/recipes/tags").json() == {
        "items": ["pesce", "veloce", "estate", "forno"]
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"category": "pizza"},
        {"title": "   "},
        {"title": "x" * 201},
        {"servings": 0},
        {"servings": 100},
        {"prep_min": -1},
        {"cook_min": 1441},
        {"difficulty": "extreme"},
        {"language": "fr"},
        {"tags": [f"t{i}" for i in range(21)]},
        {"tags": ["x" * 41]},
        {"ingredients_text": "x" * 20_001},
        {"is_favorite": True},  # flags only via PATCH
        {"photo": "photos/x.webp"},
    ],
)
def test_invalid_bodies_are_422(client: TestClient, changes: dict[str, Any]) -> None:
    response = client.post(f"/api/recipes?{Q}", json=recipe_body(**changes))
    assert response.status_code == 422, response.text
    assert client.get(f"/api/recipes?{Q}").json() == {"items": []}


def test_missing_title_category_or_servings_are_422(client: TestClient) -> None:
    for key in ("title", "category", "servings"):
        body = recipe_body()
        del body[key]
        assert client.post(f"/api/recipes?{Q}", json=body).status_code == 422


def test_today_is_required_and_comes_from_the_client(client: TestClient) -> None:
    created = create_recipe(client)
    assert client.get("/api/recipes").status_code == 422
    assert client.get(f"/api/recipes/{created['id']}").status_code == 422
    assert client.get(f"/api/recipes/{created['id']}?today=14-12-2026").status_code == 422
    assert client.post("/api/recipes", json=recipe_body()).status_code == 422


def test_unknown_recipe_is_404_with_a_code(client: TestClient) -> None:
    expected = {"code": "recipe_not_found", "params": {"id": 42}}
    for method, extra in (("GET", {}), ("PUT", {"json": recipe_body()}), ("PATCH", {"json": {}})):
        response = client.request(method, f"/api/recipes/42?{Q}", **extra)
        assert response.status_code == 404
        assert response.json()["detail"] == expected
    assert client.delete(f"/api/recipes/42?{Q}").json()["detail"] == expected


# --- servings ------------------------------------------------------------------------------


def test_servings_scale_on_the_server(client: TestClient) -> None:
    created = create_recipe(
        client,
        servings=2,
        ingredients_text="3 uova\n250 g di farina\nsale q.b.\n1 foglia di alloro\nzucchine",
    )
    url = f"/api/recipes/{created['id']}?{Q}"
    default = client.get(url).json()
    assert default["shown_servings"] == 2
    assert [line["scaled"] for line in default["ingredients"]] == [False] * 5

    four = client.get(f"{url}&servings=3").json()
    assert four["shown_servings"] == 3
    assert four["servings"] == 2  # the recipe does not change
    eggs, flour, salt, bay, zucchine = four["ingredients"]
    # Pieces round up (4.5 → 5, with the exact value), grams stay readable.
    assert eggs["display"] == {
        "amount": 5,
        "unit": "piece",
        "whole": 5,
        "fraction": None,
        "exact": 4.5,
    }
    assert eggs["scaled"] is True
    assert flour["display"]["amount"] == 380 and flour["display"]["unit"] == "g"
    assert flour["split"] == {"label": "di farina", "amount_first": True, "keeps_unit": False}
    assert (salt["display"], salt["scaled"]) == (None, False)
    assert bay["scaled"] is False  # fixed: one bay leaf whatever the servings
    assert (zucchine["display"], zucchine["scaled"]) == (None, False)  # no quantity written
    assert eggs["quantity"] == 3.0  # the written quantity is untouched


@pytest.mark.parametrize("servings", [0, 100, -2])
def test_servings_out_of_range_are_422(client: TestClient, servings: int) -> None:
    created = create_recipe(client)
    assert client.get(f"/api/recipes/{created['id']}?{Q}&servings={servings}").status_code == 422


def test_max_servings_are_accepted(client: TestClient) -> None:
    created = create_recipe(client)
    response = client.get(f"/api/recipes/{created['id']}?{Q}&servings=99")
    assert response.status_code == 200 and response.json()["shown_servings"] == 99


# --- update and flags ----------------------------------------------------------------------


def test_put_replaces_fields_and_lines_but_keeps_flags_and_photo(client: TestClient) -> None:
    created = create_recipe(client, tags=["veloce"])
    rid = created["id"]
    client.patch(f"/api/recipes/{rid}?{Q}", json={"is_favorite": True, "to_try": True})
    updated = client.put(
        f"/api/recipes/{rid}?{Q}",
        json=recipe_body(
            title="Zucchine ripiene",
            category="main_course",
            prep_min=None,
            cook_min=40,
            ingredients_text="4 zucchine tonde",
            steps_text="",
        ),
    )
    assert updated.status_code == 200, updated.text
    data = updated.json()
    assert (data["title"], data["category"], data["total_min"]) == (
        "Zucchine ripiene",
        "main_course",
        40,
    )
    assert [line["raw_text"] for line in data["ingredients"]] == ["4 zucchine tonde"]
    assert data["steps"] == [] and data["steps_text"] == ""
    assert data["tags"] == ["veloce"]
    assert (data["is_favorite"], data["to_try"]) == (True, True)
    assert len(_lines(rid)) == 1
    with Session(get_engine()) as session:
        steps = session.exec(select(RecipeStep).where(RecipeStep.recipe_id == rid)).all()
    assert list(steps) == []


def test_patch_sets_favorite_and_to_try_with_its_date(client: TestClient) -> None:
    rid = create_recipe(client)["id"]
    favorite = client.patch(f"/api/recipes/{rid}?{Q}", json={"is_favorite": True}).json()
    assert (favorite["is_favorite"], favorite["to_try"], favorite["to_try_since"]) == (
        True,
        False,
        None,
    )

    to_try = client.patch(f"/api/recipes/{rid}?{Q}", json={"to_try": True}).json()
    assert to_try["to_try"] is True and to_try["is_favorite"] is True
    since = to_try["to_try_since"]
    assert since is not None and since.endswith("Z")
    # Setting it again keeps the original date.
    assert (
        client.patch(f"/api/recipes/{rid}?{Q}", json={"to_try": True}).json()["to_try_since"]
        == since
    )

    cleared = client.patch(f"/api/recipes/{rid}?{Q}", json={"to_try": False}).json()
    assert (cleared["to_try"], cleared["to_try_since"]) == (False, None)


@pytest.mark.parametrize("body", [{"is_favorite": "yes"}, {"is_favorite": 1}, {"title": "x"}])
def test_patch_rejects_unknown_keys_and_non_booleans(
    client: TestClient, body: dict[str, Any]
) -> None:
    rid = create_recipe(client)["id"]
    assert client.patch(f"/api/recipes/{rid}?{Q}", json=body).status_code == 422


# --- search and quick filters ----------------------------------------------------------------


def test_zucchine_finds_mapped_lines_and_unrecognized_text(client: TestClient) -> None:
    """CA of T10: "zucchine" finds a line mapped on zucchini and an unrecognized "zucchin…"."""
    mapped = create_recipe(client, title="Torta salata", ingredients_text="2 zucchine\n3 uova")
    text_only = create_recipe(
        client, title="Insalata estiva", ingredients_text="200 g di zucchinette\n1 cetriolo"
    )
    create_recipe(client, title="Risotto ai funghi", ingredients_text="300 g di riso\nfunghi")
    assert mapped["ingredients"][0]["ingredient_id"] == "zucchini"
    assert text_only["ingredients"][0]["ingredient_id"] is None

    for query in ("zucchine", "zucchina", "Zucchini", "ZUCCHINE"):
        assert sorted(_titles(client, f"&q={query}")) == ["Insalata estiva", "Torta salata"], query
    # Through the catalog synonyms of the mapped line only.
    assert _titles(client, "&q=courgette") == ["Torta salata"]


def test_search_by_name_tag_and_several_words(client: TestClient) -> None:
    create_recipe(
        client, title="Pasta al pesto", tags=["veloce"], ingredients_text="320 g di spaghetti"
    )
    create_recipe(client, title="Pesce al forno", tags=["forno"], ingredients_text="2 orate")
    create_recipe(client, title="Torta di mele", tags=["dolce"], ingredients_text="3 mele")
    assert _titles(client, "&q=pesto") == ["Pasta al pesto"]
    assert _titles(client, "&q=forno") == ["Pesce al forno"]
    assert _titles(client, "&q=perché") == []
    assert _titles(client, "&q=pasta veloce") == ["Pasta al pesto"]  # every word must match
    assert _titles(client, "&q=pasta dolce") == []
    assert _titles(client, "&q=mela") == ["Torta di mele"]
    assert _titles(client, "&q=!!") == ["Pasta al pesto", "Pesce al forno", "Torta di mele"]
    assert _titles(client, '&q="NEAR(') == []  # FTS syntax is never interpreted


def test_search_ranks_titles_before_ingredients(client: TestClient) -> None:
    create_recipe(client, title="Frittata", ingredients_text="4 uova\n2 zucchine")
    create_recipe(client, title="Zucchine trifolate", ingredients_text="3 zucchine\naglio")
    assert _titles(client, "&q=zucchine") == ["Zucchine trifolate", "Frittata"]


def test_without_search_the_list_is_alphabetical(client: TestClient) -> None:
    for title in ("pasta e fagioli", "Zuppa", "Ànatra all'arancia", "Brodo"):
        create_recipe(client, title=title)
    assert _titles(client) == ["Ànatra all'arancia", "Brodo", "pasta e fagioli", "Zuppa"]


def test_quick_filters(client: TestClient) -> None:
    favorite = create_recipe(client, title="Preferita", prep_min=10, cook_min=20)["id"]
    to_try = create_recipe(
        client, title="Da provare", prep_min=10, cook_min=21, category="dessert"
    )["id"]
    create_recipe(client, title="Senza tempi", prep_min=None, cook_min=None)
    cooked = create_recipe(client, title="Cucinata", prep_min=5, cook_min=None)["id"]
    client.patch(f"/api/recipes/{favorite}?{Q}", json={"is_favorite": True})
    client.patch(f"/api/recipes/{to_try}?{Q}", json={"to_try": True})
    add_slot(cooked, -1)

    assert _titles(client, "&favorite=true") == ["Preferita"]
    assert _titles(client, "&to_try=true") == ["Da provare"]
    assert _titles(client, "&quick=true") == ["Cucinata", "Preferita"]  # ≤ 30 min, times known
    assert _titles(client, "&never_cooked=true") == ["Da provare", "Preferita", "Senza tempi"]
    assert _titles(client, "&category=dessert") == ["Da provare"]
    assert _titles(client, "&quick=true&never_cooked=true") == ["Preferita"]
    assert _titles(client, "&favorite=false") == _titles(client)
    assert _titles(client, "&q=zucchine&category=dessert") == ["Da provare"]
    assert client.get(f"/api/recipes?{Q}&category=pizza").status_code == 422


def test_never_cooked_depends_on_the_clients_today(client: TestClient) -> None:
    rid = create_recipe(client, title="Domani")["id"]
    add_slot(rid, 1)
    assert _titles(client, "&never_cooked=true") == ["Domani"]
    response = client.get("/api/recipes?today=2026-12-16&never_cooked=true")
    assert response.json() == {"items": []}


# --- statistics --------------------------------------------------------------------------------


def test_statistics_from_done_meals_and_ratings(client: TestClient) -> None:
    rid = create_recipe(client)["id"]
    other = create_recipe(client, title="Altra")["id"]
    add_slot(rid, -7)
    add_slot(rid, -2, meal="lunch")
    add_slot(rid, -1, skipped=True)  # skipped: not done
    add_slot(None, -1, meal="lunch", kind="leftover")  # leftovers never count
    add_slot(rid, 0, meal="lunch")  # today, not cooked yet: not done
    add_slot(rid, 0, cooked=True)  # cooked with the cooking mode: done
    add_slot(rid, 3)  # future
    add_slot(other, -3)
    add_rating(rid, "liked", 5)
    add_rating(rid, "liked", 4)
    add_rating(rid, "disliked")

    recipe = client.get(f"/api/recipes/{rid}?{Q}").json()
    assert recipe["stats"] == {
        "times_cooked": 3,
        "last_cooked_on": TODAY.isoformat(),
        "liked": 2,
        "disliked": 1,
        "stars_avg": 4.5,
        "stars_count": 2,
    }
    assert (recipe["times_cooked"], recipe["last_cooked_on"]) == (3, TODAY.isoformat())
    assert recipe["future_meals"] == 2  # today's lunch and the one in 3 days
    listed = {item["id"]: item for item in client.get(f"/api/recipes?{Q}").json()["items"]}
    assert (listed[rid]["times_cooked"], listed[rid]["last_cooked_on"]) == (3, TODAY.isoformat())
    assert listed[other]["times_cooked"] == 1

    # A day later today's lunch is done too, and only the future meal is upcoming.
    later = client.get(f"/api/recipes/{rid}?today=2026-12-15").json()
    assert later["stats"]["times_cooked"] == 4
    assert later["future_meals"] == 1


# --- delete --------------------------------------------------------------------------------------


def test_delete_empties_only_the_upcoming_meals_and_the_drafts(client: TestClient) -> None:
    rid = create_recipe(client)["id"]
    keep = create_recipe(client, title="Resta")["id"]
    past = add_slot(rid, -2)
    past_skipped = add_slot(rid, -1, skipped=True)
    cooked_today = add_slot(rid, 0, cooked=True)
    today_lunch = add_slot(rid, 0, meal="lunch")  # not cooked yet: upcoming
    future = add_slot(rid, 2)
    other = add_slot(keep, 1)
    draft = add_slot(None, 3, kind="empty", draft_recipe_id=rid, draft_rejected=[keep, rid])
    add_rating(rid, "liked", 5)
    assert client.get(f"/api/recipes/{rid}?{Q}").json()["future_meals"] == 2

    assert client.delete(f"/api/recipes/{rid}").status_code == 422  # today is required
    assert client.delete(f"/api/recipes/{rid}?{Q}").status_code == 204
    assert client.get(f"/api/recipes/{rid}?{Q}").status_code == 404
    # Exactly the meals announced by the confirmation become empty.
    for slot_id in (today_lunch, future):
        slot = get_slot(slot_id)
        assert (slot.kind, slot.recipe_id, slot.cooked_at, slot.skipped) == (
            "empty",
            None,
            None,
            False,
        )
        assert (slot.people, slot.servings) == (2, 2)
    # The history stays: past, skipped and cooked meals keep their recipe.
    for slot_id, skipped, cooked in (
        (past, False, False),
        (past_skipped, True, False),
        (cooked_today, False, True),
    ):
        slot = get_slot(slot_id)
        assert (slot.kind, slot.recipe_id, slot.skipped) == ("recipe", rid, skipped)
        assert (slot.cooked_at is not None) == cooked
    kept = get_slot(other)
    assert (kept.kind, kept.recipe_id) == ("recipe", keep)
    drafted = get_slot(draft)
    assert (drafted.draft_recipe_id, drafted.draft_reasons, drafted.draft_rejected) == (
        None,
        [],
        [keep],
    )
    assert client.delete(f"/api/recipes/{rid}?{Q}").status_code == 404  # already deleted


def test_deleted_recipe_leaves_the_book_but_keeps_what_the_past_meals_need(
    client: TestClient,
) -> None:
    rid = create_recipe(client, tags=["estate", "veloce"])["id"]
    create_recipe(client, title="Resta", ingredients_text="2 zucchine\nsale q.b.")
    past = add_slot(rid, -3)
    add_rating(rid, "liked", 5)
    assert _titles(client, "&q=pasta") == ["Pasta e zucchine"]

    assert client.delete(f"/api/recipes/{rid}?{Q}").status_code == 204
    # Gone from the list, the search (name and ingredient), the tags and every route.
    assert _titles(client) == ["Resta"]
    assert _titles(client, "&q=pasta") == []
    assert _titles(client, "&q=zucchine") == ["Resta"]
    assert "estate" not in client.get("/api/recipes/tags").json()["items"]
    for method, extra in (("PUT", {"json": recipe_body()}), ("PATCH", {"json": {}})):
        assert client.request(method, f"/api/recipes/{rid}?{Q}", **extra).status_code == 404
    assert client.get(f"/api/recipes/{rid}/photo").status_code == 404
    # The past meal keeps the recipe, its lines (pantry uses of §4.8) and its ratings.
    assert get_slot(past).recipe_id == rid
    assert [row.raw_text for row in _lines(rid)] == ["2 zucchine", "200 g di pasta", "sale q.b."]
    with Session(get_engine()) as session:
        ratings = list(session.exec(select(Rating).where(Rating.recipe_id == rid)))
        assert [(r.verdict, r.stars) for r in ratings] == [("liked", 5)]
        assert list(session.exec(select(RecipeStep).where(RecipeStep.recipe_id == rid)))
        meals = recipes_service.meals_by_recipe(session, rid)[rid]
    assert cooking_history(meals, TODAY) == (1, TODAY - dt.timedelta(days=3))
