"""Pure rules of the import from a URL (T12, ``app.domain.recipe_import``)."""

import pytest

from app.domain.ingredient_parser import TextLine, split_sections
from app.domain.recipe_import import (
    DEFAULT_PORTIONS,
    TAGS_MAX,
    UrlProblem,
    assign_sections,
    check_import_url,
    choose_times,
    clean_ingredient_text,
    clean_step_text,
    draft_ingredients_text,
    draft_steps_text,
    draft_tags,
    first_integer,
    minutes,
    normalize_source_url,
    recipe_language,
    section_name,
    servings_from_yield,
    shorten,
    visible_text,
    with_sections,
)

# --- addresses -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("https://www.giallozafferano.it/ricetta.html", None),
        ("  http://blog.example.it/a?b=1  ", None),
        ("HTTPS://Example.com", None),
        ("", UrlProblem.empty),
        ("   ", UrlProblem.empty),
        ("ftp://example.com/x", UrlProblem.scheme),
        ("javascript:alert(1)", UrlProblem.scheme),
        ("file:///etc/passwd", UrlProblem.scheme),
        ("data:text/html,<p>x</p>", UrlProblem.scheme),
        ("example.com/ricetta", UrlProblem.scheme),
        ("http://", UrlProblem.no_host),
        ("https:///path", UrlProblem.no_host),
        ("http://user:pass@example.com/", UrlProblem.credentials),
        ("http://user@example.com/", UrlProblem.credentials),
        ("http://exa mple.com/", UrlProblem.malformed),
        ("http://example.com/\nx", UrlProblem.malformed),
        ("http://example.com:99999/", UrlProblem.malformed),
        ("http://[::1/", UrlProblem.malformed),
        ("https://example.com/" + "a" * 2000, UrlProblem.too_long),
    ],
)
def test_check_import_url(text: str, problem: UrlProblem | None) -> None:
    checked = check_import_url(text)
    assert checked.problem == problem
    if problem is None:
        assert checked.url == text.strip()


def test_normalized_url_ignores_scheme_www_slash_tracking_and_order() -> None:
    expected = "sito.it/ricette/carbonara?id=4&page=2"
    for url in [
        "https://www.sito.it/ricette/carbonara/?page=2&id=4",
        "http://sito.it/ricette/carbonara?id=4&page=2&utm_source=fb&utm_medium=x",
        "https://WWW.Sito.IT:443/ricette/carbonara?fbclid=abc&id=4&page=2#commenti",
        "http://sito.it:80//ricette//carbonara/?gclid=1&id=4&page=2&mc_cid=2",
    ]:
        assert normalize_source_url(url) == expected


def test_normalized_url_keeps_what_identifies_the_page() -> None:
    assert normalize_source_url("https://sito.it/a") != normalize_source_url("https://sito.it/b")
    assert normalize_source_url("https://sito.it/a?id=1") != normalize_source_url(
        "https://sito.it/a?id=2"
    )
    assert normalize_source_url("https://sito.it:8443/a") == "sito.it:8443/a"
    assert normalize_source_url("https://blog.sito.it/a") == "blog.sito.it/a"
    assert normalize_source_url("https://sito.it/") == "sito.it"
    # The path keeps its case (paths are case sensitive on most servers).
    assert normalize_source_url("https://sito.it/Lasagne.html") == "sito.it/Lasagne.html"


@pytest.mark.parametrize("url", ["", "ftp://x.it/a", "mailto:a@b.it", "https://", "http://[::1"])
def test_normalized_url_of_non_http_is_none(url: str) -> None:
    assert normalize_source_url(url) is None


