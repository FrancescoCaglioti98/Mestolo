"""The import never loses text of a line (T14, verification 1; PIANO §1).

``visible_text`` removes only real HTML markup: ``<arachidi>`` or ``&lt;arachidi&gt;``
in a recipe line is text, and a ``<br>`` never merges two words. The property test
builds many lines from pieces of text, entities and markup and checks that the text a
reader sees in the page is, apart from whitespace, entirely in the line of the draft.
Pages are hand-written; no network.
"""

from __future__ import annotations

import json
import random
import re
from typing import Any

import pytest
from bs4 import BeautifulSoup

from app.domain.ingredient_parser import split_sections
from app.domain.recipe_import import (
    HTML_ELEMENTS,
    draft_ingredients_text,
    draft_steps_text,
    visible_text,
)
from app.services import recipe_import
from app.services.recipe_import import NoRecipeError, extract_recipe

URL = "https://sito.example/ricetta"
WORDS = [
    "burro",
    "arachidi",
    "sesamo",
    "noci",
    "latte",
    "farina",
    "uova",
    "pinoli",
    "200",
    "di",
    "o",
    "con",
]


def _page(recipe: dict[str, Any], body: str = "") -> str:
    data = {"@context": "https://schema.org", "@type": "Recipe", "name": "Prova", **recipe}
    return (
        '<html lang="it"><head><script type="application/ld+json">'
        f"{json.dumps(data)}</script></head><body>{body}</body></html>"
    )


def _bare(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _ingredient_lines(page: str, url: str = URL) -> list[str]:
    extracted = extract_recipe(page, url)
    return [
        line.text
        for line in split_sections(draft_ingredients_text(extracted.ingredients), "ingredients")
    ]


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("1 cucchiaio di burro &lt;arachidi&gt;", "1 cucchiaio di burro <arachidi>"),
        ("1 cucchiaio di burro <arachidi>", "1 cucchiaio di burro <arachidi>"),
        ("200 g di pane <con sesamo>", "200 g di pane <con sesamo>"),
        ("Noci <o nocciole>", "Noci <o nocciole>"),
        ("<p nocciole>", "<p nocciole>"),  # a bare word after the name: text, not a tag
        ("30 g di mandorle<br>o pinoli", "30 g di mandorle o pinoli"),
        ("30 g di mandorle<br/>o pinoli", "30 g di mandorle o pinoli"),
        ('<strong>burro</strong> e <span class="x">noci</span>', "burro e noci"),
        # Markup that appears only after a decoding is text (verification 3 of T14).
        ("&amp;lt;b&amp;gt;noci&amp;lt;/b&amp;gt;", "<b>noci</b>"),
        ("burro &lt;!-- di arachidi --&gt;", "burro <!-- di arachidi -->"),
        ("burro &amp;lt;!-- di arachidi --&amp;gt;", "burro <!-- di arachidi -->"),
        ("burro &lt;span title=arachidi&gt;", "burro <span title=arachidi>"),
        ("burro &lt;span title=&quot;arachidi&quot;&gt;", 'burro <span title="arachidi">'),
        # Comments are never removed, not even unescaped ones.
        ("burro <!-- di arachidi -->", "burro <!-- di arachidi -->"),
        # Entities only with their ";": "&notte" is text.
        ("pane &notte &para;", "pane &notte ¶"),
        ("< 5 g di sale", "< 5 g di sale"),
        ("sale & pepe &#39;q.b.&#39;", "sale & pepe 'q.b.'"),
        ('<a href="https://x.example">arachidi</a> tostate', "arachidi tostate"),
    ],
)
def test_visible_text_removes_only_real_markup(raw: str, shown: str) -> None:
    assert " ".join(visible_text(raw).split()) == shown


@pytest.mark.parametrize(
    "raw", ["burro <span title=arachidi>noci</span>", "burro &lt;arachidi&gt;", "a &amp; b"]
)
def test_text_values_are_never_changed(raw: str) -> None:
    # Microdata values are already text (extruct): nothing is removed or decoded.
    assert visible_text(raw, markup=False) == raw


