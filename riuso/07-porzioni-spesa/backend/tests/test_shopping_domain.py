"""Shopping list domain (T24, PIANO.md §4.5): aggregation, purchase units, sections.

The lines go through the real parser (T11) and the real YAML catalog (T05), like the
lines saved in a recipe, then through ``shopping_lines`` (the scaling of T16) and
``aggregate``.
"""

import dataclasses
import datetime as dt
from collections.abc import Sequence

import pytest

from app.domain.catalog import Catalog, Ingredient
from app.domain.ingredient_parser import parse_line
from app.domain.scaling import DisplayQuantity
from app.domain.shopping import (
    CHECK_UNITS,
    FALLBACK_AISLE,
    OPTIONAL_SECTION,
    ItemState,
    Section,
    aggregate,
    carry_over,
    default_from_date,
    display_of,
    item_key,
    item_warnings,
    line_label,
    plan_signature,
    purchase_units,
    round_up_total,
    shopping_lines,
    to_grams,
    unplaced_reasons,
    validate_manual,
    week_bounds,
)
from app.domain.types import ParsedLine, Reason, ShoppingEntry, ShoppingLine
from app.services.catalog import get_catalog

CATALOG = get_catalog()

Meal = tuple[Sequence[str], int, int]  # (lines, recipe servings, servings of the meal)


def meal(texts: Sequence[str], recipe_servings: int = 2, servings: int | None = None) -> Meal:
    return (texts, recipe_servings, recipe_servings if servings is None else servings)


def week(*meals: Meal, catalog: Catalog = CATALOG) -> tuple[ShoppingEntry, ...]:
    lines: list[ShoppingLine] = []
    for slot_id, (texts, recipe_servings, servings) in enumerate(meals, start=1):
        parsed = [parse_line(text, catalog).line for text in texts]
        lines.extend(shopping_lines(slot_id, parsed, catalog, recipe_servings, servings))
    return aggregate(lines, catalog)


def only(entries: Sequence[ShoppingEntry], **match: object) -> ShoppingEntry:
    found = [e for e in entries if all(getattr(e, k) == v for k, v in match.items())]
    assert len(found) == 1, (match, entries)
    return found[0]


def summary(entries: Sequence[ShoppingEntry]) -> list[tuple[str, str, float | None, str | None]]:
    return [(e.section, e.label, e.quantity, e.unit) for e in entries]


# --- acceptance criteria of T24 ---------------------------------------------------------


def test_basil_15_g_plus_10_g_is_one_bunch() -> None:
    entries = week(meal(["15 g di basilico"]), meal(["10 g basilico"]))
    assert summary(entries) == [("buy", "basilico", 1.0, "bunch")]
    basil = entries[0]
    assert basil.ingredient_id == "basil" and basil.aisle == "produce"
    assert basil.from_slots == (1, 2)


def test_rosemary_two_sprigs_is_one_bunch() -> None:
    assert summary(week(meal(["2 rametti di rosmarino"], 4, 2))) == [
        ("buy", "rosmarino", 1.0, "bunch")
    ]


def test_salt_qb_goes_to_check() -> None:
    entries = week(meal(["sale q.b."]))
    assert summary(entries) == [("check", "sale", None, None)]
    assert entries[0].ingredient_id == "salt"


# --- purchase units ---------------------------------------------------------------------


def test_basil_200_g_for_a_pesto_is_seven_bunches() -> None:
    assert summary(week(meal(["200 g di basilico"]))) == [("buy", "basilico", 7.0, "bunch")]


def test_purchase_unit_sums_grams_and_bunches_before_dividing() -> None:
    # 1 bunch (30 g) + 15 g = 45 g → 1.5 bunches → 2.
    assert only(week(meal(["1 mazzetto di basilico"]), meal(["15 g di basilico"]))).quantity == 2.0


def test_every_line_that_cannot_be_converted_adds_one_purchase_unit() -> None:
    # 4 leaves (no weight per piece) + 2 sprigs elsewhere: 2 lines → 2 bunches; 10 g adds 1.
    entries = week(meal(["4 foglie di basilico"]), meal(["5 foglie di basilico", "10 g basilico"]))
    assert summary(entries) == [("buy", "basilico", 3.0, "bunch")]


