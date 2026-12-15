"""Tolerant ingredient parser and section headers (T07, PIANO.md §4.1, §4.3, LEZIONI.md §6.1).

Every case of LEZIONI.md §6.1 that changes the product has a test with a
recognizable name. The accuracy on the large fixture is measured in
``test_ingredient_parser_fixture.py``.
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.catalog import Catalog, parse_catalog
from app.domain.ingredient_parser import (
    FUZZY_MIN_LENGTH,
    LineParse,
    TextLine,
    catalog_terms,
    clean_text,
    is_measure_only,
    name_key,
    parse_ingredients,
    parse_line,
    parse_steps,
    section_header,
    sections_to_text,
    split_sections,
)
from app.services.catalog import get_catalog


def parse(text: str, aliases: dict[str, str | None] | None = None) -> LineParse:
    return parse_line(text, get_catalog(), aliases=aliases)


def mapped(text: str) -> str | None:
    return parse(text).line.ingredient_id


# --- LEZIONI.md §6.1: cases that change the product ------------------------------------


def test_noce_di_burro_is_butter_not_walnuts() -> None:
    line = parse("1 noce di burro").line
    assert (line.ingredient_id, line.quantity, line.unit, line.note) == (
        "butter",
        None,
        None,
        "1 noce",
    )
    assert mapped("una noce di burro") == "butter"
    assert mapped("100 g di noci") == "walnuts"


def test_noce_moscata_is_nutmeg() -> None:
    line = parse("noce moscata q.b.").line
    assert (line.ingredient_id, line.quantity, line.note) == ("nutmeg", None, "q.b.")
    assert mapped("pizzico di noce moscata") == "nutmeg"


def test_brodo_vegetale_is_broth_not_stock_cube() -> None:
    line = parse("350 g Brodo vegetale").line
    assert (line.ingredient_id, line.quantity, line.unit) == ("vegetable_broth", 350, "g")
    assert mapped("1 litro di brodo vegetale") == "vegetable_broth"
    assert mapped("1 dado vegetale") == "vegetable_stock_cube"


def test_burro_di_arachidi_is_not_butter() -> None:
    assert mapped("2 cucchiai di burro di arachidi") == "peanut_butter"
    assert mapped("burro d\u2019arachidi") == "peanut_butter"
    assert mapped("burro") == "butter"


def test_latte_di_mandorla_is_not_milk() -> None:
    assert mapped("200 ml di latte di mandorla") == "almond_milk"
    assert mapped("latte di avena") == "oat_milk"
    assert mapped("250 ml di latte") == "milk"


def test_pesce_is_not_singularized_into_pesca() -> None:
    assert mapped("400 g di pesce") == "white_fish"
    assert mapped("pesce") == "white_fish"
    assert mapped("2 pesche") == "peach"


def test_chili_is_a_kilo_only_before_di() -> None:
    line = parse("1 chili di patate").line
    assert (line.ingredient_id, line.quantity, line.unit) == ("potato", 1000, "g")
    line = parse("1 chili pepper").line
    assert (line.ingredient_id, line.quantity, line.unit) == ("chili_pepper", 1, "piece")


def test_farina_00_is_flour_and_00_is_not_a_quantity() -> None:
    line = parse("200 g di farina 00").line
    assert (line.ingredient_id, line.quantity, line.unit) == ("flour", 200, "g")
    for text in ("Farina 00", "farina 0", "Farina tipo 00"):
        line = parse(text).line
        assert (line.ingredient_id, line.quantity) == ("flour", None), text
    assert mapped("Farina tipo 2") == "wholemeal_flour"


def test_dop_igp_are_descriptors() -> None:
    assert mapped("Parmigiano Reggiano DOP") == "parmigiano_reggiano"
    assert mapped("Grana Padano DOP grattugiato") == "grana_padano"
    assert mapped("Pecorino Romano DOP") == "pecorino"


# --- mapping order: alias → name → line → fuzzy → not recognized -----------------------


def test_longest_catalog_phrase_in_the_name_wins() -> None:
    result = parse("3 cucchiai di olio extravergine d'oliva")
    assert (result.line.ingredient_id, result.match) == ("olive_oil", "name")
    assert mapped("olio di semi per friggere") == "seed_oil"
    assert mapped("lievito di birra") == "yeast"


def test_extra_words_are_descriptors_not_a_reason_to_drop_the_line() -> None:
    # The v2 left these unmapped "in doubt"; the v3 maps the product they name.
    assert mapped("500 g di manzo brasato") == "beef"
    assert mapped("patate, già lessate") == "potato"
    assert mapped("pomodori san marzano") == "peeled_tomatoes"
    assert mapped("olive ascolane") == "olives"


@pytest.mark.parametrize(
    ("text", "ingredient_id"),
    [
        ("1 rotolo di pasta brisé", "brisee_pastry"),
        ("1 confezione di pasta brisè", "brisee_pastry"),
        ("pasta brisée", "brisee_pastry"),
        ("pasta brisee", "brisee_pastry"),
        ("Pâte brisée", "brisee_pastry"),
        ("1 rotolo di pasta sfoglia", "puff_pastry"),
        ("1 rotolo di pasta frolla", "shortcrust_pastry"),
        ("1 confezione di pasta fillo", "phyllo_pastry"),
        ("1 rotolo di pasta per pizza", "pizza_dough"),
        ("100 g di farina di mandorle", "almond_flour"),
        ("50 g di farina di riso", "rice_flour"),
        ("200 ml di latte di cocco", "coconut_milk"),
        ("200 ml di latte di mandorla", "almond_milk"),
        ("200 ml di panna da cucina", "cooking_cream"),
        ("200 ml di panna da montare", "cream"),
    ],
)
def test_a_compound_that_starts_with_a_generic_name_is_not_the_generic(
    text: str, ingredient_id: str
) -> None:
    # FIX-18: "pasta brisé" was dry pasta (list and pantry of the wrong product).
    assert mapped(text) == ingredient_id


def test_on_a_tie_a_more_specific_phrase_right_after_wins() -> None:
    # Without a "pasta brise" term, "pasta" and "brise" tie (one word each): the
    # pastry is a kind of "pasta …" ("pasta brisée"), so it wins over the dry pasta.
    catalog = _tiny_catalog()
    assert parse_line("1 rotolo di pasta brisé", catalog).line.ingredient_id == "brisee_pastry"
    assert parse_line("pasta brisé pronta", catalog).line.ingredient_id == "brisee_pastry"
    # Alternatives or a second product keep the first named one.
    assert parse_line("pasta o brisé", catalog).line.ingredient_id == "pasta"
    assert parse_line("brisé e pasta", catalog).line.ingredient_id == "brisee_pastry"
    assert parse_line("pasta e pomodoro", catalog).line.ingredient_id == "pasta"


def test_two_products_in_a_line_the_first_named_wins() -> None:
    assert mapped("sale e pepe q.b.") == "salt"
    assert mapped("sale, pepe") == "salt"
    assert mapped("Salt and pepper to taste") == "salt"
    assert mapped("butter / margarine") == "butter"
    assert mapped("pecorino (o parmigiano)") == "pecorino"


def test_generic_terms_are_recognized() -> None:
    for text, ingredient_id in [
        ("olio q.b.", "olive_oil"),
        ("1 l di brodo", "vegetable_broth"),
        ("1 dado", "vegetable_stock_cube"),
        ("prosciutto", "prosciutto_crudo"),
        ("formaggio", "cheese"),
        ("vino", "white_wine"),
        ("panna da cucina", "cooking_cream"),
    ]:
        assert mapped(text) == ingredient_id, text


def test_the_whole_line_is_searched_when_the_name_has_no_catalog_phrase() -> None:
    result = parse("q.b. (sale)")
    assert (result.line.ingredient_id, result.match) == ("salt", "line")


@pytest.mark.parametrize(
    ("text", "ingredient_id"),
    [
        ("mozarella", "mozzarella"),
        ("200 g di spagetti", "spaghetti"),
        ("parmiggiano reggiano", "parmigiano_reggiano"),
        ("zuchine", "zucchini"),
        ("finochio", "fennel"),
    ],
)
def test_fuzzy_corrects_typos(text: str, ingredient_id: str) -> None:
    assert mapped(text) == ingredient_id


def test_fuzzy_needs_a_name_of_at_least_five_characters() -> None:
    catalog = _tiny_catalog()
    assert FUZZY_MIN_LENGTH == 5
    # "rizo" is close to "riso" but too short to be trusted.
    assert parse_line("rizo", catalog).line.ingredient_id is None
    result = parse_line("tomatto", catalog)
    assert (result.line.ingredient_id, result.match) == ("tomato", "fuzzy")
    # Below the 0.85 ratio: not recognized.
    assert parse_line("melanzana", catalog).line.ingredient_id is None


def test_a_line_without_any_known_word_is_not_recognized() -> None:
    result = parse("2 cucchiai di gochujang")
    assert result.line.ingredient_id is None
    assert result.match is None
    assert (result.line.quantity, result.line.unit) == (2, "tbsp")


def test_user_alias_wins_over_the_catalog() -> None:
    result = parse("2 cucchiai di olio", aliases={"olio": "seed_oil"})
    assert (result.line.ingredient_id, result.match) == ("seed_oil", "alias")
    assert result.name == "olio"


def test_alias_none_means_nessuno_and_the_line_stays_unrecognized() -> None:
    result = parse("1 dado", aliases={"dado": None})
    assert result.line.ingredient_id is None
    assert result.match is None
    assert (result.line.quantity, result.line.unit) == (1, "piece")


def test_alias_matches_the_whole_normalized_name_only() -> None:
    aliases: dict[str, str | None] = {"olio": "seed_oil"}
    assert parse("Olio  q.b.", aliases=aliases).line.ingredient_id == "seed_oil"
    assert parse("olio d'oliva", aliases=aliases).line.ingredient_id == "olive_oil"


def test_alias_to_an_entry_no_longer_in_the_catalog_is_ignored() -> None:
    result = parse("olio", aliases={"olio": "unicorn_oil"})
    assert (result.line.ingredient_id, result.match) == ("olive_oil", "name")


def test_alias_key_is_the_name_without_quantity_notes_and_markers() -> None:
    assert parse("200 g di Farina 00 (setacciata), per la base").name == "farina 00"
    assert parse("pinoli (facoltativi)").name == "pinoli"
    assert name_key("  Burro  D\u2019Arachidi ") == "burro d'arachidi"


# --- quantities and units (from the v2 parser, riuso/06) --------------------------------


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
        ("¾ cup sugar", 0.75, "cup", ""),  # a solid stays in cups (FIX-22)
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
        ("1/4 di cucchiaino di sale", 0.25, "tsp", ""),
        ("1/2 di litro di latte", 500, "ml", ""),
        ("pizzico di noce moscata", 1, "pinch", ""),
        ("1 mazzetto di prezzemolo", 1, "bunch", ""),
        ("1 testa d'aglio", 1, "head", ""),
    ],
)
def test_quantities_and_units(text: str, quantity: float, unit: str, note: str) -> None:
    line = parse(text).line
    assert line.quantity == pytest.approx(quantity)
    assert line.unit == unit
    assert line.note == note


def test_garlic_cloves_and_celery_stalks_are_pieces_of_the_catalog() -> None:
    # T06: garlic and celery have ``default_unit: piece`` (1 piece = 1 clove / 1 stalk).
    for text, ingredient_id, quantity in [
        ("spicchio d'aglio", "garlic", 1),
        ("2 spicchi di aglio", "garlic", 2),
        ("4 cloves garlic", "garlic", 4),
        ("2 coste di sedano", "celery", 2),
        ("1 gambo di sedano", "celery", 1),
    ]:
        line = parse(text).line
        assert (line.ingredient_id, line.quantity, line.unit) == (ingredient_id, quantity, "piece")


def test_a_clove_of_an_unrecognized_line_keeps_its_unit() -> None:
    line = parse("2 spicchi di gochujang").line
    assert (line.ingredient_id, line.quantity, line.unit) == (None, 2, "clove")


@pytest.mark.parametrize(
    ("text", "ingredient_id", "quantity", "unit"),
    [
        # FIX-22: a cup of a solid stays a cup (the list converts it with the density of
        # the catalog, or shows "1 tazza"); only a liquid becomes millilitres.
        ("1 cup shredded cheddar ($1.00)", "cheddar", 1, "cup"),
        ("1/2 cup grated parmesan", "grated_cheese", 0.5, "cup"),
        ("1 1/2 cups shredded mozzarella", "mozzarella", 1.5, "cup"),
        ("1 tazza di riso", "rice", 1, "cup"),
        ("2 cups beef broth", "meat_broth", 480, "ml"),
        ("1 tazza di latte", "milk", 240, "ml"),
        # Containers are a unit of their own, not a bare number.
        ("1 can diced tomatoes", "chopped_tomatoes", 1, "can"),
        ("2 cans diced tomatoes", "chopped_tomatoes", 2, "can"),
        ("1 lattina di polpa di pomodoro", "chopped_tomatoes", 1, "can"),
        ("2 scatolette di tonno", "canned_tuna", 2, "can"),
        ("1 barattolo di pelati", "peeled_tomatoes", 1, "can"),
        ("1 vasetto di pesto", "pesto", 1, "jar"),
        # A size before or after the count wins: the amount is the weight of the cans.
        ("1 15oz. can diced tomatoes ($0.89)", "chopped_tomatoes", 425.25, "g"),
        ("1 (15 oz.) can diced tomatoes", "chopped_tomatoes", 425.25, "g"),
        ("2 15 oz cans diced tomatoes", "chopped_tomatoes", 850.5, "g"),
        ("1 400 g lattina di polpa di pomodoro", "chopped_tomatoes", 400, "g"),
    ],
)
def test_cups_and_containers_keep_a_readable_unit(
    text: str, ingredient_id: str, quantity: float, unit: str
) -> None:
    line = parse(text).line
    assert (line.ingredient_id, line.unit) == (ingredient_id, unit)
    assert line.quantity == pytest.approx(quantity)


def test_a_container_of_an_ingredient_counted_in_pieces_is_a_piece() -> None:
    line = parse("1 barattolo di uova").line  # eggs are counted in pieces
    assert (line.ingredient_id, line.quantity, line.unit) == ("egg", 1, "piece")


def test_a_weight_in_parentheses_after_several_pieces_is_only_a_note() -> None:
    line = parse("3 uova (circa 150 g)").line
    assert (line.quantity, line.unit, line.note) == (3.0, "piece", "circa 150 g")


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


def test_vague_measures_have_no_quantity() -> None:
    for text, ingredient_id in [
        ("un filo d'olio extravergine d'oliva", "olive_oil"),
        ("una manciata di rucola", "rocket"),
        ("qualche foglia di basilico", "basil"),
        ("un po' di sale", "salt"),
    ]:
        line = parse(text).line
        assert (line.ingredient_id, line.quantity, line.unit) == (ingredient_id, None, None)


def test_notes_come_from_parentheses_and_after_the_first_comma() -> None:
    line = parse("2 cipolle, tritate finemente").line
    assert (line.ingredient_id, line.note) == ("onion", "tritate finemente")
    line = parse("olio extravergine d'oliva (o di semi)").line
    assert (line.ingredient_id, line.note) == ("olive_oil", "o di semi")


def test_raw_text_and_group_are_kept() -> None:
    line = parse_line("  200 g di Farina 00 (setacciata)  ", get_catalog(), group="Impasto").line
    assert line.raw_text == "200 g di Farina 00 (setacciata)"
    assert line.group == "Impasto"


def test_is_measure_only() -> None:
    assert is_measure_only("200 g")
    assert is_measure_only("pizzico")
    assert not is_measure_only("200 g di farina")


@settings(max_examples=200, deadline=None)
@given(st.text(max_size=80))
def test_parse_line_never_crashes(text: str) -> None:
    result = parse_line(text, get_catalog())
    assert result.line.raw_text == text.strip()
    if result.line.ingredient_id is not None:
        assert result.line.ingredient_id in get_catalog()
    assert result.line.unit is None or result.line.quantity is not None


# --- catalog_terms (search, T05/T10) ----------------------------------------------------


def test_catalog_terms_lists_names_and_synonyms_once() -> None:
    catalog = get_catalog()
    terms = catalog_terms(catalog, "zucchini")
    ingredient = catalog.get("zucchini")
    assert ingredient is not None
    for term in ingredient.terms():
        assert term in terms
    # "mortadella" is both the Italian and the English name: written once.
    assert catalog_terms(catalog, "mortadella") == (
        "mortadella mortadella di bologna mortadella al pistacchio"
    )
    assert catalog_terms(catalog, None) == ""
    assert catalog_terms(catalog, "unicorn_meat") == ""


# --- section headers (PIANO.md §4.1) ---------------------------------------------------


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
        ("Glassa:", "Glassa"),
        # Ingredient lines, never headers:
        ("Arachidi:", None),
        ("Arachidi tostate:", None),
        ("Tahina:", None),
        ("Salsa di soia:", None),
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


def test_parse_ingredients_keeps_sections_and_ingredient_lines_with_a_colon() -> None:
    parsed = parse_ingredients(
        "Per il condimento:\nArachidi:\nFarina 00: 200 g\n## Besciamella\n50 g di burro",
        get_catalog(),
    )
    assert [(p.line.group, p.line.ingredient_id, p.line.quantity) for p in parsed] == [
        ("Per il condimento", "peanuts", None),
        ("Per il condimento", "flour", 200),
        ("Besciamella", "butter", 50),
    ]


def test_parse_steps_uses_the_colon_as_a_header() -> None:
    text = (
        "Per il ragù:\nSoffriggete la cipolla.\nAggiungete la carne.\n"
        "## Besciamella\nSciogliete il burro."
    )
    assert parse_steps(text) == (
        TextLine("Per il ragù", "Soffriggete la cipolla."),
        TextLine("Per il ragù", "Aggiungete la carne."),
        TextLine("Besciamella", "Sciogliete il burro."),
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


def test_steps_round_trip_keeps_a_step_ending_with_a_colon() -> None:
    lines = (
        TextLine("Impasto", "Unite gli ingredienti in questo ordine:"),
        TextLine("Impasto", "farina, uova, latte."),
        TextLine("", "Servite."),
    )
    text = sections_to_text(lines, "steps")
    assert parse_steps(text) == lines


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
    assert clean_text("1½\xa0tazze") == "1 1/2 tazze"
    assert clean_text("2\u20133 patate") == "2-3 patate"
    assert clean_text("1\u20442 l") == "1/2 l"


# --- helpers ---------------------------------------------------------------------------


def _tiny_catalog() -> Catalog:
    def entry(
        ingredient_id: str, name_it: str, name_en: str, *synonyms_it: str
    ) -> dict[str, object]:
        return {
            "id": ingredient_id,
            "name_it": name_it,
            "name_en": name_en,
            "synonyms_it": list(synonyms_it),
            "aisle": "produce",
            "default_unit": "g",
            "scale_type": "linear",
            "kind": "fresh",
            "shelf_life_days": 7,
        }

    return parse_catalog(
        {
            "schema_version": 1,
            "ingredients": [
                entry("tomato", "pomodoro", "tomato"),
                entry("rice", "riso", "rice"),
                entry("tamarind", "tamarindo indiano", "tamarind"),
                entry("pasta", "pasta", "pasta"),
                entry("brisee_pastry", "pasta brisée", "brisee pastry", "brise"),
            ],
        }
    )