def test_line_break_ends_a_line_of_the_steps() -> None:
    assert visible_text("Tostate le noci.<br>Unite il burro.", "\n").splitlines() == [
        "Tostate le noci.",
        "Unite il burro.",
    ]


def _piece(rng: random.Random) -> tuple[str, str]:
    """A piece of a line as written in the page, and as a reader sees it."""
    word, other = rng.choice(WORDS), rng.choice(WORDS)
    return rng.choice(
        [
            (word, word),
            (f"<{word}>", f"<{word}>"),
            (f"<{word} {other}>", f"<{word} {other}>"),
            (f"&lt;{word}&gt;", f"<{word}>"),
            (f"&amp;lt;{word}&amp;gt;", f"<{word}>"),
            (f"<strong>{word}</strong>", word),
            (f'<span class="q">{word}</span>', word),
            (f"<em>{word}</em>{other}", f"{word}{other}"),
            (f"{word}<br>{other}", f"{word} {other}"),
            (f"{word}<br />{other}", f"{word} {other}"),
            # Comments and escaped markup (verification 3): every word stays.
            (f"<!-- {word} {other} -->", f"<!-- {word} {other} -->"),
            (f"&lt;!-- {word} --&gt;", f"<!-- {word} -->"),
            (f"&amp;lt;!-- {word} --&amp;gt;", f"<!-- {word} -->"),
            (
                f"&lt;span title={word}&gt;{other}&lt;/span&gt;",
                f"<span title={word}>{other}</span>",
            ),
            (f"&lt;a href=&quot;{word}&quot;&gt;", f'<a href="{word}">'),
            (f"&amp;lt;span title=&amp;quot;{word}&amp;quot;&amp;gt;", f'<span title="{word}">'),
            # Attribute of real markup written in the value: not visible text.
            (f'<span title="{other}">{word}</span>', word),
            ("&amp;", "&"),
            ("&#39;", "'"),
            ("(", "("),
            ("<", "<"),
            ("q.b.", "q.b."),
        ]
    )


def _lines(seed: int, count: int) -> list[tuple[str, str]]:
    rng = random.Random(seed)
    lines = []
    for _ in range(count):
        pieces = [(w, w) for w in [rng.choice(WORDS[:8])]]  # every line has a word
        pieces += [_piece(rng) for _ in range(rng.randint(1, 6))]
        rng.shuffle(pieces)
        lines.append((" ".join(p[0] for p in pieces), " ".join(p[1] for p in pieces)))
    return lines


def test_words_of_the_property_test_are_not_html_elements() -> None:
    assert not set(WORDS) & HTML_ELEMENTS


@pytest.mark.parametrize("seed", range(8))
def test_property_no_text_of_an_ingredient_line_is_lost(seed: int) -> None:
    lines = _lines(seed, 40)
    page = _page(
        {"recipeIngredient": [raw for raw, _ in lines], "recipeInstructions": ["Servite."]}
    )
    final = _ingredient_lines(page)
    assert len(final) == len(lines), (lines, final)
    for (raw, shown), line in zip(lines, final, strict=True):
        assert _bare(shown) in _bare(line), (raw, shown, line)


@pytest.mark.parametrize("seed", range(4))
def test_property_no_text_of_a_step_is_lost(seed: int) -> None:
    lines = _lines(100 + seed, 20)
    page = _page({"recipeIngredient": ["1 uovo"], "recipeInstructions": [raw for raw, _ in lines]})
    extracted = extract_recipe(page, URL)
    steps = [s.text for s in split_sections(draft_steps_text(extracted.steps), "steps")]
    # A <br> ends a step line: the text of the page is still all there, in order.
    assert _bare(" ".join(shown for _, shown in lines)) == _bare(" ".join(steps)), (lines, steps)