def test_garlic_without_purchase_unit_grams_is_one_head() -> None:
    entries = week(meal(["2 spicchi d'aglio"], 4, 4), meal(["1 spicchio d'aglio"]))
    assert summary(entries) == [("buy", "aglio", 1.0, "head")]


def test_garlic_heads_written_as_heads_are_counted() -> None:
    entries = week(meal(["2 teste d'aglio"]), meal(["3 spicchi d'aglio"]))
    # 2 heads + cloves (grams, no grams per head) → 3 heads.
    assert summary(entries) == [("buy", "aglio", 3.0, "head")]


def test_purchase_unit_scaled_with_the_exact_quantity_sublinear() -> None:
    # Rosemary is sublinear: 12 g x 2 servings ratio → 12 * 2**0.7 ≈ 19.5 g → 1 bunch
    # (20 g); a linear scaling would give 24 g → 2 bunches.
    assert only(week(meal(["12 g di rosmarino"], 2, 4))).quantity == 1.0


def test_pack_purchase_unit() -> None:
    entries = week(
        meal(["1 bustina di lievito per dolci"]), meal(["1 cubetto di lievito di birra"])
    )
    assert summary(entries) == [
        ("buy", "lievito di birra", 1.0, "pack"),
        ("buy", "lievito per dolci", 1.0, "pack"),
    ]


def test_purchase_units_minimum_one_and_optional_without_quantity() -> None:
    basil = CATALOG.get("basil")
    assert basil is not None
    line = ShoppingLine(slot_id=1, raw_text="basilico", label="basilico", ingredient_id="basil")
    assert purchase_units(basil, [line]) == 1
    tiny = dataclasses.replace(line, quantity=0.1, unit="g")
    assert purchase_units(basil, [tiny]) == 1


def test_celery_stalks_convert_but_a_whole_celery_does_not() -> None:
    # A stalk weighs 40 g (piece_weight_g refers to the default unit, the stalk); a head
    # weighs 500 g. "1 sedano" (a piece) cannot be converted: +1 head.
    assert only(week(meal(["2 coste di sedano"]))).quantity == 1.0
    assert only(week(meal(["2 coste di sedano"]), meal(["1 sedano"]))).quantity == 2.0


# --- normalized quantities --------------------------------------------------------------


def test_totals_rounded_up_not_each_line() -> None:
    # 41 g of rice for 4, seven meals of 1 serving: 10.25 g each. Rounding each line up
    # (11 g) would give 77 g → 80 g; the exact total (71.75 g) rounded up is 75 g.
    entries = week(*[meal(["41 g di riso"], 4, 1)] * 7)
    assert summary(entries) == [("buy", "riso", 75.0, "g")]
    assert only(entries).from_slots == (1, 2, 3, 4, 5, 6, 7)


def test_readable_round_up_of_large_totals() -> None:
    assert only(week(meal(["1 kg patate", "337 g patate"]))).quantity == 1350.0
    assert only(week(meal(["337 g patate"]))).quantity == 340.0


def test_eggs_become_pieces_rounded_to_whole_packages() -> None:
    assert summary(week(meal(["3 uova", "2 tuorli"], 4, 4))) == [("buy", "uovo", 6.0, "piece")]
    assert only(week(meal(["7 uova"]))).quantity == 12.0
    # 100 g of eggs (55 g each) + 1 egg = 2.8 pieces → 3 → one box of 6.
    assert only(week(meal(["100 g di uova", "1 uovo"]))).quantity == 6.0


def test_eggs_scaled_exact_then_rounded() -> None:
    # 3 eggs for 4, 2 meals of 1 serving: 0.75 + 0.75 = 1.5 → 2 → 6 (box).
    assert only(week(meal(["3 uova"], 4, 1), meal(["3 uova"], 4, 1))).quantity == 6.0


def test_counted_ingredient_grams_become_pieces() -> None:
    # Onion counted in pieces (150 g each): 1 + 200 g → 2.33 → 3 onions.
    assert summary(week(meal(["1 cipolla", "200 g cipolla"]))) == [("buy", "cipolla", 3.0, "piece")]


