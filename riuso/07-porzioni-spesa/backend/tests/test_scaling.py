"""Portions and scaling (T16, PIANO.md §4.13): domain tests of ``app.domain.scaling``."""

from __future__ import annotations

import dataclasses
import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.catalog import Catalog
from app.domain.ingredient_parser import parse_line
from app.domain.scaling import (
    DEFAULT_SCALE_TYPE,
    SUBLINEAR_EXPONENT,
    AmountSplit,
    DisplayQuantity,
    Rounding,
    ScaleType,
    display_quantity,
    effective_factor,
    round_pieces,
    round_quantity,
    scale_factor,
    scale_line,
    scale_lines,
    scale_quantity,
    scale_type_of,
    split_amount,
)
from app.domain.types import ParsedLine
from app.services.catalog import load_catalog_file


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog_file()


def parsed(text: str, catalog: Catalog) -> ParsedLine:
    return parse_line(text, catalog).line


# --- factor and scale types --------------------------------------------------------------


def test_scale_factor_is_chosen_over_recipe_servings() -> None:
    assert scale_factor(3, 6) == 0.5
    assert scale_factor(8, 4) == 2.0
    assert scale_factor(4, 4) == 1.0


@pytest.mark.parametrize(("servings", "recipe_servings"), [(0, 4), (4, 0), (-1, 4)])
def test_scale_factor_rejects_servings_below_one(servings: int, recipe_servings: int) -> None:
    with pytest.raises(ValueError):
        scale_factor(servings, recipe_servings)


def test_effective_factor_of_every_scale_type() -> None:
    assert effective_factor(ScaleType.LINEAR, 2.0) == 2.0
    assert effective_factor(ScaleType.PIECE, 0.5) == 0.5
    assert effective_factor(ScaleType.TO_TASTE, 3.0) == 1.0
    assert effective_factor(ScaleType.FIXED, 0.25) == 1.0
    # Doubling the servings: about x1.6 (PIANO §4.13).
    assert effective_factor(ScaleType.SUBLINEAR, 2.0) == pytest.approx(2**0.7)
    assert effective_factor(ScaleType.SUBLINEAR, 2.0) == pytest.approx(1.6245, abs=1e-4)
    assert effective_factor(ScaleType.SUBLINEAR, 0.5) == pytest.approx(0.5**SUBLINEAR_EXPONENT)


def test_effective_factor_rejects_non_positive_factors() -> None:
    with pytest.raises(ValueError):
        effective_factor(ScaleType.LINEAR, 0)


def test_scale_type_comes_from_the_catalog(catalog: Catalog) -> None:
    cases = {
        "200 g di spaghetti": ScaleType.LINEAR,
        "3 uova": ScaleType.PIECE,
        "2 spicchi d'aglio": ScaleType.PIECE,
        "1 cucchiaino di cannella": ScaleType.SUBLINEAR,
        "1 foglia di alloro": ScaleType.FIXED,
        "1 pizzico di sale": ScaleType.TO_TASTE,
    }
    for text, expected in cases.items():
        line = parsed(text, catalog)
        assert line.ingredient_id is not None, text
        assert scale_type_of(line, catalog) is expected, text


def test_unmapped_and_unknown_ids_scale_linearly(catalog: Catalog) -> None:
    unmapped = parsed("400 g di pomodori san marzano", catalog)
    assert unmapped.ingredient_id is None
    assert scale_type_of(unmapped, catalog) is DEFAULT_SCALE_TYPE is ScaleType.LINEAR
    gone = ParsedLine("200 g di qualcosa", 200, "g", ingredient_id="no_longer_in_catalog")
    assert scale_type_of(gone, catalog) is ScaleType.LINEAR


def test_a_line_without_quantity_is_to_taste(catalog: Catalog) -> None:
    line = parsed("olio extravergine d'oliva q.b.", catalog)
    assert line.quantity is None
    assert scale_type_of(line, catalog) is ScaleType.TO_TASTE


def test_an_unknown_scale_type_in_a_merged_catalog_is_linear() -> None:
    @dataclasses.dataclass
    class Entry:
        scale_type: str

    class Merged:
        def get(self, ingredient_id: str, /) -> Entry | None:
            return Entry("weird") if ingredient_id == "x" else None

    line = ParsedLine("2 x", 2, "piece", ingredient_id="x")
    assert scale_type_of(line, Merged()) is ScaleType.LINEAR


def test_scale_quantity_keeps_q_b() -> None:
    assert scale_quantity(None, ScaleType.LINEAR, 2.0) is None
    assert scale_quantity(100, ScaleType.LINEAR, 0.5) == 50


