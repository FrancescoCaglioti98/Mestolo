"""Quantities of the shopping list (T08, PIANO.md §4.6): aggregation, units, purchase
units, indicative quantity and the quantity proposed when an item is checked off.

The lines are built by hand as the parser (T07) would produce them (``ParsedLine``),
scaled with ``shopping_lines`` and summed with ``aggregate``, against the real v3
catalog; the edge cases of the conversions use a small fake catalog. What enters the
list (pantry states, D3, "Controlla prima di uscire") is T40 and is not tested here.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.catalog import Catalog, Ingredient, parse_catalog
from app.domain.ingredient_parser import parse_line
from app.domain.scaling import DisplayQuantity
from app.domain.shopping import (
    FALLBACK_AISLE,
    Amount,
    IndicativeQuantity,
    NeedEntry,
    Prefill,
    QuantityKind,
    ShoppingLine,
    aggregate,
    display_total,
    indicative_quantity,
    item_key,
    line_label,
    prefill_quantity,
    purchase_units,
    round_up_total,
    shopping_lines,
    to_product_unit,
)
from app.domain.types import ParsedLine
from app.services.catalog import get_catalog

CATALOG = get_catalog()

#: (text, quantity, unit, ingredient id) as the parser would read the line.
Row = tuple[str, float | None, str | None, str | None]
Meal = tuple[Sequence[Row], int, int]  # (lines, recipe servings, servings of the meal)


def meal(rows: Sequence[Row], recipe_servings: int = 2, servings: int | None = None) -> Meal:
    return (rows, recipe_servings, recipe_servings if servings is None else servings)


def parsed(row: Row, optional: bool = False) -> ParsedLine:
    text, quantity, unit, ingredient = row
    return ParsedLine(
        text, quantity, unit, ingredient, "q.b." if quantity is None else "", optional
    )


def week(*meals: Meal, catalog: Catalog = CATALOG) -> tuple[NeedEntry, ...]:
    lines: list[ShoppingLine] = []
    for slot_id, (rows, recipe_servings, servings) in enumerate(meals, start=1):
        lines.extend(
            shopping_lines(slot_id, [parsed(r) for r in rows], catalog, recipe_servings, servings)
        )
    return aggregate(lines, catalog)


def only(entries: Sequence[NeedEntry], **match: object) -> NeedEntry:
    found = [e for e in entries if all(getattr(e, k) == v for k, v in match.items())]
    assert len(found) == 1, (match, entries)
    return found[0]


def amounts(entry: NeedEntry) -> list[tuple[float, str]]:
    return [(round(a.quantity, 4), a.unit) for a in entry.amounts]


def ingredient(ingredient_id: str, catalog: Catalog = CATALOG) -> Ingredient:
    found = catalog.get(ingredient_id)
    assert found is not None, ingredient_id
    return found


def shown(entry: NeedEntry, catalog: Catalog = CATALOG) -> tuple[IndicativeQuantity, ...]:
    item = catalog.get(entry.ingredient_id) if entry.ingredient_id else None
    return indicative_quantity(item, entry.amounts)


def about(amount: float, unit: str, whole: int | None = None) -> IndicativeQuantity:
    whole = int(amount) if whole is None else whole
    return IndicativeQuantity(QuantityKind.ABOUT, DisplayQuantity(amount, unit, whole))


def count(n: int, unit: str = "piece") -> IndicativeQuantity:
    return IndicativeQuantity(QuantityKind.COUNT, DisplayQuantity(float(n), unit, n))


def packs(n: int, size: float) -> IndicativeQuantity:
    return IndicativeQuantity(
        QuantityKind.PACKAGES, DisplayQuantity(float(n), "pack", n), package_size=size
    )


def fake_entry(**fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "spice",
        "name_it": "spezia",
        "name_en": "spice",
        "aisle": "spices",
        "default_unit": "g",
        "scale_type": "linear",
        "kind": "long_life",
        "shelf_life_days": 365,
    }
    base.update(fields)
    return base


FAKE = parse_catalog(
    {
        "schema_version": 1,
        "ingredients": [
            fake_entry(),  # grams, no density: spoons cannot become grams
            fake_entry(id="drops", name_it="gocce", name_en="drops", default_unit="ml"),
        ],
    }
)


# --- acceptance criteria of T08 ---------------------------------------------------------


def test_basil_15_g_plus_10_g_is_one_bunch() -> None:
    entries = week(
        meal([("15 g di basilico", 15, "g", "basil")]), meal([("10 g basilico", 10, "g", "basil")])
    )
    basil = only(entries)
    assert (basil.ingredient_id, basil.label, basil.aisle) == ("basil", "basilico", "produce")
    assert amounts(basil) == [(25, "g")]
    assert shown(basil) == (count(1, "bunch"),)  # "Basilico · 1 mazzetto"
    # "a cosa serve": both meals, with their own quantity.
    assert [(o.slot_id, o.amounts) for o in basil.origins] == [
        (1, (Amount(15, "g"),)),
        (2, (Amount(10, "g"),)),
    ]
    assert prefill_quantity(ingredient("basil"), basil.amounts) == Prefill(
        count(1, "bunch"), 30.0, "g"
    )


def test_600_g_of_zucchini_is_four_zucchini_with_the_catalog_piece_weight() -> None:
    zucchini = ingredient("zucchini")
    assert zucchini.piece_weight_g == 150
    entries = week(
        meal([("400 g di zucchine", 400, "g", "zucchini")]),
        meal([("200 g di zucchine", 200, "g", "zucchini")]),
    )
    entry = only(entries)
    # The list: "Zucchine · circa 600 g → risotto 400 g, torta salata 200 g" (§4.6).
    assert shown(entry) == (about(600.0, "g"),)
    assert [o.amounts for o in entry.origins] == [(Amount(400, "g"),), (Amount(200, "g"),)]
    # The check-off: "4 zucchine", 600 g in the pantry.
    assert prefill_quantity(zucchini, entry.amounts) == Prefill(count(4), 600.0, "g")


# --- purchase units ---------------------------------------------------------------------


def test_rosemary_two_sprigs_is_one_bunch() -> None:
    entry = only(week(meal([("2 rametti di rosmarino", 2, "piece", "rosemary")], 4, 2)))
    assert shown(entry) == (count(1, "bunch"),)


def test_basil_200_g_for_a_pesto_is_seven_bunches() -> None:
    assert shown(only(week(meal([("200 g di basilico", 200, "g", "basil")])))) == (
        count(7, "bunch"),
    )


def test_a_bunch_written_in_the_recipe_is_summed_in_grams() -> None:
    # 1 bunch (30 g) + 15 g = 45 g → 1.5 bunches → 2.
    entry = only(
        week(
            meal([("1 mazzetto di basilico", 1, "bunch", "basil")]),
            meal([("15 g di basilico", 15, "g", "basil")]),
        )
    )
    assert amounts(entry) == [(45, "g")]
    assert shown(entry) == (count(2, "bunch"),)


def test_every_amount_that_cannot_be_converted_adds_one_purchase_unit() -> None:
    # Leaves have no weight: they add one bunch; 10 g add one more.
    entry = only(
        week(
            meal([("4 foglie di basilico", 4, "piece", "basil")]),
            meal([("10 g basilico", 10, "g", "basil")]),
        )
    )
    assert amounts(entry) == [(10, "g"), (4, "piece")]
    assert shown(entry) == (count(2, "bunch"),)


def test_garlic_cloves_are_one_head_and_heads_are_counted() -> None:
    cloves = only(
        week(
            meal([("2 spicchi d'aglio", 2, "clove", "garlic")], 4, 4),
            meal([("1 spicchio d'aglio", 1, "piece", "garlic")]),
        )
    )
    assert amounts(cloves) == [(3, "piece")]  # a clove is the piece of garlic (T06)
    assert shown(cloves) == (count(1, "head"),)
    # No grams per head: the head cannot be put in the pantry as cloves.
    assert prefill_quantity(ingredient("garlic"), cloves.amounts) == Prefill(
        count(1, "head"), None, "piece"
    )
    heads = only(
        week(
            meal([("2 teste d'aglio", 2, "head", "garlic")]),
            meal([("3 spicchi d'aglio", 3, "clove", "garlic")]),
        )
    )
    assert shown(heads) == (count(3, "head"),)


def test_purchase_unit_after_a_sublinear_scaling() -> None:
    # Rosemary is sublinear: 12 g, servings x2 → 12 * 2**0.7 ≈ 19.5 g → 1 bunch (20 g).
    entry = only(week(meal([("12 g di rosmarino", 12, "g", "rosemary")], 2, 4)))
    assert shown(entry) == (count(1, "bunch"),)


def test_pack_purchase_unit() -> None:
    entries = week(
        meal([("1 bustina di lievito per dolci", 1, "piece", "baking_powder")]),
        meal([("1 cubetto di lievito di birra", 1, "piece", "yeast")]),
    )
    assert [shown(e) for e in entries] == [(count(1, "pack"),), (count(1, "pack"),)]
    assert [e.label for e in entries] == ["lievito di birra", "lievito per dolci"]


def test_celery_stalks_become_one_head() -> None:
    # A stalk is the piece of celery (40 g); a head weighs 500 g.
    entry = only(week(meal([("2 coste di sedano", 2, "stalk", "celery")])))
    assert amounts(entry) == [(2, "piece")]
    assert shown(entry) == (count(1, "head"),)


def test_purchase_units_minimum_one() -> None:
    basil = ingredient("basil")
    assert purchase_units(basil, [Amount(0.1, "g")]) == 1
    assert purchase_units(basil, [Amount(30.0000001, "g")]) == 1  # float noise


# --- normalized totals ------------------------------------------------------------------


def test_totals_rounded_up_not_each_line() -> None:
    # 41 g of rice for 4, seven meals of 1 serving: 10.25 g each. Rounding each line up
    # (11 g) would give 77 g → 80 g; the exact total (71.75 g) rounded up is 75 g.
    entry = only(week(*[meal([("41 g di riso", 41, "g", "rice")], 4, 1)] * 7))
    assert amounts(entry) == [(71.75, "g")]
    assert shown(entry) == (about(75.0, "g"),)
    assert entry.slot_ids == (1, 2, 3, 4, 5, 6, 7)


def test_readable_round_up_of_large_totals() -> None:
    entry = only(
        week(meal([("1 kg patate", 1000, "g", "potato"), ("337 g patate", 337, "g", "potato")]))
    )
    assert shown(entry) == (about(1.35, "kg", 1),)


def test_eggs_are_counted_in_pieces_and_shown_in_packs_of_six() -> None:
    entry = only(week(meal([("3 uova", 3, "piece", "egg"), ("2 tuorli", 2, "piece", "egg")], 4, 4)))
    assert amounts(entry) == [(5, "piece")]  # the need stays exact, for the pantry
    assert shown(entry) == (packs(1, 6),)  # "Uova · 1 confezione da 6"
    seven = only(week(meal([("7 uova", 7, "piece", "egg")])))
    assert shown(seven) == (packs(2, 6),)
    assert prefill_quantity(ingredient("egg"), seven.amounts) == Prefill(packs(2, 6), 12.0, "piece")
    # 100 g of eggs (55 g each) + 1 egg = 2.8 pieces → one box.
    grams = only(week(meal([("100 g di uova", 100, "g", "egg"), ("1 uovo", 1, "piece", "egg")])))
    assert shown(grams) == (packs(1, 6),)


def test_counted_ingredient_grams_become_pieces() -> None:
    # Onion counted in pieces (150 g each): 1 + 200 g → 2.33 → 3 onions.
    entry = only(
        week(meal([("1 cipolla", 1, "piece", "onion"), ("200 g cipolla", 200, "g", "onion")]))
    )
    assert amounts(entry) == [(2.3333, "piece")]
    assert shown(entry) == (count(3),)
    assert prefill_quantity(ingredient("onion"), entry.amounts) == Prefill(count(3), 3.0, "piece")


def test_pieces_become_grams_with_the_piece_weight() -> None:
    entry = only(
        week(
            meal([("2 pomodori", 2, "piece", "tomato"), ("300 g di pomodori", 300, "g", "tomato")])
        )
    )
    assert amounts(entry) == [(600, "g")]


def test_volume_and_weight_meet_through_the_density_towards_the_product_unit() -> None:
    milk = only(
        week(meal([("200 ml di latte", 200, "ml", "milk"), ("100 g di latte", 100, "g", "milk")]))
    )
    assert shown(milk) == (about(300.0, "ml"),)  # 100 g / 1.03 = 97.1 ml → 297.1 → 300 ml
    flour = only(
        week(
            meal(
                [
                    ("1 cucchiaio di farina", 1, "tbsp", "flour"),
                    ("300 g di farina", 300, "g", "flour"),
                ]
            )
        )
    )
    assert shown(flour) == (about(310.0, "g"),)  # 15 ml * 0.53 = 7.95 g + 300 → 310 g
    oil = only(
        week(
            meal(
                [
                    ("2 cucchiai di olio extravergine d'oliva", 2, "tbsp", "olive_oil"),
                    ("10 g di olio extravergine d'oliva", 10, "g", "olive_oil"),
                ]
            )
        )
    )
    assert shown(oil) == (about(41.0, "ml"),)  # 30 ml + 10 / 0.92 = 40.9 → 41 ml


def test_incompatible_units_stay_separate_amounts_of_one_entry() -> None:
    # No density: grams and teaspoons cannot be summed, nothing is guessed.
    entry = only(
        week(
            meal(
                [("1 cucchiaino di spezia", 1, "tsp", "spice"), ("2 g di spezia", 2, "g", "spice")]
            ),
            catalog=FAKE,
        )
    )
    assert amounts(entry) == [(2, "g"), (1, "tsp")]
    assert shown(entry, FAKE) == (about(2.0, "g"), about(1.0, "tsp"))
    # The pantry gets only what converts (2 g): less, never more.
    assert prefill_quantity(ingredient("spice", FAKE), entry.amounts) == Prefill(
        IndicativeQuantity(QuantityKind.AMOUNT, DisplayQuantity(2.0, "g", 2)), 2.0, "g"
    )


def test_spoons_stay_spoons_unless_millilitres_are_written() -> None:
    spoons = only(
        week(
            meal(
                [
                    ("1 cucchiaino di spezia", 1, "tsp", "spice"),
                    ("1 cucchiaio di spezia", 1, "tbsp", "spice"),
                ]
            ),
            catalog=FAKE,
        )
    )
    assert amounts(spoons) == [(1.3333, "tbsp")]
    assert shown(spoons, FAKE) == (
        IndicativeQuantity(QuantityKind.ABOUT, DisplayQuantity(1.5, "tbsp", 1, "1/2")),
    )
    with_ml = only(
        week(
            meal(
                [
                    ("1 cucchiaio di spezia", 1, "tbsp", "spice"),
                    ("10 ml di spezia", 10, "ml", "spice"),
                ]
            ),
            catalog=FAKE,
        )
    )
    assert amounts(with_ml) == [(25, "ml")]


def test_grams_of_a_product_in_ml_without_density_stay_grams() -> None:
    entry = only(
        week(
            meal([("5 g di gocce", 5, "g", "drops"), ("1 cucchiaino di gocce", 1, "tsp", "drops")]),
            catalog=FAKE,
        )
    )
    assert amounts(entry) == [(5, "ml"), (5, "g")]
    assert prefill_quantity(ingredient("drops", FAKE), [Amount(5, "g")]) == Prefill(
        about(5.0, "g"), None, "ml"
    )


# --- recipes in cups and cans (FIX-22) -----------------------------------------------------


def parsed_week(texts: Sequence[str], recipe_servings: int, servings: int) -> tuple[NeedEntry, ...]:
    """The need of one meal whose lines are read by the real parser (T07)."""
    lines = [parse_line(text, CATALOG).line for text in texts]
    return aggregate(shopping_lines(1, lines, CATALOG, recipe_servings, servings), CATALOG)


def test_a_cup_of_cheese_is_shown_in_grams_never_in_millilitres() -> None:
    entries = parsed_week(
        [
            "1 cup shredded cheddar",
            "1/2 cup grated parmesan",
            "1 cup shredded mozzarella",
            "2 cups beef broth",
        ],
        recipe_servings=6,
        servings=1,
    )
    # cheddar 0.5 g/ml: 240 ml → 120 g for 6, 20 g for 1 (the collaudo had "circa 40 ml").
    assert shown(only(entries, ingredient_id="cheddar")) == (about(20.0, "g"),)
    assert shown(only(entries, ingredient_id="grated_cheese")) == (about(9.0, "g"),)
    assert shown(only(entries, ingredient_id="mozzarella")) == (about(20.0, "g"),)
    assert shown(only(entries, ingredient_id="meat_broth")) == (about(80.0, "ml"),)


def test_a_cup_of_a_solid_without_density_stays_a_cup() -> None:
    (entry,) = parsed_week(["1 cup grated parmigiano reggiano"], recipe_servings=2, servings=4)
    assert entry.ingredient_id == "parmigiano_reggiano"
    assert amounts(entry) == [(2, "cup")]
    assert shown(entry) == (about(2.0, "cup"),)
    assert to_product_unit(ingredient("parmigiano_reggiano"), 1, "cup") is None  # not guessed


def test_a_can_is_a_readable_unit_or_the_weight_written_with_it() -> None:
    bare = only(parsed_week(["1 can diced tomatoes"], 4, 4), ingredient_id="chopped_tomatoes")
    assert shown(bare) == (count(1, "can"),)
    assert to_product_unit(ingredient("chopped_tomatoes"), 1, "can") is None  # not guessed
    two = only(parsed_week(["2 cans diced tomatoes"], 4, 4), ingredient_id="chopped_tomatoes")
    assert shown(two) == (count(2, "can"),)
    sized = only(
        parsed_week(["1 15oz. can diced tomatoes ($0.89)"], 6, 6), ingredient_id="chopped_tomatoes"
    )
    assert shown(sized) == (about(430.0, "g"),)


# --- q.b., pinches, optional lines ------------------------------------------------------


def test_q_b_lines_and_pinches_add_no_quantity() -> None:
    entries = week(
        meal([("sale q.b.", None, None, "salt"), ("pepe nero q.b.", None, None, "black_pepper")]),
        meal([("un pizzico di sale", 1, "pinch", "salt")]),
    )
    salt = only(entries, ingredient_id="salt")
    assert (salt.amounts, salt.to_taste, salt.slot_ids) == ((), True, (1, 2))
    assert shown(salt) == ()
    assert prefill_quantity(ingredient("salt"), salt.amounts) is None


def test_a_q_b_meal_joins_the_meals_that_need_a_quantity() -> None:
    entries = week(
        meal([("parmigiano reggiano q.b.", None, None, "parmigiano_reggiano")]),
        meal([("50 g di parmigiano reggiano", 50, "g", "parmigiano_reggiano")]),
    )
    cheese = only(entries)
    assert (amounts(cheese), cheese.to_taste) == ([(50, "g")], True)
    assert [(o.slot_id, o.amounts, o.to_taste) for o in cheese.origins] == [
        (1, (), True),
        (2, (Amount(50, "g"),), False),
    ]


def test_optional_lines_are_not_in_the_need() -> None:
    optional = ShoppingLine(1, "30 g di pinoli (facoltativo)", "pinoli", "pine_nuts", 30, "g", True)
    needed = ShoppingLine(2, "30 g di pinoli", "pinoli", "pine_nuts", 30, "g")
    assert aggregate([optional], CATALOG) == ()
    entry = only(aggregate([optional, needed], CATALOG))
    assert (amounts(entry), entry.slot_ids) == ([(30, "g")], (2,))
    assert shopping_lines(
        1, [parsed(("30 g di pinoli", 30, "g", "pine_nuts"), True)], CATALOG, 2, 2
    )[0].optional


# --- lines that are not recognized ------------------------------------------------------


def test_unrecognized_lines_never_disappear_and_keep_their_text() -> None:
    entries = week(
        meal([("pomodori san marzano 400 g", 400, "g", None)], 4, 2),
        meal([("400 g di pomodori san marzano", 400, "g", None)], 4, 4),
        meal([("1 lattina di pomodori san marzano", 1, "piece", None)], 4, 4),
        meal([("farina di grillo q.b.", None, None, None)]),
    )
    assert [(e.label, amounts(e), e.to_taste) for e in entries] == [
        ("farina di grillo", [], True),
        ("lattina di pomodori san marzano", [(1, "piece")], False),
        ("pomodori san marzano", [(600, "g")], False),
    ]
    assert all(e.ingredient_id is None and e.aisle == FALLBACK_AISLE for e in entries)
    tomatoes = only(entries, label="pomodori san marzano")
    assert tomatoes.slot_ids == (1, 2)
    assert tomatoes.key == "pomodori san marzano"
    assert shown(tomatoes) == (about(600.0, "g"),)


def test_unrecognized_lines_are_summed_only_with_the_same_text_and_unit() -> None:
    entry = only(
        week(
            meal(
                [
                    ("200 g di farina di grillo", 200, "g", None),
                    ("100 ml di farina di grillo", 100, "ml", None),
                ]
            )
        )
    )
    assert amounts(entry) == [(200, "g"), (100, "ml")]


def test_a_line_pointing_to_an_id_no_longer_in_the_catalog_is_unrecognized() -> None:
    line = ParsedLine("200 g di qualcosa", 200.0, "g", "no_longer_there")
    entry = only(aggregate(shopping_lines(5, [line], CATALOG, 2, 2), CATALOG))
    assert (entry.label, entry.ingredient_id, entry.slot_ids) == ("qualcosa", None, (5,))


def test_line_label() -> None:
    assert line_label(ParsedLine("400 g di pomodori", 400.0, "g")) == "pomodori"
    assert line_label(ParsedLine("200 g d'uva", 200.0, "g")) == "uva"
    assert line_label(ParsedLine("Spaghetti 320 g", 320.0, "g")) == "Spaghetti"
    assert line_label(ParsedLine("1 (400 g) lattina", 400.0, "g")) == "1 (400 g) lattina"
    assert line_label(ParsedLine("olio  q.b.")) == "olio"  # FIX-11: the parser read "q.b."
    assert line_label(ParsedLine("q.b.")) == "q.b."  # nothing else left: the whole text
    assert line_label(ParsedLine("2 di", 2.0, "piece")) == "2 di"


@pytest.mark.parametrize(
    "text",
    [
        "erbette di campo q.b.",
        "Erbette di campo Q.B.",
        "erbette di campo qb",
        "erbette di campo (q.b.)",
        "erbette di campo, q.b.",
        "q.b. erbette di campo",
        "erbette di campo quanto basta",
        "erbette di campo a piacere",
        "erbette di campo to taste",
        "erbette di campo, as needed",
    ],
)
def test_line_label_drops_every_to_taste_marker_of_the_parser(text: str) -> None:
    """FIX-11 (PIANO.md §4.3): the q.b. variants the parser reads (``_QB_RE``) are not
    part of the name of an unrecognized line: same label and key as "erbette di campo"."""
    label = line_label(ParsedLine(text, None, None, None, "q.b."))
    assert item_key(None, label) == item_key(None, "erbette di campo")


def test_line_label_keeps_the_notes_without_the_to_taste_marker() -> None:
    def label(text: str, quantity: float | None = None, unit: str | None = None) -> str:
        return line_label(ParsedLine(text, quantity, unit))

    assert label("erbette di campo (fresche, q.b.)") == "erbette di campo (fresche)"
    assert label("erbette di campo (fresche), q.b.") == "erbette di campo (fresche)"
    assert label("erbette di campo (raccolte)") == "erbette di campo (raccolte)"
    assert label("200 g di erbette di campo, lavate", 200, "g") == "erbette di campo, lavate"
    assert label("200 g di erbette di campo q.b.", 200, "g") == "erbette di campo"
    assert label("un pizzico di erbette di campo", 1, "pinch") == "erbette di campo"


def test_an_unrecognized_item_with_and_without_a_quantity_is_one_entry() -> None:
    """FIX-11: "erbette di campo q.b." and "200 g di erbette di campo" are one product:
    one entry with the 200 g, "q.b." for the first meal and both meals as origins. A
    recognized ingredient is unchanged: its key is the catalog id whatever the text."""
    entries = week(
        meal([("erbette di campo q.b.", None, None, None), ("sale q.b.", None, None, "salt")]),
        meal([("200 g di erbette di campo", 200, "g", None), ("5 g di sale", 5, "g", "salt")]),
    )
    herbs = only(entries, key=item_key(None, "erbette di campo"))
    assert (herbs.label, amounts(herbs), herbs.to_taste, herbs.slot_ids) == (
        "erbette di campo",
        [(200, "g")],
        True,
        (1, 2),
    )
    assert [origin.to_taste for origin in herbs.origins] == [True, False]
    salt = only(entries, key="salt")
    assert (salt.label, amounts(salt), salt.to_taste, salt.slot_ids) == (
        "sale",
        [(5, "g")],
        True,
        (1, 2),
    )
    assert len(entries) == 2


def test_item_key_is_the_ingredient_or_the_normalized_text() -> None:
    assert item_key("basil", "basilico") == "basil"
    assert item_key(None, "Olio  Q.B.") == item_key(None, "olio q.b.")
    assert item_key(None, "Caffè") == "caffe"


# --- conversions, rounding, prefill -----------------------------------------------------


def test_to_product_unit() -> None:
    garlic, celery, basil, coffee, milk, rice = (
        ingredient(i) for i in ("garlic", "celery", "basil", "coffee", "milk", "rice")
    )
    assert to_product_unit(garlic, 2, "clove") == 2
    assert to_product_unit(garlic, 1, "head") is None  # no grams per head
    assert to_product_unit(celery, 1, "head") == 12.5  # 500 g / 40 g
    assert to_product_unit(basil, 1, "bunch") == 30
    assert to_product_unit(basil, 1, "ml") is None  # no density
    assert to_product_unit(coffee, 300, "ml") is None  # T06: coffee in grams, no density
    assert to_product_unit(milk, 103, "g") == pytest.approx(100)
    assert to_product_unit(rice, 2, None) is None  # a bare number of rice: not guessed
    assert to_product_unit(ingredient("lemon"), 2, None) == 2  # a bare number is pieces


def test_round_up_total_and_display_total() -> None:
    assert round_up_total(337, "g") == 340
    assert round_up_total(1234, "g") == 1250
    assert round_up_total(1001, "ml") == 1050
    assert round_up_total(2.1, "tbsp") == 2.5
    assert round_up_total(2.1, "bunch") == 3
    assert round_up_total(2.0000001, "piece") == 2
    assert round_up_total(0.2, None) == 1
    assert round_up_total(0, "g") == 0
    assert display_total(1250, "g") == DisplayQuantity(1.25, "kg", 1)
    assert display_total(2.1, "tbsp") == DisplayQuantity(2.5, "tbsp", 2, "1/2")
    assert display_total(2.2, "piece") == DisplayQuantity(3.0, "piece", 3)
    assert display_total(0, "g") == DisplayQuantity(0.0, "g", 0)


def test_prefill_rounds_to_what_one_buys() -> None:
    rice = prefill_quantity(ingredient("rice"), [Amount(340, "g")])
    assert rice == Prefill(  # "1 kg": the usual package
        IndicativeQuantity(QuantityKind.AMOUNT, DisplayQuantity(1.0, "kg", 1)), 1000, "g"
    )
    pasta = prefill_quantity(ingredient("pasta"), [Amount(700, "g")])
    assert pasta is not None and pasta.amount == 1000  # two packs of 500 g
    cubes = prefill_quantity(ingredient("vegetable_stock_cube"), [Amount(2, "piece")])
    assert cubes == Prefill(packs(1, 10), 10, "piece")
    pine_nuts = prefill_quantity(ingredient("pine_nuts"), [Amount(337, "g")])
    assert pine_nuts == Prefill(
        IndicativeQuantity(QuantityKind.AMOUNT, DisplayQuantity(340.0, "g", 340)), 340.0, "g"
    )
    assert prefill_quantity(ingredient("rice"), []) is None


@given(
    ingredient_id=st.sampled_from(sorted(CATALOG.ingredients)),
    quantity=st.floats(min_value=0.01, max_value=5000, allow_nan=False),
)
def test_prefill_never_proposes_less_than_the_need(ingredient_id: str, quantity: float) -> None:
    """A check-off covers at least the convertible need, and shows something."""
    item = ingredient(ingredient_id)
    need = [Amount(quantity, item.default_unit)]
    prefill = prefill_quantity(item, need)
    assert prefill is not None and prefill.unit == item.default_unit
    assert prefill.shown.display.amount > 0
    if prefill.amount is not None:
        assert prefill.amount >= quantity - 1e-6
    assert indicative_quantity(item, need)


@given(
    quantity=st.floats(min_value=0.001, max_value=100_000, allow_nan=False),
    unit=st.sampled_from(["g", "ml", "tbsp", "tsp", "piece", "bunch", "clove"]),
)
def test_list_totals_are_never_less_than_the_need(quantity: float, unit: str) -> None:
    """The list rounds up (PIANO.md §4.6), the pantry down (FIX-20): never the other way."""
    shown = display_total(quantity, unit)
    assert shown.amount * (1000 if shown.unit in {"kg", "l"} else 1) >= quantity - 1e-6
    assert round_up_total(quantity, unit) >= quantity - 1e-6
    assert not shown.below