# --- servings, times, language -------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("4 porzioni", 4),
        ("Dosi per 6 persone", 6),
        ("Serves 6-8", 6),
        (8, 8),
        (4.0, 4),
        (["4", "4 porzioni"], 4),
        (["per tutti", "Serves 3"], 3),
        ("", DEFAULT_PORTIONS),
        ("qualche porzione", DEFAULT_PORTIONS),
        (None, DEFAULT_PORTIONS),
        (0, DEFAULT_PORTIONS),
        (99, 99),
        (100, DEFAULT_PORTIONS),
        (True, DEFAULT_PORTIONS),
        (2.5, DEFAULT_PORTIONS),
        ({"value": 4}, DEFAULT_PORTIONS),
    ],
)
def test_servings_from_yield(value: object, expected: int) -> None:
    assert servings_from_yield(value) == expected


def test_first_integer() -> None:
    assert first_integer("circa 12 pezzi") == 12
    assert first_integer("nessuno") is None


def test_minutes_and_times() -> None:
    assert minutes(30) == 30
    assert minutes(29.6) == 30
    assert minutes(0) is None
    assert minutes(5000) is None
    assert minutes(None) is None
    assert minutes("30") is None
    assert choose_times(10, 20, 30) == (10, 20)
    assert choose_times(None, None, 45) == (None, 45)  # only the total time → cooking
    assert choose_times(15, None, 45) == (15, None)
    assert choose_times(None, None, None) == (None, None)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("en-GB", "en"), ("EN", "en"), ("en_US", "en"), ("it-IT", "it"), ("fr", "it"), (None, "it")],
)
def test_recipe_language(value: str | None, expected: str) -> None:
    assert recipe_language(value) == expected


# --- tags -----------------------------------------------------------------------------------


def test_draft_tags_drop_noise_author_site_title_and_duplicates() -> None:
    tags = draft_tags(
        ["Lasagne alla bolognese, ricette, Primi piatti, cucina, GialloZafferano", "primi PIATTI"],
        noise=["Redazione", "GialloZafferano", "Lasagne alla bolognese"],
    )
    assert tags == ("primi piatti",)  # cleaned like every tag (lower case)


def test_draft_tags_limits() -> None:
    long_tag = "x" * 41
    assert draft_tags([long_tag, "2024", "#estate", " "]) == ("estate",)
    many = ", ".join(f"tag{i}" for i in range(30))
    assert len(draft_tags([many])) == TAGS_MAX


# --- steps ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Rosolate il trito nell'olio caldo 5 .", "Rosolate il trito nell'olio caldo."),
        (
            "Unite la carne 4 . Cuocete per 2 ore 5 .",
            "Unite la carne. Cuocete per 2 ore.",
        ),
        # Never touched: numbers that are part of the text.
        ("Cuocete per 2 ore.", "Cuocete per 2 ore."),
        ("Infornate a 180 °C per 20 minuti.", "Infornate a 180 °C per 20 minuti."),
        ("Aggiungete 2 uova.", "Aggiungete 2 uova."),
        ("Versione 2.5 della ricetta", "Versione 2.5 della ricetta"),
        # In the middle of a sentence a number cannot be told from a quantity (Lezioni §5).
        ("la cipolla 1 , il sedano 2 e la carota", "la cipolla 1 , il sedano 2 e la carota"),
        ("  Spazi\n multipli\t qui ", "Spazi multipli qui"),
    ],
)
def test_clean_step_text(text: str, expected: str) -> None:
    assert clean_step_text(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1 yellow onion ($0.32)", "1 yellow onion"),
        ("1 lb. ground beef ($4.99*)", "1 lb. ground beef"),
        ("2 cups beef broth ( $0.26 )", "2 cups beef broth"),
        ("200 g di farina (1,20 €)", "200 g di farina"),
        # Never touched: parentheses that say something about the ingredient.
        ("1 (15 oz.) can diced tomatoes", "1 (15 oz.) can diced tomatoes"),
        ("2 uova (medie)", "2 uova (medie)"),
        ("1 lime ($)", "1 lime ($)"),
    ],
)
def test_clean_ingredient_text_removes_only_prices(text: str, expected: str) -> None:
    assert clean_ingredient_text(text) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("<p>Tagliate le melanzane&nbsp;a cubetti</p>", " Tagliate le melanzane\xa0a cubetti "),
        ("Cuocete 1 min &amp; servite", "Cuocete 1 min & servite"),
        ("mandorle<br>o pinoli", "mandorle o pinoli"),
        ("bur<b>ro</b>", "burro"),
        # Never a word lost: what is not real HTML markup is text.
        ("burro <arachidi>", "burro <arachidi>"),
        ("&lt;b&gt;grassetto&lt;/b&gt;", "<b>grassetto</b>"),
    ],
)
def test_visible_text_removes_only_real_markup(raw: str, expected: str) -> None:
    assert visible_text(raw) == expected