# --- one test per scale type (lines of the real catalog) -----------------------------------


def test_linear_multiplies(catalog: Catalog) -> None:
    scaled = scale_line(parsed("500 g di spaghetti", catalog), ScaleType.LINEAR, 0.5)
    assert scaled.quantity == 250
    assert scaled.display == DisplayQuantity(250.0, "g", 250)
    assert scaled.scaled is True


def test_piece_rounds_up_to_a_whole_number_with_the_exact_value(catalog: Catalog) -> None:
    eggs = parse_line("3 uova", catalog).line
    scaled = scale_lines([eggs], catalog, recipe_servings=6, servings=3)[0]
    assert scaled.scale_type is ScaleType.PIECE
    assert scaled.quantity == 1.5  # exact, for the shopping list
    assert scaled.display == DisplayQuantity(2.0, "piece", 2, None, exact=1.5)  # "2 (1,5)"


def test_piece_never_goes_below_one(catalog: Catalog) -> None:
    lemon = parsed("1 limone", catalog)
    scaled = scale_lines([lemon], catalog, recipe_servings=8, servings=1)[0]
    assert scaled.display is not None
    assert scaled.display.amount == 1
    assert scaled.display.exact == 0.125


def test_piece_without_rounding_has_no_exact_note(catalog: Catalog) -> None:
    garlic = parsed("2 spicchi d'aglio", catalog)
    scaled = scale_lines([garlic], catalog, recipe_servings=4, servings=2)[0]
    assert scaled.display == DisplayQuantity(1.0, "clove", 1, None, None)


def test_piece_ingredient_in_grams_is_rounded_like_a_weight(catalog: Catalog) -> None:
    onions = parsed("300 g di cipolle", catalog)
    assert onions.ingredient_id == "onion"
    scaled = scale_lines([onions], catalog, recipe_servings=4, servings=3)[0]
    assert scaled.scale_type is ScaleType.PIECE
    assert scaled.quantity == 225
    assert scaled.display == DisplayQuantity(230.0, "g", 230)


def test_to_taste_is_unchanged(catalog: Catalog) -> None:
    salt = parsed("1 pizzico di sale", catalog)
    scaled = scale_lines([salt], catalog, recipe_servings=2, servings=8)[0]
    assert scaled.factor == 1.0
    assert scaled.quantity == 1
    assert scaled.scaled is False
    qb = scale_lines([parsed("pepe q.b.", catalog)], catalog, 2, 8)[0]
    assert qb.quantity is None and qb.display is None and qb.scaled is False


def test_sublinear_uses_the_exponent(catalog: Catalog) -> None:
    yeast = parsed("10 g di lievito di birra", catalog)
    assert yeast.ingredient_id is not None
    scaled = scale_lines([yeast], catalog, recipe_servings=4, servings=8)[0]
    assert scaled.scale_type is ScaleType.SUBLINEAR
    assert scaled.quantity == pytest.approx(10 * 2**0.7)  # 16.245...
    assert scaled.display == DisplayQuantity(16.0, "g", 16)


def test_fixed_is_unchanged(catalog: Catalog) -> None:
    bay = parsed("1 foglia di alloro", catalog)
    scaled = scale_lines([bay], catalog, recipe_servings=4, servings=12)[0]
    assert scaled.scale_type is ScaleType.FIXED
    assert scaled.quantity == 1
    assert scaled.scaled is False


def test_same_servings_change_nothing(catalog: Catalog) -> None:
    lines = [parsed(t, catalog) for t in ("337 g di farina", "3 uova", "2,6 cucchiai di olio")]
    for scaled in scale_lines(lines, catalog, 4, 4):
        assert scaled.scaled is False
        assert scaled.quantity == scaled.line.quantity
        # Not rounded: shown as written (337 g stays 337 g).
        assert scaled.display is not None
        assert scaled.display.amount == scaled.line.quantity


def test_the_saved_line_is_never_modified(catalog: Catalog) -> None:
    line = parsed("500 g di spaghetti", catalog)
    copy = dataclasses.replace(line)
    scaled = scale_lines([line], catalog, 4, 1)[0]
    assert scaled.line is line
    assert line == copy