def test_pieces_become_grams_only_if_grams_are_there() -> None:
    both = week(meal(["2 pomodori", "300 g di pomodori"]))
    assert summary(both) == [("buy", "pomodoro", 600.0, "g")]
    pieces = week(meal(["3 pomodori"]))
    assert summary(pieces) == [("buy", "pomodoro", 3.0, "piece")]


def test_volume_and_weight_meet_through_the_density_towards_the_default_unit() -> None:
    entries = week(meal(["200 ml di latte", "100 g di latte"]))
    # milk counted in ml: 100 g / 1.03 = 97.1 ml → 297.1 → 300 ml.
    assert summary(entries) == [("buy", "latte", 300.0, "ml")]
    flour = week(meal(["1 cucchiaio di farina", "300 g di farina"]))
    # 15 ml * 0.53 = 7.95 g + 300 → 310 g.
    assert summary(flour) == [("buy", "farina 00", 310.0, "g")]
    oil = week(
        meal(["2 cucchiai di olio extravergine d'oliva", "10 g di olio extravergine d'oliva"])
    )
    # oil counted in ml: 30 ml + 10 / 0.92 = 40.9 → 41 ml.
    assert summary(oil) == [("buy", "olio extravergine d'oliva", 41.0, "ml")]


def test_spoons_stay_spoons_without_density() -> None:
    assert summary(week(meal(["1 cucchiaino di paprika"]), meal(["1 cucchiaino di paprika"]))) == [
        ("buy", "paprika", 2.0, "tsp")
    ]


def test_incompatible_units_stay_separate() -> None:
    # Paprika has no density: grams and teaspoons cannot be summed, nothing is guessed.
    entries = week(meal(["1 cucchiaino di paprika", "2 g di paprika"]))
    assert summary(entries) == [("buy", "paprika", 2.0, "g"), ("buy", "paprika", 1.0, "tsp")]
    assert len({e.key for e in entries}) == 2


def test_spoons_and_ml_without_density_give_ml() -> None:
    line = ShoppingLine(1, "x", "x", "paprika", 5.0, "ml")
    spoon = ShoppingLine(1, "x", "x", "paprika", 1.0, "tsp")
    assert summary(aggregate([line, spoon], CATALOG)) == [("buy", "paprika", 2.0, "tsp")]


def test_spoons_of_an_ingredient_without_density_measured_in_grams() -> None:
    # An entry measured in grams without density: spoons stay tablespoons.
    entry = CATALOG.get("basil")
    assert entry is not None
    fake = dataclasses.replace(entry, purchase_unit=None, purchase_unit_g=None)
    catalog = _with(fake)
    lines = [
        ShoppingLine(1, "x", "x", "basil", 1.0, "tsp"),
        ShoppingLine(1, "x", "x", "basil", 1.0, "tbsp"),
    ]
    assert summary(aggregate(lines, catalog)) == [("buy", "basilico", 1.5, "tbsp")]
    with_ml = [*lines, ShoppingLine(1, "x", "x", "basil", 10.0, "ml")]
    assert summary(aggregate(with_ml, catalog)) == [("buy", "basilico", 30.0, "ml")]


def test_weight_converted_to_volume_for_an_ingredient_measured_in_ml() -> None:
    entries = week(meal(["10 g di olio extravergine d'oliva"]))
    assert summary(entries) == [("buy", "olio extravergine d'oliva", 11.0, "ml")]


def test_count_without_unit_and_zero_quantities() -> None:
    line = ShoppingLine(1, "x", "x", "rice", 2.0, None)
    zero = ShoppingLine(1, "y", "y", "rice", 0.0, "g")
    entries = aggregate([line, zero], CATALOG)
    assert summary(entries) == [("buy", "riso", 2.0, None), ("buy", "riso", 0.0, "g")]


# --- "Controlla di avere" ---------------------------------------------------------------


