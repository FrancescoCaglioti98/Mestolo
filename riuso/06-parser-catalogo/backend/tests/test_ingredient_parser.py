"""Ingredient parser and section headers (T11, PIANO.md \u00a74.2, Lezioni \u00a76.1).

Every hard case of Lezioni \u00a76.1 has a test with a recognizable name. The
accuracy on the large fixture is measured in ``test_ingredient_parser_fixture.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.domain import ingredient_parser as parser_module
from app.domain.catalog import Catalog, normalize
from app.domain.ingredient_parser import (
    DESCRIPTOR_PHRASES,
    NOTE_WORD_PHRASES,
    LineParse,
    TextLine,
    UnmappedReason,
    clean_text,
    name_key,
    parse_ingredients,
    parse_line,
    section_header,
    sections_to_text,
    split_sections,
)
from app.services.catalog import get_catalog


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return get_catalog()


def parse(text: str, aliases: dict[str, str] | None = None) -> LineParse:
    return parse_line(text, get_catalog(), aliases=aliases)


def mapped(text: str) -> str | None:
    return parse(text).line.ingredient_id


# --- hard cases of Lezioni \u00a76.1 -------------------------------------------------------


def test_noce_di_burro_is_butter_not_walnuts() -> None:
    result = parse("1 noce di burro")
    assert result.line.ingredient_id == "butter"
    assert result.line.note == "1 noce"
    assert mapped("una noce di burro") == "butter"
    assert mapped("una noce di margarina") == "margarine"


def test_noce_alone_or_before_other_words_is_never_a_unit() -> None:
    assert mapped("noce moscata q.b.") == "nutmeg"
    assert mapped("100 g di noci") == "walnuts"
    assert mapped("noce di cocco grattugiata") == "coconut"
    assert mapped("2 noci di capesante") == "scallops"


def test_burro_di_arachidi_is_peanut_butter_never_butter() -> None:
    for text in ("burro di arachidi", "burro d'arachidi", "2 cucchiai di burro di arachidi"):
        assert mapped(text) == "peanut_butter", text
    # Split apart, the line names two ingredients: never butter.
    assert mapped("burro e arachidi") is None
    assert mapped("burro (di arachidi)") is None
    assert mapped("burro d arachidi") is None


def test_latte_di_mandorla_is_almond_milk_never_milk() -> None:
    assert mapped("200 ml di latte di mandorla") == "almond_milk"
    assert mapped("latte di avena") == "oat_milk"
    assert mapped("latte di cocco") == "coconut_milk"
    assert mapped("latte di nocciola") == "hazelnut_milk"  # entry added by P04 (D29 (a))
    assert mapped("latte di anacardi") is None  # no entry: two catalog terms, never milk


def test_unknown_word_before_or_after_a_connector_is_not_mapped() -> None:
    for text in ("pane ai cereali", "brodo di pollo", "farina di grillo", "tomato bread"):
        assert mapped(text) is None, text
    # "pane al latte" has its own entry since P04 (D29 (a)): never bread, never milk.
    assert mapped("pane al latte") == "milk_bread"


def test_oils_with_a_catalog_entry_are_mapped_to_that_entry() -> None:
    assert mapped("olio di arachidi") == "peanut_oil"
    assert mapped("peanut oil") == "peanut_oil"
    assert mapped("olio di semi") == "seed_oil"


def test_generic_olio_is_not_mapped_decision_d15() -> None:
    for text in ("olio", "olio q.b.", "2 cucchiai di olio", "un filo d'olio", "olio per friggere"):
        assert mapped(text) is None, text
    assert mapped("olio extravergine d'oliva q.b.") == "olive_oil"
    assert mapped("un filo d'olio extravergine d'oliva") == "olive_oil"


def test_pesce_is_never_singularized_to_pesca() -> None:
    assert mapped("pesce") is None
    assert mapped("400 g di pesce") is None
    assert mapped("2 pesche") == "peach"


def test_chili_is_a_kilo_only_before_di() -> None:
    result = parse("1 chili pepper")
    assert (result.line.ingredient_id, result.line.quantity, result.line.unit) == (
        "chili_pepper",
        1.0,
        "piece",
    )
    result = parse("1 chili di patate")
    assert (result.line.ingredient_id, result.line.quantity, result.line.unit) == (
        "potato",
        1000.0,
        "g",
    )


def test_chilo_di_patate_and_farina_00() -> None:
    assert parse("1 chilo di patate").line.quantity == 1000
    result = parse("200 g di farina 00")
    assert (result.line.ingredient_id, result.line.quantity, result.line.unit) == (
        "flour",
        200.0,
        "g",
    )


def test_parmigiano_reggiano_dop_is_mapped() -> None:
    assert mapped("Parmigiano Reggiano DOP") == "parmigiano_reggiano"
    assert mapped("Grana Padano DOP grattugiato") == "grana_padano"
    assert mapped("Pecorino Romano DOP") == "pecorino"


def test_brodo_vegetale_is_broth_not_stock_cube() -> None:
    result = parse("350 g Brodo vegetale")
    assert result.line.ingredient_id == "vegetable_broth"
    assert mapped("1 dado vegetale") == "vegetable_stock_cube"


def test_brodo_alone_and_meat_broth_stay_unmapped() -> None:
    for text in ("brodo", "1 l di brodo", "brodo di carne", "brodo di pollo", "1 dado"):
        assert mapped(text) is None, text


def test_sale_pepe_on_one_line_is_not_mapped() -> None:
    for text in ("sale, pepe", "sale e pepe q.b.", "sale; pepe", "pepe nero e sale grosso"):
        result = parse(text)
        assert result.line.ingredient_id is None, text
        assert {"salt", "black_pepper"} <= set(result.mentioned), text
    assert mapped("Salt and pepper to taste") is None
    assert mapped("salt and black pepper") is None


def test_another_ingredient_in_the_notes_blocks_the_mapping() -> None:
    result = parse("30 g di mandorle (o pinoli)")
    assert result.line.ingredient_id is None
    assert result.unmapped_reason is UnmappedReason.other_ingredient
    assert mapped("spaghetti (o linguine)") is None
    assert mapped("lievito di birra sciolto nel latte") is None


def test_same_ingredient_in_the_notes_is_fine() -> None:
    assert mapped("uova (2 tuorli e 1 albume)") == "egg"


def test_harmless_prudent_misses_of_the_prototype() -> None:
    """Entries added by T05 for lines the prototype left unmapped."""
    assert mapped("mozzarella di bufala") == "buffalo_mozzarella"
    assert mapped("cipolla di Tropea") == "red_onion"
    assert mapped("zucchero di canna") == "brown_sugar"
    assert mapped("vino bianco frizzante") == "white_wine"
    assert mapped("latte di cocco") == "coconut_milk"
    # Still unmapped on purpose: T15 maps them with one tap.
    assert mapped("pomodori san marzano") is None
    assert mapped("curry") is None


def test_fuzzy_maps_only_obvious_typos() -> None:
    assert mapped("mozarella") == "mozzarella"
    assert mapped("200 g di spagetti") == "spaghetti"
    assert mapped("zuchine") == "zucchini"


def test_fuzzy_never_adds_a_letter() -> None:
    # "pepperoni" (pork and beef salami) is not "peperoni" (bell peppers).
    for text in ("pepperoni", "100 g pepperoni", "pepperoncini", "parmiggiano", "mozzzarella"):
        assert mapped(text) is None, text


def test_fuzzy_runs_only_on_a_single_word_name() -> None:
    # One word of a multi-word name may be a real word for another food
    # ("pesce noci" is not "pesche noci", "cola" is a drink).
    for text in ("pesce sciroppate", "cola di pesce", "fiori di zuca", "carne di polo"):
        assert mapped(text) is None, text


def test_never_fuzzy_words_are_not_corrected() -> None:
    from app.domain.ingredient_parser import NEVER_FUZZY

    for word in NEVER_FUZZY:
        assert mapped(word) is None, word


def test_fuzzy_never_changes_a_vowel_or_an_ending() -> None:
    # Meatballs are not baby octopus; cannelloni (egg pasta) are not cannellini beans.
    for text in ("polpette", "polpettine", "cannelloni", "ricottine", "patatine", "cipolline"):
        assert mapped(text) is None, text


def test_fuzzy_never_runs_when_a_catalog_term_is_in_the_line() -> None:
    # "reggiano" is a catalog term: no fuzzy on "parmiggiano".
    assert mapped("parmiggiano reggiano") is None
    assert mapped("mozarella di bufala") is None
    # "burro" is a term: "burro d'arachide" must not become butter by fuzzy matching.
    assert mapped("burro d'arachide") is None


def test_fuzzy_needs_at_least_seven_characters() -> None:
    assert mapped("ricota") is None  # "ricotta" with a missing t, but only 6 characters
    assert mapped("penne") == "penne"


# --- cases flagged by T05 for T11 (docs/STATO.md) ---------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "olive ascolane",
        "pesche dolci",
        "curry rosso",
        "curry verde",
        "salame di cioccolato",
        "pepe rosa",
        "pepe misto",
        "verdure grigliate",
        "sottaceti misti",
        "formaggi misti",
        "spezie miste",
        "manzo brasato",
        "carne brasata",
        "pollo impanato",
        "cotolette panate",
        "maiale arrosto",
        "salmone marinato",
    ],
)
def test_an_adjective_that_changes_the_product_leaves_the_line_unmapped(text: str) -> None:
    assert mapped(text) is None
    assert mapped(f"200 g di {text}") is None


@pytest.mark.parametrize(
    "text",
    [
        "pasta fresca",  # usually egg pasta
        "pasta nera",  # squid ink
        "lasagne verdi",
        "salame cotto",
        "smoked ham",
        "panna montata",
        "whipped cream",
        "pepe in grani",
        "panna da cucina",
        "brasato di manzo",
        "salame milano",
        "salame napoli",
        "roast beef",
        "cured ham",
        "bologna sausage",
        "pie crust",
        "pane a fette",  # sliced bread (pancarrè) has milk and soy
        "frozen yogurt",
    ],
)
def test_terms_removed_from_the_catalog_are_not_rebuilt_by_the_parser(text: str) -> None:
    assert mapped(text) is None


def test_every_apostrophe_variant_and_invisible_character_is_handled() -> None:
    variants = [
        "burro d\u2019arachidi",
        "burro d\u2018arachidi",
        "burro d\u201barachidi",
        "burro d\u02bcarachidi",
        "burro d\u2032arachidi",
        "burro d\u00b4arachidi",
        "burro d`arachidi",
        "burro d\uff07arachidi",
        "burro d\u200b'arachidi",
        "bur\u00adro d'ara\u200cchidi",
        "\ufeffburro d'arachidi",
    ]
    for text in variants:
        assert mapped(text) == "peanut_butter", ascii(text)
        assert parse(text).name == "burro d'arachidi", ascii(text)


def test_normalize_unifies_apostrophes_before_splitting_words() -> None:
    assert normalize("d\u00b4arachidi") == "d'arachidi"  # was "d arachidi"
    assert normalize("d\u02bcarachidi") == "d'arachidi"
    assert normalize("bur\u200bro") == "burro"
    assert normalize("sale\u00a0grosso") == "sale grosso"


# --- descriptors: the list must never contain an ingredient ----------------------------


def test_no_descriptor_contains_a_catalog_term(catalog: Catalog) -> None:
    for phrase in DESCRIPTOR_PHRASES | NOTE_WORD_PHRASES:
        text = " ".join(phrase)
        result = parse_line(text, catalog)
        assert result.mentioned == (), f"descriptor {text!r} contains {result.mentioned}"


def test_colours_fresh_dried_smoked_and_cooking_words_are_not_descriptors() -> None:
    forbidden = {
        "rosso",
        "rossa",
        "rosa",
        "nero",
        "nera",
        "verde",
        "bianco",
        "fresco",
        "fresca",
        "freschi",
        "fresh",
        "secco",
        "dried",
        "affumicato",
        "smoked",
        "cotto",
        "brasato",
        "arrosto",
        "marinato",
        "impanato",
        "montata",
        "dolce",
        "piccante",
        "affettato",
        "surgelato",
        "frozen",
        "ground",
        "lessato",
        "lessate",
        "bollito",
        "boiled",
        "fritto",
        "fried",
        "salsa",
        "sauce",
        "vegetale",
        "vegan",
        "free",
    }
    words = {word for phrase in DESCRIPTOR_PHRASES | NOTE_WORD_PHRASES for word in phrase}
    assert words.isdisjoint(forbidden), words & forbidden


# --- consistency with the catalog --------------------------------------------------------

#: Catalog terms that the parser does not map on purpose (documented prudence).
UNMAPPED_ON_PURPOSE = {
    # "4 cloves" / "cloves q.b.": could be garlic cloves, the ingredient word is missing.
    ("cloves", "cloves"),
    ("2 cloves", "cloves"),
    ("cloves q.b.", "cloves"),
    # "gram" is also a unit: flour or chickpea flour, ambiguous.
    ("2 gram flour", "chickpea_flour"),
}


def test_every_catalog_term_maps_to_its_own_entry(catalog: Catalog) -> None:
    problems = []
    for ingredient in catalog:
        for term in ingredient.terms():
            for text in (term, f"100 g di {term}", f"2 {term}", f"{term} q.b."):
                got = parse_line(text, catalog).line.ingredient_id
                if got != ingredient.id and (text, ingredient.id) not in UNMAPPED_ON_PURPOSE:
                    problems.append(f"{text!r} -> {got!r}, expected {ingredient.id!r}")
                if (text, ingredient.id) in UNMAPPED_ON_PURPOSE:
                    assert got is None, text
    assert problems == [], "\n".join(problems)


def test_terms_that_start_with_a_unit_word_keep_their_entry() -> None:
    assert mapped("1 bustina di lievito") == "baking_powder"
    assert mapped("1 cubetto di lievito di birra") == "yeast"
    result = parse("2 fette di salmone affumicato")
    assert (result.line.ingredient_id, result.line.unit) == ("smoked_salmon", "piece")
    assert parse("1 bustina di lievito").line.unit == "pack"


# --- quantities and units --------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "quantity", "unit", "note"),
    [
        ("200 g di farina", 200, "g", ""),
        ("1,5 kg di patate", 1500, "g", ""),
        ("1.5 kg potatoes", 1500, "g", ""),
        ("1.000 g di farina", 1000, "g", ""),
        ("2 etti di prosciutto cotto", 200, "g", ""),
        ("3 dl di latte", 300, "ml", ""),
        ("2 cl di rum", 20, "ml", ""),
        ("1/2 l di latte", 500, "ml", ""),
        ("1 1/2 cups milk", 360, "ml", ""),
        ("1½ tazze di latte", 360, "ml", ""),
        ("¾ cup sugar", 180, "ml", ""),
        ("2-3 patate", 3, "piece", "2-3"),
        ("2 \u2013 3 patate", 3, "piece", "2-3"),
        ("1 or 2 lemons", 2, "piece", "1-2"),
        ("un paio di uova", 2, "piece", ""),
        ("mezza dozzina di uova", 6, "piece", ""),
        ("mezzo limone", 0.5, "piece", ""),
        ("gr 200 farina", 200, "g", ""),
        ("Farina 00: 200 g", 200, "g", ""),
        ("Zucchero 100 g", 100, "g", ""),
        ("Uova 2", 2, "piece", ""),
        ("Burro - 50 g", 50, "g", ""),
        ("1 (400g) can tomatoes", 400, "g", ""),
        ("2 (14 oz) cans diced tomatoes", 793.8, "g", ""),
        ("1 lattina di pomodori pelati (400 g)", 400, "g", ""),
        ("1 cucchiaio raso di zucchero", 1, "tbsp", ""),
        ("1 cucchiaino da caffè di sale", 1, "tsp", ""),
        ("2 fl oz rum", 59.14, "ml", ""),
        ("un pizzico di sale", 1, "pinch", ""),
        ("spicchio d'aglio", 1, "clove", ""),
        ("1/4 di cucchiaino di sale", 0.25, "tsp", ""),
        ("1/2 di litro di latte", 500, "ml", ""),
        ("pizzico di noce moscata", 1, "pinch", ""),
    ],
)
def test_quantities_and_units(text: str, quantity: float, unit: str, note: str) -> None:
    line = parse(text).line
    assert line.quantity == pytest.approx(quantity)
    assert line.unit == unit
    assert line.note == note


def test_a_weight_in_parentheses_after_several_pieces_is_only_a_note() -> None:
    line = parse("3 uova (circa 150 g)").line
    assert (line.quantity, line.unit, line.note) == (3.0, "piece", "circa 150 g")


def test_farina_tipo_and_00_are_never_quantities() -> None:
    for text in ("Farina tipo 2", "Farina 00", "farina 0", "farina tipo 1"):
        line = parse(text).line
        assert line.quantity is None, text
        assert line.ingredient_id in {"flour", "wholemeal_flour"}, text


@pytest.mark.parametrize(
    "text", ["sale q.b.", "sale qb", "Sale Q.B.", "sale quanto basta", "salt to taste"]
)
def test_qb_means_no_quantity_and_a_note(text: str) -> None:
    line = parse(text).line
    assert (line.ingredient_id, line.quantity, line.unit, line.note) == (
        "salt",
        None,
        None,
        "q.b.",
    )


def test_qb_keeps_a_written_quantity() -> None:
    line = parse("1 pizzico di sale q.b.").line
    assert (line.quantity, line.unit, line.note) == (1.0, "pinch", "q.b.")


@pytest.mark.parametrize(
    "text",
    [
        "pinoli (facoltativi)",
        "pinoli facoltativi",
        "Pinoli - facoltativo",
        "pinoli (opzionale)",
        "pine nuts (optional)",
        "pine nuts, if desired",
    ],
)
def test_optional_markers(text: str) -> None:
    line = parse(text).line
    assert line.optional is True
    assert line.ingredient_id == "pine_nuts"


def test_an_optional_line_is_still_mapped_and_checked() -> None:
    # An optional allergen must stay visible to the restrictions engine.
    line = parse("30 g di arachidi tostate (facoltative)").line
    assert (line.ingredient_id, line.optional) == ("peanuts", True)


def test_vague_measures_have_no_quantity() -> None:
    for text, ingredient_id in [
        ("un filo d'olio extravergine d'oliva", "olive_oil"),
        ("una manciata di rucola", "rocket"),
        ("qualche foglia di basilico", "basil"),
        ("un po' di sale", "salt"),
    ]:
        line = parse(text).line
        assert (line.ingredient_id, line.quantity, line.unit) == (ingredient_id, None, None)


def test_raw_text_is_kept_as_written() -> None:
    assert parse("  200 g di Farina 00 (setacciata)  ").line.raw_text == (
        "200 g di Farina 00 (setacciata)"
    )


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=80))
def test_parse_line_never_crashes(text: str) -> None:
    result = parse_line(text, get_catalog())
    assert result.line.raw_text == text.strip()
    if result.line.ingredient_id is not None:
        assert result.line.ingredient_id in get_catalog()


# --- adversarial properties --------------------------------------------------------------

_ALL_TERMS = sorted({t for ingredient in get_catalog() for t in ingredient.terms()})
_CATALOG_WORDS = {w for t in _ALL_TERMS for w in normalize(t).replace("'", "' ").split()}
_DESCRIPTOR_WORDS = {w for phrase in DESCRIPTOR_PHRASES for w in phrase}
# Words the parser reads as quantities, units or markers: not "unknown" words.
_QUANTITY_WORDS = {
    *parser_module._NUMBER_WORDS,
    *parser_module._UNITS,
    *parser_module._VAGUE_WORDS,
    *parser_module._VAGUE_ALONE,
    *parser_module._KNOB_WORDS,
    *parser_module._CONNECTORS,
    "qb",
    "circa",
    "about",
}
_unknown_words = st.text(alphabet="abcdefghilmnoprstuvz", min_size=3, max_size=10).filter(
    lambda w: (
        w not in _CATALOG_WORDS | _DESCRIPTOR_WORDS | _QUANTITY_WORDS
        and not parser_module._QB_RE.search(w)
        and not parser_module._OPTIONAL_RE.search(w)
    )
)


def _is_term(text: str) -> bool:
    return get_catalog().lookup(text) is not None


@settings(max_examples=300, deadline=None)
@given(st.sampled_from(_ALL_TERMS), _unknown_words)
def test_an_unknown_word_before_or_after_a_term_is_never_mapped(term: str, word: str) -> None:
    for text in (f"{word} {term}", f"{term} {word}", f"{term} di {word}", f"{term} con {word}"):
        assume(not _is_term(text))
        result = parse_line(text, get_catalog())
        assert result.line.ingredient_id is None, text


@settings(max_examples=300, deadline=None)
@given(st.sampled_from(_ALL_TERMS), st.sampled_from(_ALL_TERMS))
def test_two_different_ingredients_on_one_line_are_never_mapped(first: str, second: str) -> None:
    catalog = get_catalog()
    first_id, second_id = catalog.lookup(first), catalog.lookup(second)
    assert first_id is not None and second_id is not None
    assume(first_id.id != second_id.id)
    for text in (f"{first}, {second}", f"{first} e {second}", f"{first} ({second})"):
        assume(not _is_term(text.replace(",", "")))
        result = parse_line(text, catalog)
        assert result.line.ingredient_id is None, text


# --- aliases (hook for T15) ----------------------------------------------------------------


def test_alias_maps_the_exact_name() -> None:
    aliases = {name_key("Pomodori San Marzano"): "tomato"}
    result = parse("400 g di pomodori San Marzano", aliases)
    assert result.line.ingredient_id == "tomato"
    assert result.mapping_source == "alias"
    assert result.name == "pomodori san marzano"
    # Same name on another recipe line: already mapped.
    assert parse("pomodori san marzano q.b.", aliases).line.ingredient_id == "tomato"


def test_alias_never_matches_a_substring() -> None:
    aliases = {"pomodori san marzano": "tomato"}
    assert parse("pomodori san marzano e basilico", aliases).line.ingredient_id is None
    assert parse("san marzano", aliases).line.ingredient_id is None


def test_alias_still_obeys_the_ambiguity_rule_on_the_notes() -> None:
    aliases = {"pomodori san marzano": "tomato"}
    result = parse("pomodori san marzano (o pelati con basilico)", aliases)
    assert result.line.ingredient_id is None
    assert result.unmapped_reason is UnmappedReason.other_ingredient


def test_alias_comes_before_the_catalog() -> None:
    aliases = {"pane": "sandwich_bread"}
    result = parse("4 fette di pane", aliases)
    assert (result.line.ingredient_id, result.mapping_source) == ("sandwich_bread", "alias")


def test_alias_to_an_id_not_in_the_catalog_is_not_a_mapping() -> None:
    result = parse("pomodori san marzano", {"pomodori san marzano": "deleted_custom_42"})
    assert result.line.ingredient_id is None
    assert result.unmapped_reason is UnmappedReason.alias_unknown_target


def test_name_key_is_the_alias_key_of_parse_line() -> None:
    for text, key in [
        ("  Pomodori   SAN Marzano ", "pomodori san marzano"),
        ("burro d' arachidi", "burro d'arachidi"),
        ("Burro D\u2019Arachidi", "burro d'arachidi"),
    ]:
        assert name_key(text) == key
    assert parse("200 g di Pomodori San Marzano (maturi), tagliati").name == (
        "pomodori san marzano"
    )
    assert parse("sale q.b.").name == "sale"
    assert parse("pinoli (facoltativi)").name == "pinoli"


# --- section headers (PIANO \u00a74.2) ----------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Per la pasta:", "Per la pasta"),
        ("Per il ragù:", "Per il ragù"),
        ("per la besciamella :", "per la besciamella"),
        ("For the sauce:", "For the sauce"),
        ("## Besciamella", "Besciamella"),
        ("##   Ragù alla bolognese  ", "Ragù alla bolognese"),
        ("## Arachidi", "Arachidi"),  # "## " is always a header
        ("##", ""),
        ("Impasto:", "Impasto"),
        ("RIPIENO:", "RIPIENO"),
        ("Salsa:", "Salsa"),
        ("Garnish:", "Garnish"),
        # Ingredient lines, never headers:
        ("Arachidi:", None),
        ("Arachidi tostate:", None),
        ("Arachidi e nocciole:", None),
        ("Tahina:", None),
        ("Salsa di soia:", None),
        ("Crema di pistacchio:", None),
        ("Farina 00: 200 g", None),
        ("200 g di farina:", None),
        ("##Besciamella", None),
        ("\\Per la pasta:", None),
        ("Per " + "x" * 60 + ":", None),  # longer than 60 characters
        ("Per la pasta", None),
    ],
)
def test_ingredient_section_headers(line: str, expected: str | None) -> None:
    assert section_header(line, "ingredients") == expected


def test_arachidi_colon_stays_an_ingredient_line_and_is_checked() -> None:
    parsed = parse_ingredients("Per il condimento:\nArachidi:\nArachidi tostate:", get_catalog())
    assert [(p.line.group, p.line.ingredient_id) for p in parsed] == [
        ("Per il condimento", "peanuts"),
        ("Per il condimento", "peanuts"),
    ]
    unmapped = parse_ingredients("Arachidi e nocciole:", get_catalog())
    assert len(unmapped) == 1 and unmapped[0].line.ingredient_id is None


def test_step_headers_only_need_a_colon() -> None:
    assert section_header("Besciamella:", "steps") == "Besciamella"
    assert section_header("Preparate il ragù:", "steps") == "Preparate il ragù"
    assert section_header("## Composizione", "steps") == "Composizione"
    assert section_header("1. Mescolate:", "steps") is None
    assert section_header("Mescolate bene la farina con le uova.", "steps") is None


def test_split_sections_groups_lines() -> None:
    text = "Per la pasta:\n300 g di farina\n\n3 uova\n## Besciamella\n50 g di burro\n##\nsale q.b."
    assert split_sections(text, "ingredients") == (
        TextLine("Per la pasta", "300 g di farina"),
        TextLine("Per la pasta", "3 uova"),
        TextLine("Besciamella", "50 g di burro"),
        TextLine("", "sale q.b."),
    )


def test_sections_round_trip_example() -> None:
    lines = (
        TextLine("", "sale q.b."),
        TextLine("Per la pasta", "300 g di farina"),
        TextLine("Per la pasta", "Salsa:"),  # an ingredient line that looks like a header
        TextLine("Besciamella", "\\strano"),
        TextLine("", "pepe"),
    )
    text = sections_to_text(lines, "ingredients")
    assert text.splitlines() == [
        "sale q.b.",
        "## Per la pasta",
        "300 g di farina",
        "\\Salsa:",
        "## Besciamella",
        "\\\\strano",
        "##",
        "pepe",
    ]
    assert split_sections(text, "ingredients") == lines


_LINE_TEXT = st.text(
    alphabet=st.characters(
        codec="utf-8",
        exclude_characters="\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029",
    ),
    max_size=40,
).map(str.strip)
_GROUP = st.one_of(
    st.just(""), st.sampled_from(["Per la pasta", "Besciamella", "Salsa"]), _LINE_TEXT
)


@settings(max_examples=300, deadline=None)
@given(
    st.lists(st.tuples(_GROUP, _LINE_TEXT.filter(bool)), max_size=12),
    st.sampled_from(["ingredients", "steps"]),
)
def test_sections_round_trip_text_structure_text(items: list[tuple[str, str]], kind: str) -> None:
    lines = tuple(TextLine(" ".join(group.split()), text) for group, text in items)
    text = sections_to_text(lines, kind)  # type: ignore[arg-type]
    assert split_sections(text, kind) == lines  # type: ignore[arg-type]
    # And text → structure → text → structure is stable.
    again = sections_to_text(split_sections(text, kind), kind)  # type: ignore[arg-type]
    assert again == text


def test_clean_text_handles_fractions_dashes_and_spaces() -> None:
    assert clean_text("1½\u00a0tazze") == "1 1/2 tazze"
    assert clean_text("2\u20133 patate") == "2-3 patate"
    assert clean_text("1\u20442 l") == "1/2 l"


@pytest.mark.parametrize(
    "text",
    [
        "latte (di soia)",
        "200 ml di latte (di riso)",
        "latte, di avena",
        "panna (vegetale)",
        "200 ml di panna, vegetale",
        "yogurt (vegano)",
        "burro (plant-based)",
        "pasta (senza glutine)",
        "500 g di pasta, gluten free",
        "biscotti (al cioccolato)",
        "pane (con noci)",
        "yogurt (soia)",
        "maionese (senza uova)",
    ],
)
def test_a_note_that_changes_the_product_leaves_the_line_unmapped(text: str) -> None:
    result = parse(text)
    assert result.line.ingredient_id is None
    assert result.unmapped_reason in {
        UnmappedReason.note_changes_product,
        UnmappedReason.other_ingredient,
    }


def test_preparation_notes_do_not_block_the_mapping() -> None:
    for text, ingredient_id in [
        ("2 cipolle, tritate finemente", "onion"),
        ("patate (con la buccia)", "potato"),
        ("100 g di burro (morbido)", "butter"),
        ("3 uova, a temperatura ambiente", "egg"),
        ("1 limone (succo e scorza)", "lemon"),
    ]:
        assert mapped(text) == ingredient_id, text


# --- notes: alternatives, additions and unknown words (verify 1 of T11) -----------------


@pytest.mark.parametrize(
    "text",
    [
        "olio extravergine d'oliva (o di semi)",
        "olio extravergine d'oliva, o di semi",
        "cioccolato fondente (o gianduia)",
        "farina (oppure farina di grillo)",
        "flour, or cricket flour",
        "salsiccia (o w\u00fcrstel)",
        "zucchero (o dolcificante)",
        "yogurt (o kefir)",
        "pane, o grissini",
        "pangrattato (o crackers sbriciolati)",
        "2 cups milk, or almond milk",
        "farina 00 (o integrale)",
        "burro (e un po' d'olio)",
        "latte (anche di capra)",
        "panna, e qualcosa",
        "butter (and shortening)",
        "riso (carnaroli o arborio)",
        "burro / strutto",
    ],
)
def test_an_alternative_or_addition_in_the_note_leaves_the_line_unmapped(text: str) -> None:
    result = parse(text)
    assert result.line.ingredient_id is None, text
    assert result.unmapped_reason in {
        UnmappedReason.note_changes_product,
        UnmappedReason.other_ingredient,
        UnmappedReason.extra_words,
        UnmappedReason.ambiguous,
    }


@pytest.mark.parametrize(
    "text", ["pomodoro (salsa)", "pomodori, passata", "latte (crudo)", "pollo, ruspante"]
)
def test_an_unknown_word_in_the_note_leaves_the_line_unmapped(text: str) -> None:
    assert mapped(text) is None


@pytest.mark.parametrize(
    ("text", "ingredient_id"),
    [
        ("mozzarella (o fiordilatte)", "mozzarella"),
        ("uova (2 tuorli e 1 albume)", "egg"),
        ("3 uova (circa 150 g)", "egg"),
        ("burro (50g)", "butter"),
        ("1 limone, solo la scorza", "lemon"),
        ("200 g di burro, fuso e intiepidito", "butter"),
        ("2 cups flour, plus more for dusting", "flour"),
        ("2 carrots, peeled and cut into 1-inch pieces", "carrot"),
        ("1/2 cup sugar, divided", "sugar"),
        ("latte (intero o parzialmente scremato)", "milk"),
        ("farina, pi\u00f9 altra per il piano di lavoro", "flour"),
    ],
)
def test_a_note_with_only_harmless_words_or_the_same_entry_keeps_the_mapping(
    text: str, ingredient_id: str
) -> None:
    assert mapped(text) == ingredient_id


def test_an_alias_line_with_an_alternative_in_the_note_is_not_mapped() -> None:
    aliases = {"pomodori san marzano": "tomato"}
    assert parse("pomodori san marzano (o datterini)", aliases).line.ingredient_id is None
    assert parse("pomodori san marzano, o pelati", aliases).line.ingredient_id is None


_SINGLE_TERMS = [t for t in _ALL_TERMS if get_catalog().lookup(t) is not None]
_HARMLESS_NOTE_WORDS = {w for phrase in NOTE_WORD_PHRASES for w in phrase} | set(
    parser_module._NOTE_GRAMMAR_WORDS
)
_unknown_note_words = _unknown_words.filter(lambda w: w not in _HARMLESS_NOTE_WORDS)


@settings(max_examples=300, deadline=None)
@given(
    st.sampled_from(_SINGLE_TERMS),
    _unknown_note_words,
    st.sampled_from(
        [
            "({w})",
            "(o {w})",
            "(oppure {w})",
            "(e {w})",
            ", o {w}",
            ", or {w}",
            ", and {w}",
            ", {w}",
            "(di {w})",
            "(con {w})",
        ]
    ),
)
def test_an_unknown_word_in_any_note_is_never_mapped(term: str, word: str, note: str) -> None:
    text = f"{term} {note.format(w=word)}"
    result = parse_line(text, get_catalog())
    assert result.line.ingredient_id is None, text


# --- fuzzy: guard tests (verify 2 of T11) ------------------------------------------------

_REVIEWED_FUZZY = Path(__file__).parent / "fixtures" / "fuzzy_forms_reviewed.txt"


def _reviewed_fuzzy_forms() -> dict[str, str]:
    rows = {}
    for line in _REVIEWED_FUZZY.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            form, ingredient_id = line.split()
            rows[form] = ingredient_id
    return rows


def test_every_fuzzy_form_was_reviewed(catalog: Catalog) -> None:
    """Every form fuzzy can map was checked by hand: not a real word for another food."""
    reviewed = _reviewed_fuzzy_forms()
    reachable = {
        form: next(iter(ids))
        for form, ids in parser_module._index(catalog).fuzzy_forms.items()
        if len(ids) == 1
    }
    new = {form: i for form, i in reachable.items() if reviewed.get(form) != i}
    assert new == {}, (
        "fuzzy forms not reviewed yet (a real word for another food? add it to "
        f"NEVER_FUZZY; otherwise add it to {_REVIEWED_FUZZY.name}): {new}"
    )
    for form, ingredient_id in reachable.items():
        assert parse_line(form, catalog).line.ingredient_id == ingredient_id, form


#: Real foods and dishes, correctly spelled, in Italian and English. Those that are
#: not a catalog term must never be mapped (fuzzy must not "correct" a real word).
_REAL_FOOD_TEXT = """
pepperoni salami salame capicola capocollo coppa prosciutto mortadella bresaola
soppressata sopressata nduja speck guanciale lardo cotechino zampone salsiccia
salsicce wurstel frankfurter chorizo pastrami pancetta bacon ham porchetta
polpette polpettine polpettone arancini crocchette supplì cannelloni cannoli
cannolicchi cantucci biscotti amaretti savoiardi panettone pandoro colomba
tiramisu gelato sorbetto granita cassata sfogliatelle zeppole struffoli
ricotta mascarpone stracchino pecorino gorgonzola taleggio fontina provola
provolone scamorza caciotta burrata stracciatella tomino robiola asiago
montasio peperonata caponata bruschetta crostini focaccia grissini taralli
friselle piadina tigelle calzone pizzette panzerotti zucchini zucchine
courgette eggplant aubergine melanzane peperoni peperone peperoncino
peperoncini pepperoncini pepper peppers peppermint pepperjack scallion
scallions scallops cappuccino espresso broccolini broccoli gnocchi gnocchetti
ziti rigatoni linguini linguine penne pennette spaghettini fettuccini
fettuccine tortellini tortelloni ravioli manicotti mostaccioli cavatappi
orzo risotto arugula rucola radicchio endive escarole fennel finocchio
finocchi cardoons cardi artichokes carciofi carciofini chickpeas garbanzo
cannellini borlotti lentils lenticchie piselli pisellini fagiolini fagioli
mozzarella parmesan parmigiano romano coffee toffee taffy apple applesauce
pineapple butterscotch buttermilk capellini cappellini cappelletti
pappardelle paccheri millefoglie millefeuille pistacchi pistachios nocciole
noccioline hazelnuts filberts cashews anacardi pecans walnuts almonds
mandorle macadamia brazil pinoli pignoli sesame tahini hummus falafel
tzatziki couscous bulgur quinoa farro freekeh polenta grits cornbread
muffins scones crumpets bagels brioche croissant baguette ciabatta
challah pretzels crackers cookies brownies blondies doughnuts donuts
cheesecake custard pudding mousse meringue marzipan nougat torrone
nutella praline pralines truffles tartufi tartufo caviar bottarga
anchovies acciughe alici sardine sardines sgombro mackerel tonno tuna
salmone salmon merluzzo baccala stoccafisso calamari calamaretti seppie
seppioline polpo polpetti moscardini gamberi gamberetti scampi aragosta
astice mazzancolle cozze vongole ostriche capesante telline lumache
escargot frogs coniglio lepre cinghiale capriolo cervo agnello abbacchio
capretto vitello manzo maiale pollo tacchino anatra oca faraona quaglia
piccione fegatini trippa lampredotto animelle cervella rognone
"""
REAL_FOOD_WORDS = _REAL_FOOD_TEXT.split()


def test_real_food_words_are_never_fuzzy_mapped(catalog: Catalog) -> None:
    wrong = []
    for word in REAL_FOOD_WORDS:
        if catalog.lookup(word) is not None:
            continue  # a catalog term: maps exactly, checked elsewhere
        got = parse_line(word, catalog).line.ingredient_id
        if got is not None:
            wrong.append(f"{word} -> {got}")
    assert wrong == [], wrong


def test_real_food_words_with_a_quantity_are_never_fuzzy_mapped(catalog: Catalog) -> None:
    for word in REAL_FOOD_WORDS:
        if catalog.lookup(word) is None:
            assert parse_line(f"100 g {word}", catalog).line.ingredient_id is None, word


# --- D17 (b), owner's decision of 2026-12-10: mixed mince (P01) ---------------------------


@pytest.mark.parametrize(
    "text",
    [
        "200 g di macinato misto",
        "200 g carne macinata mista",
        "500 g di carne trita mista",
        "macinato misto di manzo e maiale",
        "1 lb ground beef and pork",
    ],
)
def test_mixed_mince_maps_to_mixed_ground_meat(text: str) -> None:
    assert mapped(text) == "mixed_ground_meat"


def test_mixed_mince_keeps_the_quantity() -> None:
    line = parse("200 g di macinato misto").line
    assert (line.ingredient_id, line.quantity, line.unit) == ("mixed_ground_meat", 200.0, "g")


@pytest.mark.parametrize(
    "text",
    [
        "macinato",
        "300 g di macinato",
        "carne macinata",
        "300 g di carne macinata",
        "trito misto",  # may be a vegetable soffritto (celery)
        "macinato misto di pollo e tacchino",  # another mixture: never mixed_ground_meat
    ],
)
def test_bare_or_other_mince_stays_unmapped(text: str) -> None:
    assert mapped(text) is None