def _html_piece(rng: random.Random) -> str:
    """A piece of the HTML of a microdata item (what a browser shows is its DOM text)."""
    word, other = rng.choice(WORDS), rng.choice(WORDS)
    return rng.choice(
        [
            word,
            f"&lt;{word}&gt;",
            f"&lt;!-- {word} {other} --&gt;",
            f"&amp;lt;!-- {word} --&amp;gt;",
            f"&lt;span title={word}&gt;",
            f"&amp;lt;{word}&amp;gt;",
            f"<strong>{word}</strong>",
            f'<span title="{other}">{word}</span>',
            f"<!-- {other} -->",  # a real comment: not shown
            "&amp;",
            "q.b.",
        ]
    )


@pytest.mark.parametrize("seed", range(6))
def test_property_no_visible_text_of_a_microdata_line_is_lost(seed: int) -> None:
    rng = random.Random(500 + seed)
    items = []
    for _ in range(25):
        pieces = [rng.choice(WORDS[:8])] + [_html_piece(rng) for _ in range(rng.randint(1, 6))]
        rng.shuffle(pieces)
        items.append(" ".join(pieces))
    body = "".join(f'<li itemprop="recipeIngredient">{item}</li>' for item in items)
    page = (
        '<html lang="it"><body><div itemscope itemtype="https://schema.org/Recipe">'
        f'<h1 itemprop="name">Prova</h1><ul>{body}</ul>'
        '<p itemprop="recipeInstructions">Impastate.</p></div></body></html>'
    )
    final = _ingredient_lines(page)
    assert len(final) == len(items), (items, final)
    for item, line in zip(items, final, strict=True):
        shown = BeautifulSoup(f"<li>{item}</li>", "html.parser").get_text()
        assert _bare(shown) in _bare(line), (item, shown, line)


def test_microdata_line_with_escaped_brackets_keeps_the_word() -> None:
    page = """<html lang="it"><body><div itemscope itemtype="https://schema.org/Recipe">
      <h1 itemprop="name">Biscotti</h1>
      <ul><li itemprop="recipeIngredient">1 cucchiaio di burro &lt;arachidi&gt;</li>
          <li itemprop="recipeIngredient">1 uovo</li></ul>
      <p itemprop="recipeInstructions">Impastate.</p></div></body></html>"""
    assert _ingredient_lines(page) == ["1 cucchiaio di burro <arachidi>", "1 uovo"]


def test_section_and_step_text_keep_bracketed_words() -> None:
    page = _page(
        {
            "recipeIngredient": ["1 uovo"],
            "recipeInstructions": [
                {
                    "@type": "HowToSection",
                    "name": "Crema &lt;senza latte&gt;",
                    "itemListElement": [
                        {"@type": "HowToStep", "text": "Unite le &lt;arachidi&gt; tostate."}
                    ],
                },
                {"@type": "HowToSection", "name": "Base", "itemListElement": ["Cuocete."]},
            ],
        }
    )
    extracted = extract_recipe(page, URL)
    assert [(s.group, s.text) for s in extracted.steps] == [
        ("Crema <senza latte>", "Unite le <arachidi> tostate."),
        ("Base", "Cuocete."),
    ]


KNOWN_SITE_PAGES = [
    # Scrapers of known sites read the HTML (li, dd, div, p, attributes): without
    # recipeIngredient in the page their lines are never used (verification 2).
    (
        "https://ricette.giallozafferano.it/Biscotti.html",
        '<dl><dd class="gz-ingredient">Burro &lt;arachidi&gt; <span>30 g</span></dd></dl>',
    ),
    (
        "https://www.pickuplimes.com/recipe/x",
        '<div class="ingredient-container">1 cucchiaio di burro &lt;arachidi&gt;</div>',
    ),
    (
        "https://www.taste.com.au/recipes/x",
        '<div class="ingredient-description" data-raw-ingredient="burro &lt;arachidi&gt;">'
        "burro</div>",
    ),
    ("https://sito.example/ricetta", "<ul><li>1 cucchiaio di burro</li><li>1 uovo</li></ul>"),
]