def test_check_once_per_ingredient_across_meals() -> None:
    entries = week(meal(["sale q.b.", "pepe nero q.b."]), meal(["sale", "sale q.b."]))
    assert summary(entries) == [("check", "pepe nero", None, None), ("check", "sale", None, None)]
    assert only(entries, label="sale").from_slots == (1, 2)


def test_no_check_for_an_ingredient_that_is_bought() -> None:
    entries = week(meal(["sale q.b."]), meal(["200 g di sale grosso"]))
    assert summary(entries) == [("buy", "sale", 200.0, "g")]


def test_pinch_goes_to_check_decision_d32() -> None:
    assert "pinch" in CHECK_UNITS
    entries = week(meal(["un pizzico di sale", "1 pizzico di noce moscata"]))
    assert summary(entries) == [
        ("check", "noce moscata", None, None),
        ("check", "sale", None, None),
    ]


# --- optional ingredients (D4 (c)) ------------------------------------------------------


def test_optional_ingredients_in_their_own_section() -> None:
    assert OPTIONAL_SECTION is Section.OPTIONAL
    entries = week(
        meal(["30 g di pinoli (facoltativo)", "20 g di parmigiano grattugiato (facoltativo)"]),
        meal(["30 g di pinoli"]),
    )
    assert summary(entries) == [
        ("buy", "pinoli", 30.0, "g"),
        ("optional", "parmigiano reggiano", 20.0, "g"),
        ("optional", "pinoli", 30.0, "g"),
    ]


def test_optional_without_quantity() -> None:
    entries = week(meal(["pinoli (facoltativo)", "basilico (facoltativo)"]))
    assert summary(entries) == [
        ("optional", "basilico", 1.0, "bunch"),
        ("optional", "pinoli", None, None),
    ]
    mixed = week(meal(["pinoli (facoltativo)", "30 g di pinoli (facoltativo)"]))
    assert summary(mixed) == [("optional", "pinoli", 30.0, "g")]


def test_optional_section_can_be_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.domain.shopping as shopping

    monkeypatch.setattr(shopping, "OPTIONAL_SECTION", None)
    assert week(meal(["30 g di pinoli (facoltativo)"])) == ()
    monkeypatch.setattr(shopping, "OPTIONAL_SECTION", Section.BUY)
    assert summary(week(meal(["30 g di pinoli (facoltativo)"]))) == [("buy", "pinoli", 30.0, "g")]


# --- lines that are not recognized ------------------------------------------------------


def test_unmapped_lines_never_disappear_and_keep_their_text() -> None:
    entries = week(
        meal(["pomodori san marzano 400 g"], 4, 2),
        meal(["400 g di pomodori san marzano"], 4, 4),
        meal(["1 lattina di pomodori san marzano"], 4, 4),
        meal(["olio q.b.", "farina di grillo"]),
    )
    assert summary(entries) == [
        ("buy", "lattina di pomodori san marzano", 1.0, "piece"),
        ("buy", "pomodori san marzano", 600.0, "g"),
        ("check", "farina di grillo", None, None),
        ("check", "olio q.b.", None, None),
    ]
    assert all(e.ingredient_id is None and e.aisle == FALLBACK_AISLE for e in entries)
    assert only(entries, label="pomodori san marzano").from_slots == (1, 2)


def test_unmapped_lines_are_summed_only_with_the_same_text_and_unit() -> None:
    entries = week(meal(["200 g di farina di grillo", "100 ml di farina di grillo"]))
    assert summary(entries) == [
        ("buy", "farina di grillo", 200.0, "g"),
        ("buy", "farina di grillo", 100.0, "ml"),
    ]


def test_unmapped_optional_without_quantity() -> None:
    entries = week(meal(["curry (facoltativo)"]))
    assert summary(entries) == [("optional", "curry (facoltativo)", None, None)]


def test_line_pointing_to_an_id_no_longer_in_the_catalog_is_treated_as_unmapped() -> None:
    line = ParsedLine("200 g di qualcosa", 200.0, "g", "no_longer_there")
    entries = aggregate(shopping_lines(5, [line], CATALOG, 2, 2), CATALOG)
    assert summary(entries) == [("buy", "qualcosa", 200.0, "g")]
    assert entries[0].ingredient_id is None and entries[0].from_slots == (5,)