# --- readable rounding --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (337, "g", DisplayQuantity(340.0, "g", 340)),  # PIANO §4.13
        (1250, "g", DisplayQuantity(1.25, "kg", 1)),  # PIANO §4.13: 1,25 kg
        (1234, "g", DisplayQuantity(1.25, "kg", 1)),
        (1010, "g", DisplayQuantity(1.0, "kg", 1)),
        (2000, "ml", DisplayQuantity(2.0, "l", 2)),
        (1499, "ml", DisplayQuantity(1.5, "l", 1)),
        (996, "ml", DisplayQuantity(1.0, "l", 1)),
        (75, "g", DisplayQuantity(75.0, "g", 75)),
        (77, "g", DisplayQuantity(75.0, "g", 75)),
        (12.4, "g", DisplayQuantity(12.0, "g", 12)),
        (4.31, "g", DisplayQuantity(4.5, "g", 4)),
        (0.24, "g", DisplayQuantity(0.2, "g", 0)),
        (0.01, "g", DisplayQuantity(0.1, "g", 0)),  # never 0
        (2.6, "tbsp", DisplayQuantity(2.5, "tbsp", 2, "1/2")),  # PIANO §4.13: 2½
        (0.3, "tsp", DisplayQuantity(0.25, "tsp", 0, "1/4")),
        (0.7, "tsp", DisplayQuantity(0.75, "tsp", 0, "3/4")),
        (0.05, "tsp", DisplayQuantity(0.25, "tsp", 0, "1/4")),
        (12.3, "tbsp", DisplayQuantity(12.0, "tbsp", 12)),
        (1.333, "piece", DisplayQuantity(1.5, "piece", 1, "1/2")),
        (0.2, "bunch", DisplayQuantity(0.5, "bunch", 0, "1/2")),
        (11.4, "piece", DisplayQuantity(11.0, "piece", 11)),
        (3, "clove", DisplayQuantity(3.0, "clove", 3)),
        (0, "g", DisplayQuantity(0.0, "g", 0)),
    ],
)
def test_round_to_nearest_readable_value(
    value: float, unit: str, expected: DisplayQuantity
) -> None:
    assert round_quantity(value, unit) == expected


@pytest.mark.parametrize(
    ("value", "unit", "expected_amount", "expected_unit"),
    [
        (337, "g", 340.0, "g"),
        (331, "g", 340.0, "g"),  # up, not nearest
        (1201, "g", 1.25, "kg"),
        (12.1, "g", 13.0, "g"),
        (0.3, "tsp", 0.5, "tsp"),
        (2.1, "tbsp", 2.5, "tbsp"),
        (1.1, "piece", 1.5, "piece"),
        (300.0000001, "g", 300.0, "g"),  # float noise does not jump a step (Lezioni §6.2)
        (0.1 * 3 * 1000, "ml", 300.0, "ml"),
    ],
)
def test_round_up_for_the_shopping_totals(
    value: float, unit: str, expected_amount: float, expected_unit: str
) -> None:
    display = round_quantity(value, unit, Rounding.UP)
    assert (display.amount, display.unit) == (expected_amount, expected_unit)


def test_round_quantity_rejects_negative_values() -> None:
    with pytest.raises(ValueError):
        round_quantity(-1, "g")
    with pytest.raises(ValueError):
        round_pieces(-1)


def test_round_pieces() -> None:
    assert round_pieces(1.5) == DisplayQuantity(2.0, "piece", 2, None, 1.5)
    assert round_pieces(0.2) == DisplayQuantity(1.0, "piece", 1, None, 0.2)
    assert round_pieces(3.0000001) == DisplayQuantity(3.0, "piece", 3, None, None)
    assert round_pieces(0) == DisplayQuantity(1.0, "piece", 1, None, 0.0)


def test_display_quantity_not_scaled_keeps_the_written_value() -> None:
    assert display_quantity(337, "g", ScaleType.LINEAR, scaled=False).amount == 337
    half = display_quantity(0.5, "tsp", ScaleType.TO_TASTE, scaled=False)
    assert (half.whole, half.fraction) == (0, "1/2")


@given(
    value=st.floats(min_value=0.001, max_value=100_000, allow_nan=False),
    unit=st.sampled_from(["g", "ml", "tbsp", "tsp", "piece", "clove", "bunch", "pinch"]),
)
def test_rounding_properties(value: float, unit: str) -> None:
    nearest = round_quantity(value, unit)
    up = round_quantity(value, unit, Rounding.UP)
    scale = 1000 if nearest.unit in {"kg", "l"} else 1
    scale_up = 1000 if up.unit in {"kg", "l"} else 1
    # Never 0 for a positive value; rounding up never goes below the exact value.
    assert nearest.amount > 0
    assert up.amount * scale_up >= value - 1e-6
    # The readable value stays close: within 25%, or the smallest step of the unit.
    smallest = {"g": 0.1, "ml": 0.1, "tbsp": 0.25, "tsp": 0.25}.get(unit, 0.5)
    assert abs(nearest.amount * scale - value) <= max(0.25 * value, smallest) + 1e-6
    assert nearest.whole == math.floor(nearest.amount + 1e-6)


