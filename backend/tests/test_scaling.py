"""Portions and scaling (T08, PIANO.md §4.3): domain tests of ``app.domain.scaling``.

The lines are built by hand as the parser (T07) would produce them: this module never
imports the parser. The scale types come from the real catalog (T06).
"""

from __future__ import annotations

import dataclasses
import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.scaling import (
    DEFAULT_SCALE_TYPE,
    SUBLINEAR_EXPONENT,
    AmountSplit,
    DisplayQuantity,
    Rounding,
    ScaleType,
    display_quantity,
    effective_factor,
    preview_quantity,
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
from app.services.catalog import get_catalog

CATALOG = get_catalog()


def line(
    text: str, quantity: float | None = None, unit: str | None = None, ingredient: str | None = None
) -> ParsedLine:
    note = "q.b." if quantity is None else ""
    return ParsedLine(text, quantity, unit, ingredient_id=ingredient, note=note)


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
    # Doubling the servings: about x1.6 (Lezioni §6.2, factor ** 0.7).
    assert effective_factor(ScaleType.SUBLINEAR, 2.0) == pytest.approx(1.6245, abs=1e-4)
    assert effective_factor(ScaleType.SUBLINEAR, 0.5) == pytest.approx(0.5**SUBLINEAR_EXPONENT)
    with pytest.raises(ValueError):
        effective_factor(ScaleType.LINEAR, 0)


def test_scale_type_comes_from_the_v3_catalog() -> None:
    cases = {
        ("200 g di spaghetti", 200, "g", "spaghetti"): ScaleType.LINEAR,
        ("3 uova", 3, "piece", "egg"): ScaleType.PIECE,
        ("2 spicchi d'aglio", 2, "piece", "garlic"): ScaleType.PIECE,
        ("1 cucchiaino di cannella", 1, "tsp", "cinnamon"): ScaleType.SUBLINEAR,
        ("1 foglia di alloro", 1, "piece", "bay_leaf"): ScaleType.FIXED,
        ("1 pizzico di sale", 1, "pinch", "salt"): ScaleType.TO_TASTE,
    }
    for (text, quantity, unit, ingredient), expected in cases.items():
        assert scale_type_of(line(text, quantity, unit, ingredient), CATALOG) is expected, text


def test_unmapped_unknown_and_q_b_lines() -> None:
    unmapped = line("400 g di farina di grillo", 400, "g")
    assert scale_type_of(unmapped, CATALOG) is DEFAULT_SCALE_TYPE is ScaleType.LINEAR
    gone = line("200 g di qualcosa", 200, "g", "no_longer_in_catalog")
    assert scale_type_of(gone, CATALOG) is ScaleType.LINEAR
    qb = line("olio extravergine d'oliva q.b.", ingredient="olive_oil")
    assert scale_type_of(qb, CATALOG) is ScaleType.TO_TASTE
    assert scale_quantity(None, ScaleType.LINEAR, 2.0) is None


def test_an_unknown_scale_type_in_a_fake_catalog_is_linear() -> None:
    @dataclasses.dataclass
    class Entry:
        scale_type: str

    class Fake:
        def get(self, ingredient_id: str, /) -> Entry | None:
            return Entry("weird") if ingredient_id == "x" else None

    assert scale_type_of(line("2 x", 2, "piece", "x"), Fake()) is ScaleType.LINEAR


# --- one test per scale type ---------------------------------------------------------------


def test_linear_multiplies() -> None:
    scaled = scale_lines([line("500 g di spaghetti", 500, "g", "spaghetti")], CATALOG, 4, 2)[0]
    assert scaled.scale_type is ScaleType.LINEAR
    assert scaled.quantity == 250
    assert scaled.display == DisplayQuantity(250.0, "g", 250)
    assert scaled.scaled is True


def test_piece_rounds_up_to_a_whole_number_with_the_exact_value() -> None:
    eggs = line("3 uova", 3, "piece", "egg")
    scaled = scale_lines([eggs], CATALOG, recipe_servings=6, servings=3)[0]
    assert scaled.scale_type is ScaleType.PIECE
    assert scaled.quantity == 1.5  # exact, for the shopping list
    assert scaled.display == DisplayQuantity(2.0, "piece", 2, None, exact=1.5)  # "2 (1,5)"


def test_piece_never_goes_below_one() -> None:
    lemon = line("1 limone", 1, "piece", "lemon")
    scaled = scale_lines([lemon], CATALOG, recipe_servings=8, servings=1)[0]
    assert scaled.display == DisplayQuantity(1.0, "piece", 1, None, 0.125)


def test_piece_in_cloves_without_rounding_has_no_exact_note() -> None:
    garlic = line("2 spicchi d'aglio", 2, "clove", "garlic")
    scaled = scale_lines([garlic], CATALOG, recipe_servings=4, servings=2)[0]
    assert scaled.display == DisplayQuantity(1.0, "clove", 1, None, None)


def test_piece_ingredient_in_grams_is_rounded_like_a_weight() -> None:
    onions = line("300 g di cipolle", 300, "g", "onion")
    scaled = scale_lines([onions], CATALOG, recipe_servings=4, servings=3)[0]
    assert scaled.scale_type is ScaleType.PIECE
    assert scaled.quantity == 225
    assert scaled.display == DisplayQuantity(230.0, "g", 230)


def test_to_taste_is_unchanged() -> None:
    salt = scale_lines([line("1 pizzico di sale", 1, "pinch", "salt")], CATALOG, 2, 8)[0]
    assert (salt.factor, salt.quantity, salt.scaled) == (1.0, 1, False)
    qb = scale_lines([line("pepe q.b.", ingredient="black_pepper")], CATALOG, 2, 8)[0]
    assert qb.quantity is None and qb.display is None and qb.scaled is False


def test_sublinear_uses_the_exponent() -> None:
    yeast = line("10 g di lievito di birra", 10, "g", "yeast")
    scaled = scale_lines([yeast], CATALOG, recipe_servings=4, servings=8)[0]
    assert scaled.scale_type is ScaleType.SUBLINEAR
    assert scaled.quantity == pytest.approx(10 * 2**0.7)  # 16.245...
    assert scaled.display == DisplayQuantity(16.0, "g", 16)


def test_fixed_is_unchanged() -> None:
    bay = line("1 foglia di alloro", 1, "piece", "bay_leaf")
    scaled = scale_lines([bay], CATALOG, recipe_servings=4, servings=12)[0]
    assert scaled.scale_type is ScaleType.FIXED
    assert (scaled.quantity, scaled.scaled) == (1, False)


def test_same_servings_change_nothing_and_show_the_written_value() -> None:
    lines = [
        line("337 g di farina", 337, "g", "flour"),
        line("3 uova", 3, "piece", "egg"),
        line("2,6 cucchiai di olio", 2.6, "tbsp", "olive_oil"),
    ]
    for scaled in scale_lines(lines, CATALOG, 4, 4):
        assert scaled.scaled is False
        assert scaled.quantity == scaled.line.quantity
        assert scaled.display is not None
        assert scaled.display.amount == scaled.line.quantity  # 337 g stays 337 g


def test_the_saved_line_is_never_modified() -> None:
    original = line("500 g di spaghetti", 500, "g", "spaghetti")
    copy = dataclasses.replace(original)
    scaled = scale_lines([original], CATALOG, 4, 1)[0]
    assert scaled.line is original
    assert original == copy


# --- readable rounding --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (337, "g", DisplayQuantity(340.0, "g", 340)),  # PIANO §4.3
        (1250, "g", DisplayQuantity(1.25, "kg", 1)),
        (1234, "g", DisplayQuantity(1.25, "kg", 1)),
        (1010, "g", DisplayQuantity(1.0, "kg", 1)),
        (2000, "ml", DisplayQuantity(2.0, "l", 2)),
        (1499, "ml", DisplayQuantity(1.5, "l", 1)),
        (996, "ml", DisplayQuantity(1.0, "l", 1)),
        (77, "g", DisplayQuantity(75.0, "g", 75)),
        (12.4, "g", DisplayQuantity(12.0, "g", 12)),
        (4.31, "g", DisplayQuantity(4.5, "g", 4)),
        (0.24, "g", DisplayQuantity(0.2, "g", 0)),
        (0.01, "g", DisplayQuantity(0.1, "g", 0)),  # never 0
        (2.6, "tbsp", DisplayQuantity(2.5, "tbsp", 2, "1/2")),  # PIANO §4.3: 2½
        (0.3, "tsp", DisplayQuantity(0.25, "tsp", 0, "1/4")),
        (0.7, "tsp", DisplayQuantity(0.75, "tsp", 0, "3/4")),
        (0.05, "tsp", DisplayQuantity(0.25, "tsp", 0, "1/4")),
        (12.3, "tbsp", DisplayQuantity(12.0, "tbsp", 12)),
        (1.333, "piece", DisplayQuantity(1.5, "piece", 1, "1/2")),
        (0.2, "bunch", DisplayQuantity(0.5, "bunch", 0, "1/2")),
        (11.4, "piece", DisplayQuantity(11.0, "piece", 11)),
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


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (136, "g", DisplayQuantity(130.0, "g", 130)),  # final check (FIX-20): not 140
        (425, "ml", DisplayQuantity(420.0, "ml", 420)),  # final check (FIX-20): not 430
        (337, "g", DisplayQuantity(330.0, "g", 330)),
        (1049, "g", DisplayQuantity(1.0, "kg", 1)),
        (999.9, "ml", DisplayQuantity(990.0, "ml", 990)),
        (77, "g", DisplayQuantity(75.0, "g", 75)),
        (4.31, "g", DisplayQuantity(4.0, "g", 4)),
        (0.29, "g", DisplayQuantity(0.2, "g", 0)),
        (2.7, "piece", DisplayQuantity(2.5, "piece", 2, "1/2")),
        (0.9, "tbsp", DisplayQuantity(0.75, "tbsp", 0, "3/4")),
        (540.0000000000001, "g", DisplayQuantity(540.0, "g", 540)),
        (539.9999999, "g", DisplayQuantity(540.0, "g", 540)),  # float noise, not 530
        # Below the first step: the first step, marked "less than", never 0.
        (0.3, "piece", DisplayQuantity(0.5, "piece", 0, "1/2", below=True)),
        (0.05, "g", DisplayQuantity(0.1, "g", 0, below=True)),
        (0.1, "tsp", DisplayQuantity(0.25, "tsp", 0, "1/4", below=True)),
        (0, "g", DisplayQuantity(0.0, "g", 0)),
    ],
)
def test_round_down_for_the_pantry_estimate(
    value: float, unit: str, expected: DisplayQuantity
) -> None:
    assert round_quantity(value, unit, Rounding.DOWN) == expected