def test_line_label() -> None:
    assert line_label(ParsedLine("400 g di pomodori", 400.0, "g")) == "pomodori"
    assert line_label(ParsedLine("200 g d'uva", 200.0, "g")) == "uva"
    assert line_label(ParsedLine("Spaghetti 320 g", 320.0, "g")) == "Spaghetti"
    # Ambiguous amount: the whole text.
    assert line_label(ParsedLine("1 (400 g) lattina", 400.0, "g")) == "1 (400 g) lattina"
    assert line_label(ParsedLine("olio  q.b.")) == "olio q.b."
    # "di" alone is never dropped down to an empty label.
    assert line_label(ParsedLine("2 di", 2.0, "piece")) == "2 di"


# --- regeneration, staleness ------------------------------------------------------------


def test_item_key_uses_ingredient_or_normalized_text() -> None:
    assert item_key("buy", "basil", "basilico", "bunch") == "buy|id:basil|bunch"
    assert item_key("check", None, "Olio  Q.B.", None) == item_key("check", None, "olio q.b.", None)
    assert item_key("buy", None, "Caffè", "g") == "buy|text:caffe|g"


def test_checks_survive_regeneration_by_key() -> None:
    first = week(meal(["15 g di basilico", "sale q.b.", "200 g di riso"]))
    states = {
        e.key: ItemState(checked=e.label in {"basilico", "sale"}, quantity=e.quantity)
        for e in first
    }
    states[only(first, label="sale").key] = ItemState(checked=True, cleared=True)
    second = week(meal(["15 g di basilico", "sale q.b.", "200 g di riso"]), meal(["100 g di riso"]))
    kept = {e.label: s for e, s in carry_over(states.items(), second)}
    assert kept["basilico"] == ItemState(checked=True)
    assert kept["sale"] == ItemState(checked=True, cleared=True)
    assert kept["riso"] == ItemState()


def test_carry_over_duplicate_keys_checked_wins() -> None:
    entry = only(week(meal(["15 g di basilico"])))
    old = [(entry.key, ItemState(checked=True, quantity=1)), (entry.key, ItemState(quantity=1))]
    assert carry_over(old, [entry]) == [(entry, ItemState(checked=True))]
    assert carry_over(list(reversed(old)), [entry]) == [(entry, ItemState(checked=True))]


def test_a_check_is_dropped_when_more_is_needed() -> None:
    """Riso 200 g checked (or cleared), then the plan needs 500 g: back to buy, whole."""
    rice = only(week(meal(["200 g di riso"])))
    more = only(week(meal(["200 g di riso"]), meal(["300 g di riso"])))
    less = only(week(meal(["100 g di riso"])))
    for done in (ItemState(checked=True, quantity=200), ItemState(True, True, 200)):
        assert carry_over([(rice.key, done)], [more]) == [(more, ItemState())]
        assert more.quantity == 500
        # Same or less: the check (and "svuota spuntati") stays.
        same = ItemState(checked=done.checked, cleared=done.cleared)
        assert carry_over([(rice.key, done)], [rice]) == [(rice, same)]
        assert carry_over([(rice.key, done)], [less]) == [(less, same)]


def test_a_check_is_dropped_when_unit_or_section_changes() -> None:
    nuts = only(week(meal(["pinoli (facoltativo)"])))
    bought = only(week(meal(["30 g di pinoli"])))
    assert (nuts.section, bought.section) == ("optional", "buy")
    done = ItemState(checked=True, cleared=True, quantity=nuts.quantity)
    assert carry_over([(nuts.key, done)], [bought]) == [(bought, ItemState())]
    grams = only(week(meal(["200 g di riso"])))
    assert grams.unit == "g"
    pieces = grams.key.replace("|g", "|piece")
    assert carry_over([(pieces, ItemState(True, True, 1))], [grams]) == [(grams, ItemState())]
    # An optional line without a quantity that now has one: more to buy.
    optional = only(week(meal(["30 g di pinoli (facoltativo)"])))
    assert optional.section == "optional"
    assert carry_over([(optional.key, ItemState(True, True, None))], [optional]) == [
        (optional, ItemState())
    ]