@given(
    quantity=st.floats(min_value=0.1, max_value=5000, allow_nan=False),
    recipe_servings=st.integers(min_value=1, max_value=100),
    servings=st.integers(min_value=1, max_value=100),
    scale_type=st.sampled_from(list(ScaleType)),
)
def test_scaling_never_touches_the_line_and_more_servings_never_less(
    quantity: float, recipe_servings: int, servings: int, scale_type: ScaleType
) -> None:
    line = ParsedLine("x", quantity, "g", ingredient_id="any")
    factor = scale_factor(servings, recipe_servings)
    scaled = scale_line(line, scale_type, factor)
    assert scaled.line is line
    more = scale_line(line, scale_type, scale_factor(servings + 1, recipe_servings))
    assert scaled.quantity is not None and more.quantity is not None
    assert more.quantity >= scaled.quantity
    if scale_type in (ScaleType.TO_TASTE, ScaleType.FIXED):
        assert scaled.quantity == quantity and scaled.scaled is False


# --- amount inside the text ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("300 g di farina 00", AmountSplit("di farina 00", True, False)),
        ("1 kg di patate", AmountSplit("di patate", True, False)),
        ("200g farina", AmountSplit("farina", True, False)),
        ("1.000 g di farina", AmountSplit("di farina", True, False)),
        ("3 uova", AmountSplit("uova", True, True)),
        ("2 uova, sbattute", AmountSplit("uova, sbattute", True, True)),
        ("un uovo", AmountSplit("uovo", True, True)),
        ("un'arancia", AmountSplit("arancia", True, True)),
        ("mezzo limone", AmountSplit("limone", True, True)),
        ("½ cucchiaino di sale", AmountSplit("di sale", True, False)),
        (
            "1 1/2 cucchiai di olio extravergine d'oliva",
            AmountSplit("di olio extravergine d'oliva", True, False),
        ),
        ("2-3 foglie di alloro", AmountSplit("foglie di alloro", True, True)),
        ("1 spicchio d'aglio", AmountSplit("d'aglio", True, False)),
        ("2 confezioni di panna", AmountSplit("confezioni di panna", True, True)),
        ("Spaghetti 320 g", AmountSplit("Spaghetti", False, False)),
        ("Farina 00: 200 g", AmountSplit("Farina 00", False, False)),
        ("Tuorli 6", AmountSplit("Tuorli", False, True)),
        ("Basilico 1 mazzetto", AmountSplit("Basilico", False, False)),
        ("2 cups milk", AmountSplit("milk", True, False)),
        ("- 100 g di burro", AmountSplit("di burro", True, False)),
    ],
)
def test_split_amount(text: str, expected: AmountSplit, catalog: Catalog) -> None:
    line = parsed(text, catalog)
    assert split_amount(text, line.quantity, line.unit) == expected


@pytest.mark.parametrize(
    "text",
    [
        "1 (400 g) lattina di pomodori pelati",  # weight in parentheses wins: 400 g
        "1 confezione (250 g) di panna",
        "una dozzina di uova",
        "1 chili pepper",  # "chili" is not a kilogram here
        "sale q.b.",
        "una noce di burro",
        "Farina 00",
        "2",
    ],
)
def test_split_amount_refuses_what_it_cannot_read_safely(text: str, catalog: Catalog) -> None:
    line = parsed(text, catalog)
    assert split_amount(text, line.quantity, line.unit) is None


def test_split_amount_never_drops_ingredient_words(catalog: Catalog) -> None:
    for text in (
        "300 g di burro di arachidi",
        "Arachidi tostate 50 g",
        "2 cucchiai di latte di mandorla",
    ):
        line = parsed(text, catalog)
        split = split_amount(text, line.quantity, line.unit)
        assert split is not None, text
        for word in ("arachidi", "mandorla", "burro", "latte", "tostate"):
            if word in text.lower():
                assert word in split.label.lower(), text


def test_split_amount_requires_the_parsed_amount() -> None:
    assert split_amount("300 g di farina", 200, "g") is None  # amounts differ
    assert split_amount("300 g di farina", 300, "ml") is None  # units differ
    assert split_amount("300 g di farina", None, None) is None
    assert split_amount("2 pomodori grandi", 2, "g") is None
    assert split_amount("Pomodori 2 grandi", 2, "piece") is None  # "grandi" is not a unit
    assert split_amount("0 g di sale", 0, "g") is None
    assert split_amount("1/0 di sale", 1, "piece") is None