def test_round_pieces_and_negative_values() -> None:
    assert round_pieces(1.5) == DisplayQuantity(2.0, "piece", 2, None, 1.5)
    assert round_pieces(0.2) == DisplayQuantity(1.0, "piece", 1, None, 0.2)
    assert round_pieces(3.0000001) == DisplayQuantity(3.0, "piece", 3, None, None)
    with pytest.raises(ValueError):
        round_quantity(-1, "g")
    with pytest.raises(ValueError):
        round_pieces(-1)


def test_display_quantity_not_scaled_keeps_the_written_value() -> None:
    assert display_quantity(337, "g", ScaleType.LINEAR, scaled=False).amount == 337
    half = display_quantity(0.5, "tsp", ScaleType.TO_TASTE, scaled=False)
    assert (half.whole, half.fraction) == (0, "1/2")


@pytest.mark.parametrize(
    ("quantity", "unit", "expected"),
    [
        # US measures converted exactly by the parser (FIX-26, fixture Budget Bytes).
        (453.6, "g", DisplayQuantity(450.0, "g", 450)),  # 1 lb
        (425.25, "g", DisplayQuantity(430.0, "g", 430)),  # 15 oz
        (226.8, "g", DisplayQuantity(230.0, "g", 230)),  # 8 oz
        (236.6, "ml", DisplayQuantity(240.0, "ml", 240)),  # 8 fl oz
        (1360.8, "g", DisplayQuantity(1.35, "kg", 1)),  # 3 lb
        (480, "ml", DisplayQuantity(480.0, "ml", 480)),  # already readable: unchanged
        (1.5, "tbsp", DisplayQuantity(1.5, "tbsp", 1, "1/2")),
        (1.5, "piece", DisplayQuantity(1.5, "piece", 1, "1/2")),  # as written, not "2 (1,5)"
        (3, None, DisplayQuantity(3.0, "piece", 3)),  # a number alone counts pieces
    ],
)
def test_preview_quantity_is_rounded_like_the_recipe_page(
    quantity: float, unit: str | None, expected: DisplayQuantity
) -> None:
    assert preview_quantity(quantity, unit) == expected