def test_plan_signature() -> None:
    assert plan_signature([("a", 1.0000001), ("b", None)]) == plan_signature(
        [("b", None), ("a", 1.0)]
    )
    assert plan_signature([("a", 1.0)]) != plan_signature([("a", 2.0)])


# --- dates ------------------------------------------------------------------------------


def test_week_bounds_and_default_from_date() -> None:
    thursday = dt.date(2026, 12, 10)
    monday, sunday = week_bounds(thursday)
    assert (monday, sunday) == (dt.date(2026, 12, 7), dt.date(2026, 12, 13))
    assert default_from_date(monday, thursday) == thursday  # current week: today
    assert default_from_date(monday, dt.date(2026, 12, 13)) == dt.date(2026, 12, 13)
    assert default_from_date(dt.date(2026, 12, 14), thursday) == dt.date(2026, 12, 14)  # future
    assert default_from_date(dt.date(2026, 11, 30), thursday) == dt.date(2026, 11, 30)  # past


# --- manual items -----------------------------------------------------------------------


def test_validate_manual() -> None:
    item, errors = validate_manual("  carta   forno ", None, None)
    assert errors == [] and item is not None and item.label == "carta forno"
    item, errors = validate_manual("latte", 2, "piece")
    assert errors == [] and item is not None and item.quantity == 2
    _, errors = validate_manual("   ", 0, "spoon")
    assert [(e.field, e.code) for e in errors] == [
        ("label", "required"),
        ("quantity", "out_of_range"),
        ("unit", "invalid_choice"),
    ]
    _, errors = validate_manual("x" * 201, float("inf"), "g")
    assert [(e.field, e.code) for e in errors] == [
        ("label", "too_long"),
        ("quantity", "out_of_range"),
    ]
    _, errors = validate_manual("latte", None, "ml")
    assert [(e.field, e.code) for e in errors] == [("unit", "quantity_required")]


# --- warnings on the items (PIANO §1) ---------------------------------------------------


def test_item_warnings_only_for_the_ingredient_once() -> None:
    omit = Reason("omit_optional", 2, "pine_nuts", {"cause": "allergen", "person_name": "Marco"})
    other = Reason("omit_optional", 2, "parmigiano_reggiano", {"cause": "diet"})
    by_slot = {1: [omit, other], 2: [omit], 3: [omit]}
    assert item_warnings("pine_nuts", (1, 2), by_slot) == (omit,)
    assert item_warnings("pine_nuts", (4,), by_slot) == ()
    assert item_warnings(None, (1,), by_slot) == ()


# --- conversions and display ------------------------------------------------------------


def test_to_grams() -> None:
    sugar, garlic, basil = (CATALOG.get(i) for i in ("sugar", "garlic", "basil"))
    assert sugar is not None and garlic is not None and basil is not None
    assert to_grams(sugar, 2, "tbsp") == pytest.approx(25.5)
    assert to_grams(garlic, 2, "clove") == 10
    assert to_grams(garlic, 1, "piece") is None
    assert to_grams(basil, 1, "bunch") == 30
    assert to_grams(basil, 1, "ml") is None
    assert to_grams(basil, 1, None) is None


def test_round_up_total() -> None:
    assert round_up_total(337, "g") == 340
    assert round_up_total(1234, "g") == 1250
    assert round_up_total(1001, "ml") == 1050
    assert round_up_total(2.1, "tbsp") == 2.5
    assert round_up_total(2.1, "bunch") == 3
    assert round_up_total(2.0000001, "piece") == 2
    assert round_up_total(0.2, None) == 1
    assert round_up_total(0, "g") == 0


def test_display_of() -> None:
    assert display_of(None, None) is None
    assert display_of(1250, "g") == DisplayQuantity(1.25, "kg", 1)
    assert display_of(2.5, "tbsp") == DisplayQuantity(2.5, "tbsp", 2, "1/2")
    assert display_of(3, "bunch") == DisplayQuantity(3.0, "bunch", 3)
    assert display_of(0, "g") == DisplayQuantity(0.0, "g", 0)
    assert display_of(2, None) == DisplayQuantity(2.0, "piece", 2)
    assert display_of(4, "kg") == DisplayQuantity(4.0, "kg", 4)