def test_visible_text_of_a_value_without_markup_is_unchanged() -> None:
    assert visible_text("<b>x</b>", markup=False) == "<b>x</b>"


# --- sections -----------------------------------------------------------------------------------


def test_section_name() -> None:
    assert section_name("  Per il ragù:  ") == "Per il ragù"
    assert section_name("Ingredienti") == ""
    assert section_name("INGREDIENTS") == ""
    assert section_name("Ingredienti per 4 persone") == ""
    assert section_name(None) == ""
    assert len(section_name("a" * 300)) == 100


def test_assign_sections_accepts_only_coherent_headings() -> None:
    headings = ["Per il ragù", "Per il ragù:", "Besciamella", "Besciamella"]
    assert assign_sections(headings, 4) == (
        "Per il ragù",
        "Per il ragù",
        "Besciamella",
        "Besciamella",
    )
    # Lines without a section first, then sections: accepted.
    assert assign_sections(["Ingredienti", None, "A", "B"], 4) == ("", "", "A", "B")
    # Count different from the extracted lines.
    assert assign_sections(headings, 5) is None
    # Fewer than 2 named sections.
    assert assign_sections(["A", "A", "A"], 3) is None
    assert assign_sections(["Ingredienti", "Ingredienti"], 2) is None
    # A line without a section after one with a section.
    assert assign_sections(["A", "B", None], 3) is None
    assert assign_sections(["A", "Ingredienti", "B"], 3) is None
    assert assign_sections([], 0) is None


def test_with_sections() -> None:
    assert with_sections(["a", "b"], None) == [TextLine("", "a"), TextLine("", "b")]
    assert with_sections(["a"], ("X",)) == [TextLine("X", "a")]


# --- draft text: the editor round trip keeps every line ------------------------------------


def test_draft_text_never_turns_an_ingredient_into_a_heading() -> None:
    lines = [
        TextLine("Per la salsa", "Arachidi:"),
        TextLine("Per la salsa", "Salsa:"),
        TextLine("Per la salsa", "Per il ripieno:"),
        TextLine("Per la salsa", "## Besciamella"),
        TextLine("Per la salsa", "\\Tahina"),
        TextLine("", "Arachidi\ntostate"),
    ]
    text = draft_ingredients_text(lines)
    back = split_sections(text, "ingredients")
    assert [line.text for line in back] == [
        "Arachidi:",
        "Salsa:",
        "Per il ripieno:",
        "## Besciamella",
        "\\Tahina",
        "Arachidi tostate",
    ]
    assert [line.group for line in back] == ["Per la salsa"] * 5 + [""]


def test_draft_text_keeps_every_line_whole() -> None:
    long_line = "1 " + "farina " * 200
    text = draft_ingredients_text([TextLine("", long_line)])
    assert split_sections(text, "ingredients")[0].text == long_line.strip()


def test_draft_steps_text_round_trip() -> None:
    lines = [TextLine("Ragù", "Tritate:"), TextLine("Ragù", "Cuocete."), TextLine("", "Servite.")]
    back = split_sections(draft_steps_text(lines), "steps")
    assert [(line.group, line.text) for line in back] == [
        ("Ragù", "Tritate:"),
        ("Ragù", "Cuocete."),
        ("", "Servite."),
    ]


def test_shorten() -> None:
    assert shorten(" breve ", 10) == "breve"
    assert shorten("a" * 20, 10) == "a" * 9 + "…"