@given(
    value=st.floats(min_value=0.001, max_value=100_000, allow_nan=False),
    unit=st.sampled_from(["g", "ml", "tbsp", "tsp", "piece", "clove", "bunch", "pinch"]),
)
def test_rounding_properties(value: float, unit: str) -> None:
    nearest = round_quantity(value, unit)
    up = round_quantity(value, unit, Rounding.UP)
    down = round_quantity(value, unit, Rounding.DOWN)
    scale = 1000 if nearest.unit in {"kg", "l"} else 1
    scale_up = 1000 if up.unit in {"kg", "l"} else 1
    scale_down = 1000 if down.unit in {"kg", "l"} else 1
    # Never 0 for a positive value; rounding up never goes below the exact value.
    assert nearest.amount > 0 and down.amount > 0
    assert up.amount * scale_up >= value - 1e-6
    # Rounding down never goes above it, unless it says "less than" the first step.
    if down.below:
        assert value < down.amount * scale_down and down.amount * scale_down <= 0.5
    else:
        assert down.amount * scale_down <= value + 1e-6
    assert not (nearest.below or up.below)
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
    original = ParsedLine("x", quantity, "g", ingredient_id="any")
    scaled = scale_line(original, scale_type, scale_factor(servings, recipe_servings))
    assert scaled.line is original
    more = scale_line(original, scale_type, scale_factor(servings + 1, recipe_servings))
    assert scaled.quantity is not None and more.quantity is not None
    assert more.quantity >= scaled.quantity
    if scale_type in (ScaleType.TO_TASTE, ScaleType.FIXED):
        assert scaled.quantity == quantity and scaled.scaled is False