def _with(entry: Ingredient) -> Catalog:
    ingredients = dict(CATALOG.ingredients)
    ingredients[entry.id] = entry
    return Catalog(ingredients=ingredients, terms=CATALOG.terms, version="test")


# --- the meals an item comes from are never lost (D33: notes reach an item) ---------------


def test_absorbed_check_line_gives_its_meal_to_the_bought_item() -> None:
    """Meal 1 uses "parmigiano q.b.", meal 2 buys 50 g: one item, from both meals."""
    entries = week(meal(["parmigiano reggiano q.b."]), meal(["50 g di parmigiano reggiano"]))
    cheese = only(entries, ingredient_id="parmigiano_reggiano")
    assert (cheese.section, cheese.from_slots) == ("buy", (1, 2))


def test_absorbed_check_line_reaches_every_bought_unit() -> None:
    """Paprika bought in teaspoons and in grams (no density): the q.b. meal is on both."""
    entries = week(
        meal(["1 cucchiaino di paprika"]), meal(["5 g di paprika"]), meal(["paprika q.b."])
    )
    paprika = [e for e in entries if e.ingredient_id == "paprika"]
    assert {(e.section, e.unit) for e in paprika} == {("buy", "tsp"), ("buy", "g")}
    assert all(3 in e.from_slots for e in paprika), paprika


def test_purchase_unit_sum_keeps_every_meal() -> None:
    basil = only(week(meal(["15 g di basilico"]), meal(["10 g di basilico"])))
    assert (basil.quantity, basil.unit, basil.from_slots) == (1, "bunch", (1, 2))


def test_unrecognized_lines_keep_their_meals() -> None:
    entries = week(
        meal(["100 g di farina di grillo"]),
        meal(["50 g di farina di grillo"]),
        meal(["2 cucchiai di farina di grillo"]),
    )
    grams = only(entries, label="farina di grillo", unit="g")
    spoons = only(entries, label="farina di grillo", unit="tbsp")
    assert (grams.quantity, grams.from_slots) == (150, (1, 2))
    assert spoons.from_slots == (3,)


def test_optional_line_is_not_absorbed_by_a_bought_line() -> None:
    entries = week(meal(["30 g di pinoli (facoltativo)"]), meal(["30 g di pinoli"]))
    assert only(entries, section="optional").from_slots == (1,)
    assert only(entries, section="buy").from_slots == (2,)


def test_notes_of_an_absorbed_meal_reach_the_bought_item() -> None:
    entries = week(meal(["parmigiano reggiano q.b."]), meal(["50 g di parmigiano reggiano"]))
    cheese = only(entries, ingredient_id="parmigiano_reggiano")
    block = Reason("allergen", person_id=2, ingredient_id="parmigiano_reggiano")
    assert item_warnings(cheese.ingredient_id, cheese.from_slots, {1: [block]}) == (block,)


def test_unplaced_reasons_of_flagged_meals() -> None:
    cheese = Reason("allergen", person_id=2, ingredient_id="parmigiano_reggiano")
    unmapped = Reason("unmapped_ingredient", person_id=None, ingredient_id=None)
    eggs = Reason("allergen", person_id=2, ingredient_id="egg")
    flagged = {1: (cheese, unmapped, eggs), 2: (), 3: (eggs,)}
    # The cheese item of meal 1 is visible; no item for the eggs; meal 3 has no item.
    left = unplaced_reasons(flagged, [("parmigiano_reggiano", (1, 4)), (None, (1,))])
    assert left == {1: (unmapped, eggs), 2: (), 3: (eggs,)}
    # Every reason on a visible item: nothing left (a meal without reasons stays).
    assert unplaced_reasons({1: (cheese,), 2: ()}, [("parmigiano_reggiano", (1,))]) == {2: ()}
    # The same ingredient from another meal does not place this meal's reason.
    assert unplaced_reasons({1: (cheese,)}, [("parmigiano_reggiano", (2,))]) == {1: (cheese,)}
