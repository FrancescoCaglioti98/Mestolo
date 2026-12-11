"""Reading a page (T12, ``app.services.recipe_import.extract_recipe``): the hard cases.

Small hand-written pages. The import may lose a section name (the recipe stays flat),
never an ingredient line, and never turns a line into a heading.
"""

from __future__ import annotations

import json

import pytest

from app.domain.ingredient_parser import TextLine, split_sections
from app.domain.recipe_import import draft_ingredients_text
from app.services.recipe_import import NoRecipeError, extract_recipe

URL = "https://sito.example/ricetta"


def _page(recipe: dict[str, object], body: str = "") -> str:
    data = {"@context": "https://schema.org", "@type": "Recipe", **recipe}
    return (
        '<html lang="it"><head><script type="application/ld+json">'
        f"{json.dumps(data)}</script></head><body>{body}</body></html>"
    )


def _texts(lines: tuple[TextLine, ...]) -> list[str]:
    return [line.text for line in lines]


def test_site_groups_that_lose_a_line_are_ignored() -> None:
    # WP Recipe Maker groups matched by similarity: the two HTML items both resemble
    # "30 g di arachidi tostate", so "30 g di nocciole tostate" would vanish. The
    # groups are dropped and every extracted line is kept.
    body = """
    <div class="wprm-recipe-ingredient-group"><h4 class="wprm-recipe-group-name">A</h4>
      <ul><li class="wprm-recipe-ingredient">30 g di arachidi tostate</li></ul></div>
    <div class="wprm-recipe-ingredient-group"><h4 class="wprm-recipe-group-name">B</h4>
      <ul><li class="wprm-recipe-ingredient">30 g di arachidi tostate e salate</li></ul></div>
    """
    recipe = extract_recipe(
        _page(
            {
                "name": "Prova",
                "recipeIngredient": ["30 g di arachidi tostate", "30 g di nocciole tostate"],
            },
            body,
        ),
        URL,
    )
    assert _texts(recipe.ingredients) == ["30 g di arachidi tostate", "30 g di nocciole tostate"]


def test_line_breaks_inside_an_ingredient_never_make_a_heading() -> None:
    recipe = extract_recipe(
        _page({"name": "Prova", "recipeIngredient": ["Arachidi\nPer la salsa:", "1 uovo"]}), URL
    )
    assert _texts(recipe.ingredients) == ["Arachidi Per la salsa:", "1 uovo"]
    back = split_sections(draft_ingredients_text(recipe.ingredients), "ingredients")
    assert [(b.group, b.text) for b in back] == [("", "Arachidi Per la salsa:"), ("", "1 uovo")]


@pytest.mark.parametrize("line", ["Per la salsa:", "Impasto:", "## Ripieno", "Arachidi:"])
def test_heading_like_ingredients_stay_ingredient_lines(line: str) -> None:
    recipe = extract_recipe(_page({"name": "Prova", "recipeIngredient": [line, "1 uovo"]}), URL)
    back = split_sections(draft_ingredients_text(recipe.ingredients), "ingredients")
    assert [(b.group, b.text) for b in back] == [("", line), ("", "1 uovo")]


def test_html_headings_with_a_different_count_stay_flat() -> None:
    body = """<h3>Per la pasta</h3><ul class="ingredients"><li>200 g di farina</li></ul>
    <h3>Per il sugo</h3><ul class="ingredients"><li>1 cipolla</li></ul>"""
    recipe = extract_recipe(
        _page(
            {"name": "Prova", "recipeIngredient": ["200 g di farina", "1 cipolla", "sale q.b."]},
            body,
        ),
        URL,
    )
    assert [line.group for line in recipe.ingredients] == ["", "", ""]


def test_html_headings_that_do_not_match_the_lines_stay_flat() -> None:
    # Same count, but the HTML items are something else (a list of tools).
    body = """<h3>Attrezzi</h3><ul class="ingredients"><li>Frusta</li></ul>
    <h3>Altro</h3><ul class="ingredients"><li>Ciotola</li></ul>"""
    recipe = extract_recipe(
        _page({"name": "Prova", "recipeIngredient": ["200 g di farina", "1 cipolla"]}, body), URL
    )
    assert [line.group for line in recipe.ingredients] == ["", ""]