# --- amount inside the text ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "quantity", "unit", "expected"),
    [
        ("300 g di farina 00", 300, "g", AmountSplit("di farina 00", True, False)),
        ("1 kg di patate", 1000, "g", AmountSplit("di patate", True, False)),
        ("200g farina", 200, "g", AmountSplit("farina", True, False)),
        ("1.000 g di farina", 1000, "g", AmountSplit("di farina", True, False)),
        ("3 uova", 3, "piece", AmountSplit("uova", True, True)),
        ("2 uova, sbattute", 2, "piece", AmountSplit("uova, sbattute", True, True)),
        ("un uovo", 1, "piece", AmountSplit("uovo", True, True)),
        ("un'arancia", 1, "piece", AmountSplit("arancia", True, True)),
        ("mezzo limone", 0.5, "piece", AmountSplit("limone", True, True)),
        ("½ cucchiaino di sale", 0.5, "tsp", AmountSplit("di sale", True, False)),
        (
            "1 1/2 cucchiai di olio extravergine d'oliva",
            1.5,
            "tbsp",
            AmountSplit("di olio extravergine d'oliva", True, False),
        ),
        ("2-3 foglie di alloro", 3, "piece", AmountSplit("foglie di alloro", True, True)),
        ("1 spicchio d'aglio", 1, "clove", AmountSplit("d'aglio", True, False)),
        ("2 confezioni di panna", 2, "piece", AmountSplit("confezioni di panna", True, True)),
        ("Spaghetti 320 g", 320, "g", AmountSplit("Spaghetti", False, False)),
        ("Farina 00: 200 g", 200, "g", AmountSplit("Farina 00", False, False)),
        ("Tuorli 6", 6, "piece", AmountSplit("Tuorli", False, True)),
        ("Basilico 1 mazzetto", 1, "bunch", AmountSplit("Basilico", False, False)),
        ("2 cups milk", 480, "ml", AmountSplit("milk", True, False)),
        ("1/2 cup shredded cheddar", 0.5, "cup", AmountSplit("shredded cheddar", True, False)),
        ("2 cans diced tomatoes", 2, "can", AmountSplit("cans diced tomatoes", True, True)),
        ("- 100 g di burro", 100, "g", AmountSplit("di burro", True, False)),
    ],
)
def test_split_amount(text: str, quantity: float, unit: str, expected: AmountSplit) -> None:
    assert split_amount(text, quantity, unit) == expected


@pytest.mark.parametrize(
    ("text", "quantity", "unit"),
    [
        ("1 (400 g) lattina di pomodori pelati", 400, "g"),  # weight in parentheses wins
        ("1 confezione (250 g) di panna", 250, "g"),
        ("una dozzina di uova", 12, "piece"),
        ("1 chili pepper", 1, "piece"),  # "chili" is not a kilogram here
        ("una noce di burro", 10, "g"),
        ("2", 2, "piece"),
        ("300 g di farina", 200, "g"),  # amounts differ
        ("300 g di farina", 300, "ml"),  # units differ
        ("2 pomodori grandi", 2, "g"),
        ("Pomodori 2 grandi", 2, "piece"),  # "grandi" is not a unit
        ("0 g di sale", 0, "g"),
        ("1/0 di sale", 1, "piece"),
    ],
)
def test_split_amount_refuses_what_it_cannot_read_safely(
    text: str, quantity: float, unit: str
) -> None:
    assert split_amount(text, quantity, unit) is None


def test_split_amount_without_quantity_and_never_dropping_ingredient_words() -> None:
    assert split_amount("sale q.b.", None, None) is None
    for text, quantity, unit in (
        ("300 g di burro di arachidi", 300, "g"),
        ("Arachidi tostate 50 g", 50, "g"),
        ("2 cucchiai di latte di mandorla", 2, "tbsp"),
    ):
        split = split_amount(text, quantity, unit)
        assert split is not None, text
        for word in ("arachidi", "mandorla", "burro", "latte", "tostate"):
            if word in text.lower():
                assert word in split.label.lower(), text