@pytest.mark.parametrize(("url", "body"), KNOWN_SITE_PAGES)
def test_page_without_recipe_ingredient_is_not_imported(url: str, body: str) -> None:
    page = _page({"recipeInstructions": ["Impastate."]}, body)
    with pytest.raises(NoRecipeError):
        extract_recipe(page, url)


@pytest.mark.parametrize(
    "ingredients",
    [
        ["1 uovo", {"@type": "HowToSupply", "name": "1 cucchiaio di burro &lt;arachidi&gt;"}],
        {"@type": "ItemList", "itemListElement": ["1 uovo"]},
        42,
    ],
)
def test_recipe_ingredient_not_as_text_is_not_imported(ingredients: object) -> None:
    page = _page({"recipeIngredient": ingredients, "recipeInstructions": ["Impastate."]})
    with pytest.raises(NoRecipeError):
        extract_recipe(page, URL)


def test_one_string_with_all_ingredients_is_one_line_per_line() -> None:
    page = _page(
        {
            "recipeIngredient": "1 uovo\n30 g di burro &lt;arachidi&gt;<br>sale",
            "recipeInstructions": ["X."],
        }
    )
    assert _ingredient_lines(page) == ["1 uovo", "30 g di burro <arachidi>", "sale"]


def test_empty_recipe_ingredient_gives_a_draft_without_lines() -> None:
    extracted = extract_recipe(
        _page({"recipeIngredient": [], "recipeInstructions": ["Cuocete."]}), URL
    )
    assert extracted.ingredients == ()
    assert [s.text for s in extracted.steps] == ["Cuocete."]


def test_every_text_of_the_draft_keeps_bracketed_words() -> None:
    page = _page(
        {
            "name": "Toast &lt;arachidi&gt;",
            "description": "Pane e <burro di arachidi> per merenda.",
            "keywords": "&lt;noci&gt;, merenda",
            "recipeCategory": "Dolci <senza uova>",
            "recipeYield": "4 <porzioni>",
            "recipeIngredient": ["1 fetta di pane &lt;con sesamo&gt;"],
            "recipeInstructions": [
                {
                    "@type": "HowToSection",
                    "name": "Crema <arachidi>",
                    "itemListElement": ["Spalmate la <crema>."],
                },
                {"@type": "HowToSection", "name": "Base", "itemListElement": ["Tostate."]},
            ],
        }
    )
    extracted = extract_recipe(page, URL)
    assert extracted.title == "Toast <arachidi>"
    assert extracted.description == "Pane e <burro di arachidi> per merenda."
    assert {"<noci>", "Dolci <senza uova>"} <= set(extracted.tags)
    assert extracted.servings == 4
    assert [line.text for line in extracted.ingredients] == ["1 fetta di pane <con sesamo>"]
    assert [(s.group, s.text) for s in extracted.steps] == [
        ("Crema <arachidi>", "Spalmate la <crema>."),
        ("Base", "Tostate."),
    ]


def test_cleaned_texts_of_the_library_never_reach_the_draft(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only raw values of the page reach the draft: no text method of the scraper is called."""
    called: list[str] = []
    real = recipe_import.scrape_html

    def spying(*args: Any, **kwargs: Any) -> Any:
        scraper = real(*args, **kwargs)
        for name in (
            "title",
            "description",
            "ingredients",
            "ingredient_groups",
            "instructions",
            "instructions_list",
            "keywords",
            "yields",
            "category",
            "cuisine",
        ):

            def spy(name: str = name) -> Any:
                called.append(name)
                raise AssertionError(name)

            monkeypatch.setattr(scraper, name, spy)
        return scraper

    monkeypatch.setattr(recipe_import, "scrape_html", spying)
    page = _page(
        {
            "name": "Biscotti",
            "keywords": "dolci",
            "recipeIngredient": ["1 uovo", "burro &lt;arachidi&gt;"],
            "recipeInstructions": ["Impastate."],
        }
    )
    extracted = extract_recipe(page, "https://ricette.giallozafferano.it/Biscotti.html")
    assert [line.text for line in extracted.ingredients] == ["1 uovo", "burro <arachidi>"]
    assert called == []