def test_html_headings_with_a_line_without_section_after_a_section_stay_flat() -> None:
    body = """<ul class="ingredients"><li>200 g di farina</li></ul>
    <h3>Per il sugo</h3><ul class="ingredients"><li>1 cipolla</li></ul>
    <h3>Per la crema</h3><ul class="ingredients"><li>1 uovo</li></ul>"""
    recipe = extract_recipe(
        _page({"name": "P", "recipeIngredient": ["200 g di farina", "1 cipolla", "1 uovo"]}, body),
        URL,
    )
    assert [line.group for line in recipe.ingredients] == ["", "Per il sugo", "Per la crema"]


def test_nested_sections_and_item_lists_in_the_steps() -> None:
    recipe = extract_recipe(
        _page(
            {
                "name": "Prova",
                "recipeIngredient": ["1 uovo"],
                "recipeInstructions": {
                    "@type": "ItemList",
                    "itemListElement": [
                        {
                            "@type": "HowToSection",
                            "name": "Impasto",
                            "itemListElement": [
                                {"@type": "HowToStep", "text": "Impastate."},
                                {
                                    "@type": "HowToStep",
                                    "itemListElement": {
                                        "@type": "HowToDirection",
                                        "text": "Riposo.",
                                    },
                                },
                            ],
                        },
                        {
                            "@type": "HowToSection",
                            "name": "Cottura",
                            "itemListElement": "Cuocete 3 .",
                        },
                    ],
                },
            }
        ),
        URL,
    )
    assert [(s.group, s.text) for s in recipe.steps] == [
        ("Impasto", "Impastate."),
        ("Impasto", "Riposo."),
        ("Cottura", "Cuocete."),
    ]


def test_photo_numbers_in_the_middle_without_html_markers_are_kept() -> None:
    # No span.num-step in the HTML: only the safe case is cleaned (Lezioni §5).
    recipe = extract_recipe(
        _page(
            {
                "name": "Prova",
                "recipeIngredient": ["1 cipolla"],
                "recipeInstructions": ["Tritate la cipolla 1 , il sedano 2 e la carota 3 ."],
            }
        ),
        URL,
    )
    assert _texts(recipe.steps) == ["Tritate la cipolla 1 , il sedano 2 e la carota."]


@pytest.mark.parametrize(
    "html",
    [
        "<html><body><h1>Niente</h1></body></html>",
        "",
        _page({"recipeIngredient": ["1 uovo"]}),  # no name
        _page({"name": "Solo titolo"}),  # neither ingredients nor steps
        '<html><head><script type="application/ld+json">{not json</script></head></html>',
    ],
)
def test_pages_without_a_recipe(html: str) -> None:
    with pytest.raises(NoRecipeError):
        extract_recipe(html, URL)


def test_relative_and_non_http_images() -> None:
    page = _page({"name": "P", "recipeIngredient": ["1 uovo"], "image": "javascript:alert(1)"})
    assert extract_recipe(page, URL).image_url is None
    page = (
        '<html><head><meta property="og:image" content="/img/foto.jpg">'
        + _page({"name": "P", "recipeIngredient": ["1 uovo"]})[len("<html><head>") :]
    )
    assert extract_recipe(page, URL).image_url == "https://sito.example/img/foto.jpg"


def test_long_title_is_shortened_but_lines_are_not() -> None:
    long_line = "1 " + "cipolla " * 100
    recipe = extract_recipe(_page({"name": "T" * 300, "recipeIngredient": [long_line]}), URL)
    assert len(recipe.title) == 200
    assert _texts(recipe.ingredients) == [long_line.strip()]


def test_ingredient_objects_are_never_turned_into_text() -> None:
    # Items that are not text (an object per line): never "{'name': 'farina'}" in the
    # editor; the page is not imported and the user writes the recipe by hand.
    page = _page(
        {"name": "Prova", "recipeIngredient": [{"name": "farina"}], "recipeInstructions": ["X."]}
    )
    with pytest.raises(NoRecipeError):
        extract_recipe(page, URL)
