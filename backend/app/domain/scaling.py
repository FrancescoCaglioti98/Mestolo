"""Portions and scaling of ingredient quantities (T08, PIANO.md §4.3).

**The only scaling function of the project**: the recipe page (T10/T11), the cooking
mode (T52), the plan (T20), the shopping list (T40) and the pantry uses (T30/T31) all
use this module. Pure functions, no I/O.

- ``scale_factor(servings, recipe_servings)`` = chosen servings / recipe servings.
- Each ingredient has a ``scale_type`` in the catalog (default ``linear``, also for
  lines that are not mapped or point to an id that no longer exists):

  ========= ============================================== ======================
  type      example                                        effective factor
  ========= ============================================== ======================
  linear    pasta, meat, vegetables, milk                  ``factor``
  piece     eggs, garlic cloves, lemons                    ``factor``, then the
                                                           display rounds **up**
                                                           to a whole number (≥ 1)
  sublinear spices, yeast, chili                           ``factor ** 0.7``
  to_taste  salt, pepper, every "q.b." line                1 (unchanged)
  fixed     1 bay leaf, 1 sachet of vanillin               1 (unchanged)
  ========= ============================================== ======================

- Every scaled line carries the **exact** quantity (``ScaledLine.quantity``, never
  rounded: the shopping list sums these and rounds only the totals, Lezioni §6.2)
  and the **display** quantity (``ScaledLine.display``, rounded to the nearest
  readable value: 337 g → 340 g, 1250 g → 1.25 kg, 2.6 tbsp → 2½ tbsp).
- ``round_quantity(value, unit, Rounding.UP)`` is the same readable rounding but
  **upwards**: it is what the shopping list applies to its totals
  (``app.domain.shopping``).
- ``round_quantity(value, unit, Rounding.DOWN)`` rounds **downwards**: it is what the
  pantry shows of its estimate (``app.domain.pantry.shown_estimate``, PIANO.md §4.8 "in
  doubt less, never more"). A positive value below the first step is not shown as 0
  (it would look finished): it keeps the first step with ``below`` true ("meno di ½").

Scaling never changes what a recipe contains: the original ``ParsedLine`` is kept
untouched inside every ``ScaledLine``. The server returns numbers and unit codes,
never sentences: the client formats them (``frontend/src/lib/quantity.ts``).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from typing import Protocol

from app.domain.types import IngredientId, ParsedLine

# --- scale types and factor -------------------------------------------------------------


class ScaleType(StrEnum):
    LINEAR = "linear"
    PIECE = "piece"
    TO_TASTE = "to_taste"
    SUBLINEAR = "sublinear"
    FIXED = "fixed"


#: Scale type of a line that is not mapped, or whose id is not in the catalog.
DEFAULT_SCALE_TYPE = ScaleType.LINEAR
#: Sublinear ingredients grow with ``factor ** 0.7`` (doubling the servings: about x1.6).
SUBLINEAR_EXPONENT = 0.7
# The maximum of ``?servings=N`` (T10) and of a recipe's servings is ``MAX_SERVINGS``
# of ``app.domain.limits``: the only one, shared with the UI steppers.
#: Float noise tolerance: 0.1 * 3 must not jump a rounding step (Lezioni §6.2).
EPSILON = 1e-6


class _HasScaleType(Protocol):
    @property
    def scale_type(self) -> str: ...


class ScaleCatalog(Protocol):
    """Anything with ``get(id)`` returning an entry with ``scale_type`` (or ``None``):
    the YAML ``Catalog`` (``app.domain.catalog``) or a fake one in the tests."""

    def get(self, ingredient_id: IngredientId, /) -> _HasScaleType | None: ...


def scale_factor(servings: int, recipe_servings: int) -> float:
    """Chosen servings / servings of the recipe. Both must be ≥ 1."""
    if servings < 1 or recipe_servings < 1:
        raise ValueError("servings must be at least 1")
    return servings / recipe_servings


def effective_factor(scale_type: ScaleType, factor: float) -> float:
    """The multiplier really applied to a quantity of this scale type."""
    if factor <= 0:
        raise ValueError("the scale factor must be positive")
    if scale_type in (ScaleType.TO_TASTE, ScaleType.FIXED):
        return 1.0
    if scale_type is ScaleType.SUBLINEAR:
        return float(factor**SUBLINEAR_EXPONENT)
    return factor


def scale_type_of(line: ParsedLine, catalog: ScaleCatalog) -> ScaleType:
    """Scale type of a line: ``to_taste`` without a quantity, else the catalog's.

    A line that is not mapped, points to an id that is not in the catalog (any
    more) or has a scale type this module does not know is ``linear``.
    """
    if line.quantity is None:
        return ScaleType.TO_TASTE
    if line.ingredient_id is None:
        return DEFAULT_SCALE_TYPE
    entry = catalog.get(line.ingredient_id)
    if entry is None:
        return DEFAULT_SCALE_TYPE
    try:
        return ScaleType(entry.scale_type)
    except ValueError:
        return DEFAULT_SCALE_TYPE


def scale_quantity(quantity: float | None, scale_type: ScaleType, factor: float) -> float | None:
    """Exact scaled quantity (never rounded); ``None`` stays ``None`` (q.b.)."""
    if quantity is None:
        return None
    return quantity * effective_factor(scale_type, factor)


# --- readable rounding ------------------------------------------------------------------


class Rounding(StrEnum):
    NEAREST = "nearest"  # display (recipe page, cooking mode)
    UP = "up"  # shopping list totals (app.domain.shopping)
    DOWN = "down"  # pantry estimate (app.domain.pantry.shown_estimate)


#: Units measured by weight or volume; shown as kg / l from 1000 upwards.
MASS_VOLUME_UNITS: frozenset[str] = frozenset({"g", "ml"})
#: Kitchen measures (spoons and cups): quarters below 1, halves up to 10, then whole
#: numbers.
SPOON_UNITS: frozenset[str] = frozenset({"tbsp", "tsp", "cup"})
#: Countable units: halves below 10, then whole numbers. ``can`` and ``jar`` are
#: containers ("1 can diced tomatoes", "1 vasetto di pesto", FIX-22).
COUNT_UNITS: frozenset[str] = frozenset(
    {"piece", "pack", "pinch", "clove", "bunch", "stalk", "head", "can", "jar"}
)
#: Millilitres in a cup ("1 cup", "1 tazza"): the only place of this constant (the
#: parser, ``split_amount`` and the conversions of ``app.domain.shopping`` use it).
CUP_ML = 240.0
#: Display units for 1000 g and 1000 ml (only in ``DisplayQuantity.unit``).
LARGE_UNITS: dict[str, str] = {"g": "kg", "ml": "l"}

#: (upper bound excluded, step) for g and ml: 337 g → 340 g, 1234 g → 1250 g.
_MASS_STEPS: tuple[tuple[float, float], ...] = (
    (1, 0.1),
    (10, 0.5),
    (50, 1),
    (100, 5),
    (1000, 10),
    (math.inf, 50),
)
_SPOON_STEPS: tuple[tuple[float, float], ...] = ((1, 0.25), (10, 0.5), (math.inf, 1))
_COUNT_STEPS: tuple[tuple[float, float], ...] = ((10, 0.5), (math.inf, 1))
_FRACTIONS: dict[float, str] = {0.25: "1/4", 0.5: "1/2", 0.75: "3/4"}


@dataclass(frozen=True, slots=True)
class DisplayQuantity:
    """A quantity ready to be shown: numbers and a unit code, no text.

    - ``amount``: the rounded value in ``unit`` (1.25 with ``kg``, 2.5 with ``tbsp``);
    - ``unit``: a catalog unit, or ``kg`` / ``l`` for 1000 g / 1000 ml and more;
    - ``whole`` + ``fraction``: the same amount as a whole part and a vulgar
      fraction (``"1/4"``, ``"1/2"``, ``"3/4"``) for spoons and countable units
      (2.5 tbsp → 2 + ``"1/2"`` → "2½"); ``fraction`` is ``None`` otherwise;
    - ``exact``: for a ``piece`` ingredient rounded up to a whole number, the exact
      value it came from ("2 (1,5)"); ``None`` when nothing was rounded up;
    - ``below``: only with ``Rounding.DOWN``, the value is positive but less than
      ``amount``, the first step of the unit ("meno di ½"); false otherwise.
    """

    amount: float
    unit: str
    whole: int
    fraction: str | None = None
    exact: float | None = None
    below: bool = False


def _steps_for(unit: str) -> tuple[tuple[float, float], ...]:
    if unit in MASS_VOLUME_UNITS:
        return _MASS_STEPS
    if unit in SPOON_UNITS:
        return _SPOON_STEPS
    return _COUNT_STEPS


def _round_to_step(value: float, step: float, rounding: Rounding) -> float:
    ratio = value / step
    if rounding is Rounding.UP:
        steps = math.ceil(ratio - EPSILON)
    elif rounding is Rounding.DOWN:
        # Absolute tolerance: float noise never lifts the value by more than EPSILON.
        steps = math.floor((value + EPSILON) / step)
    else:
        steps = math.floor(ratio + 0.5)
    return round(max(steps, 1) * step, 6)  # never 0 for a positive value


def _rounded(value: float, unit: str, rounding: Rounding) -> float:
    if value <= EPSILON:
        return 0.0
    for bound, step in _steps_for(unit):
        if value < bound - EPSILON:
            return _round_to_step(value, step, rounding)
    raise AssertionError("unreachable: the last step has no bound")  # pragma: no cover


def _display(
    amount: float, unit: str, exact: float | None = None, *, below: bool = False
) -> DisplayQuantity:
    """Split ``amount`` for spoons/countable units; ``kg``/``l`` from 1000 upwards."""
    if unit in LARGE_UNITS and amount >= 1000 - EPSILON:
        large = round(amount / 1000, 6)
        return DisplayQuantity(large, LARGE_UNITS[unit], math.floor(large + EPSILON))
    whole = math.floor(amount + EPSILON)
    fraction: str | None = None
    if unit in SPOON_UNITS or unit in COUNT_UNITS:
        rest = round(amount - whole, 6)
        fraction = next((f for v, f in _FRACTIONS.items() if abs(rest - v) <= EPSILON), None)
    return DisplayQuantity(float(round(amount, 6)), unit, whole, fraction, exact, below)


def round_quantity(
    value: float, unit: str, rounding: Rounding = Rounding.NEAREST
) -> DisplayQuantity:
    """Readable value of ``value`` (in ``unit``), to the nearest step, upwards or downwards.

    Steps for g/ml: 0.1 below 1, 0.5 below 10, 1 below 50, 5 below 100, 10 below
    1000, 50 from 1000 (shown in kg/l). Spoons: ¼ below 1, ½ below 10, then 1.
    Countable units: ½ below 10, then 1. A positive value never becomes 0: downwards,
    a value below the first step keeps the first step with ``below`` true.
    """
    if value < 0:
        raise ValueError("a quantity cannot be negative")
    amount = _rounded(value, unit, rounding)
    below = rounding is Rounding.DOWN and value < amount - EPSILON
    return _display(amount, unit, below=below)


def round_pieces(value: float) -> DisplayQuantity:
    """``piece`` scale type: whole number **upwards**, at least 1, with the exact value."""
    if value < 0:
        raise ValueError("a quantity cannot be negative")
    whole = max(1, math.ceil(value - EPSILON))
    exact = None if abs(whole - value) <= EPSILON else round(value, 6)
    return DisplayQuantity(float(whole), "piece", whole, None, exact)


def display_quantity(
    quantity: float, unit: str, scale_type: ScaleType, *, scaled: bool
) -> DisplayQuantity:
    """What the recipe page shows for a (scaled) quantity.

    When nothing was scaled (``scaled`` false: factor 1, ``to_taste``, ``fixed``)
    the quantity is shown as written, without rounding. A ``piece`` ingredient in a
    countable unit (eggs, garlic cloves, lemons) is rounded **up** to a whole number;
    in grams or millilitres it is rounded like any other weight.
    """
    if not scaled:
        return _display(quantity, unit)
    if scale_type is ScaleType.PIECE and unit in COUNT_UNITS:
        pieces = round_pieces(quantity)
        return DisplayQuantity(pieces.amount, unit, pieces.whole, None, pieces.exact)
    return round_quantity(quantity, unit)


def preview_quantity(quantity: float, unit: str | None) -> DisplayQuantity:
    """What the editor preview shows for a quantity read by the parser (FIX-26).

    The parser converts US measures exactly ("1 lb" → 453.6 g, "15 oz" → 425.25 g):
    the preview shows them with the steps of the recipe page ("450 g", "430 g"), to
    the nearest step. Only what is shown is rounded: the saved line keeps the exact
    quantity (conversions, shopping list and pantry). A quantity without a unit
    counts pieces.
    """
    return round_quantity(quantity, unit or "piece")


# --- amount inside the text of a line ---------------------------------------------------


@dataclass(frozen=True, slots=True)
class AmountSplit:
    """The text of a line without its amount, to show it with a scaled quantity.

    ``label`` is the rest of ``raw_text`` ("di farina 00", "foglie di alloro",
    "Spaghetti"); ``amount_first`` says where the amount was ("300 g di farina" →
    true, "Spaghetti 320 g" → false); ``keeps_unit`` is true when no unit word was
    taken out ("2 foglie di alloro", "3 uova"): the client then shows the number
    alone, because the label already names what is counted.
    """

    label: str
    amount_first: bool
    keeps_unit: bool


#: Unit words taken out of the text, with the parser's units and factors (T07). Only
#: measures: the words for pieces, packs and containers ("foglie", "lattina",
#: "confezione") stay in the label. A word read here that the parser did not read as
#: one of these units makes the amounts differ, and then the text is not split (see
#: ``split_amount``). A cup is kept as ``cup``, or read in ml for a liquid (FIX-22).
_UNIT_WORDS: dict[str, tuple[tuple[str, float], ...]] = {}


def _add_units(words: str, unit: str, factor: float = 1.0) -> None:
    for word in words.split():
        _UNIT_WORDS[word] = (*_UNIT_WORDS.get(word, ()), (unit, factor))


_add_units("g gr grammo grammi gramm grs gram grams", "g")
_add_units("kg chilogrammo chilogrammi kilo kilos kilogram kilograms chilo chili", "g", 1000)
_add_units("hg etto etti", "g", 100)
_add_units("mg", "g", 0.001)
_add_units("oz ounce ounces", "g", 28.35)
_add_units("lb lbs pound pounds", "g", 453.6)
_add_units("ml millilitro millilitri milliliter milliliters millilitre millilitres", "ml")
_add_units("cl centilitro centilitri", "ml", 10)
_add_units("dl decilitro decilitri", "ml", 100)
_add_units("l lt litro litri liter liters litre litres", "ml", 1000)
_add_units("cup cups tazza tazze", "cup")
_add_units("cup cups tazza tazze", "ml", CUP_ML)
_add_units("bicchiere bicchieri", "ml", 200)
_add_units("cucchiaio cucchiai tablespoon tablespoons tbsp tbs tbl tbsps", "tbsp")
_add_units("cucchiaino cucchiaini teaspoon teaspoons tsp tsps", "tsp")
_add_units("pizzico pizzichi presa prese pinch pinches", "pinch")
_add_units("spicchio spicchi clove cloves", "clove")
_add_units("mazzetto mazzetti mazzo mazzi ciuffo ciuffi bunch bunches", "bunch")
_add_units("costa coste gambo gambi stalk stalks", "stalk")
_add_units("testa teste cespo cespi head heads", "head")

_WORD_NUMBERS: dict[str, float] = {
    "un": 1,
    "uno": 1,
    "una": 1,
    "a": 1,
    "an": 1,
    "one": 1,
    "mezzo": 0.5,
    "mezza": 0.5,
    "due": 2,
    "two": 2,
    "tre": 3,
    "three": 3,
    "quattro": 4,
    "four": 4,
    "cinque": 5,
    "five": 5,
    "sei": 6,
    "six": 6,
}
_VULGAR: dict[str, float] = {
    "½": 0.5,
    "¼": 0.25,
    "¾": 0.75,
    "⅓": 1 / 3,
    "⅔": 2 / 3,
    "⅛": 0.125,
}
_V = "".join(_VULGAR)
_NUM = (
    rf"(?:\d+\s*[{_V}]|[{_V}]|\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+|\d{{1,3}}\.\d{{3}}(?![\d,.])"
    rf"|\d+(?:[.,]\d+)?)"
)
_DASHES = "\u2013\u2014"  # en dash, em dash
_RANGE_SEP = rf"(?:[-{_DASHES}]|\bo\b|\bor\b|\bto\b)"
_RANGE = rf"{_NUM}(?:\s*{_RANGE_SEP}\s*{_NUM})?"
_WORD = r"[^\W\d_]+\.?"
_BULLET = r"(?:[-*•·‣◦▪●+>]+\s+)?"
_LEADING_RE = re.compile(
    rf"^{_BULLET}(?P<num>{_RANGE})(?:\s*(?P<unit>{_WORD})(?=[\s,;:()]|$))?\s*(?P<rest>.*)$",
    re.DOTALL,
)
_LEADING_WORD_RE = re.compile(
    rf"^{_BULLET}(?P<num>un'|(?:{'|'.join(_WORD_NUMBERS)})\b)"
    rf"(?:\s*(?P<unit>{_WORD})(?=[\s,;:()]|$))?\s*(?P<rest>.*)$",
    re.DOTALL | re.IGNORECASE,
)
_TRAILING_RE = re.compile(
    rf"^{_BULLET}(?P<rest>.*?[^\W\d_].*?)\s*[:,{_DASHES}-]?\s+(?P<num>{_RANGE})(?:\s*(?P<unit>{_WORD}))?\s*$",
    re.DOTALL,
)


def _number_value(text: str) -> float | None:
    """Value of one number as written ("1,5", "1 1/2", "1½", "½", "1.000")."""
    text = text.strip()
    if text in _VULGAR:
        return _VULGAR[text]
    if text and text[-1] in _VULGAR:
        whole = text[:-1].strip()
        return (float(whole) if whole else 0.0) + _VULGAR[text[-1]]
    mixed = re.fullmatch(r"(\d+)\s+(\d+)\s*/\s*(\d+)", text)
    if mixed:
        den = int(mixed.group(3))
        return None if den == 0 else int(mixed.group(1)) + int(mixed.group(2)) / den
    fraction = re.fullmatch(r"(\d+)\s*/\s*(\d+)", text)
    if fraction:
        den = int(fraction.group(2))
        return None if den == 0 else int(fraction.group(1)) / den
    if re.fullmatch(r"\d{1,3}\.\d{3}", text):
        return float(text.replace(".", ""))
    if re.fullmatch(r"\d+(?:[.,]\d+)?", text):
        return float(text.replace(",", "."))
    return None


def _range_value(text: str) -> float | None:
    """A range counts as its upper bound, like in the parser ("2-3" → 3)."""
    parts = re.split(rf"\s*{_RANGE_SEP}\s*", text.strip())
    values = [_number_value(part) for part in parts if part]
    if not values or any(v is None for v in values):
        return None
    return max(v for v in values if v is not None)


#: Units whose word stays in the label ("2 confezioni di panna", "1 can diced tomatoes").
_LABEL_UNITS: frozenset[str] = frozenset({"piece", "pack", "can", "jar"})


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-3 * max(1.0, abs(b))


def _matches(
    value: float | None, unit_word: str | None, quantity: float, unit: str | None
) -> tuple[bool, bool] | None:
    """(matches, keeps_unit) when the amount read in the text is the line's amount."""
    if value is None or value <= 0:
        return None
    if unit_word is None:
        if unit in _LABEL_UNITS and _same(value, quantity):
            return True, True
        return None
    for word_unit, factor in _UNIT_WORDS.get(unit_word.lower().rstrip("."), ()):
        if word_unit == unit and _same(value * factor, quantity):
            return True, False
    return None


def _clean_label(text: str) -> str:
    return " ".join(text.split()).strip(f" ,;:-{_DASHES}")


#: ``split_amount`` is pure and the same lines come back for every meal of the plan, of
#: the list and of the pantry estimate (T60: a year of meals): its results are kept.
SPLIT_CACHE_SIZE = 8192


@lru_cache(maxsize=SPLIT_CACHE_SIZE)
def split_amount(raw_text: str, quantity: float | None, unit: str | None) -> AmountSplit | None:
    """Take the amount out of the text of a line, if it is unambiguous.

    The amount is looked for at the start ("300 g di farina", "un uovo", "½
    cucchiaino di sale") or at the end ("Spaghetti 320 g", "Tuorli 6") of the text,
    and the split is accepted **only** if the number and unit read in the text give
    the very ``quantity`` and ``unit`` the parser saved for the line. Anything else
    (weight in parentheses, "una dozzina di uova", vague measures, q.b.) returns
    ``None``: the client then shows the scaled amount next to the whole original
    text. Only the amount is removed: no word of the ingredient is ever dropped.
    """
    if quantity is None or unit is None:
        return None
    text = raw_text.strip()
    for pattern, is_word in ((_LEADING_RE, False), (_LEADING_WORD_RE, True)):
        match = pattern.match(text)
        if match is None:
            continue
        num = match.group("num").lower()
        if is_word:
            value: float | None = 1.0 if num == "un'" else _WORD_NUMBERS.get(num)
        else:
            value = _range_value(num)
        unit_word, rest = match.group("unit"), match.group("rest")
        if unit_word is not None and unit_word.lower().rstrip(".") not in _UNIT_WORDS:
            rest = text[match.start("unit") :]  # not a unit: part of the name ("2 uova")
            unit_word = None
        found = _matches(value, unit_word, quantity, unit)
        label = _clean_label(rest)
        if found is not None and re.search(r"[^\W\d_]", label):
            return AmountSplit(label, amount_first=True, keeps_unit=found[1])
    match = _TRAILING_RE.match(text)
    if match is not None:
        unit_word = match.group("unit")
        found = _matches(_range_value(match.group("num")), unit_word, quantity, unit)
        label = _clean_label(match.group("rest"))
        if found is not None and label:
            return AmountSplit(label, amount_first=False, keeps_unit=found[1])
    return None


# --- lines ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScaledLine:
    """One ingredient line for a number of servings.

    - ``line``: the saved line, untouched (raw text, ingredient id, group...);
    - ``scale_type``: the type used (``to_taste`` for a line without quantity);
    - ``factor``: the multiplier really applied (``effective_factor``);
    - ``quantity`` / ``unit``: the **exact** scaled quantity in the line's unit,
      never rounded (``None`` for q.b.): what the shopping list sums (T40);
    - ``display``: the rounded quantity to show (``None`` without quantity);
    - ``scaled``: true when the shown quantity differs from the written one
      (``factor`` ≠ 1 and a quantity exists); otherwise the client shows the
      original text as it is;
    - ``split``: the text without its amount (``split_amount``), or ``None``.
    """

    line: ParsedLine
    scale_type: ScaleType
    factor: float
    quantity: float | None
    unit: str | None
    display: DisplayQuantity | None
    scaled: bool
    split: AmountSplit | None


def scale_line(line: ParsedLine, scale_type: ScaleType, factor: float) -> ScaledLine:
    """Scale one line by ``factor`` (servings / recipe servings) with its scale type."""
    applied = effective_factor(scale_type, factor)
    quantity = scale_quantity(line.quantity, scale_type, factor)
    scaled = quantity is not None and abs(applied - 1.0) > EPSILON
    display: DisplayQuantity | None = None
    if quantity is not None and line.unit is not None:
        display = display_quantity(quantity, line.unit, scale_type, scaled=scaled)
    return ScaledLine(
        line=line,
        scale_type=scale_type,
        factor=applied,
        quantity=quantity,
        unit=line.unit if quantity is not None else None,
        display=display,
        scaled=scaled,
        split=split_amount(line.raw_text, line.quantity, line.unit),
    )


def scale_lines(
    lines: Iterable[ParsedLine], catalog: ScaleCatalog, recipe_servings: int, servings: int
) -> tuple[ScaledLine, ...]:
    """Every line of a recipe for ``servings`` (the recipe is for ``recipe_servings``)."""
    factor = scale_factor(servings, recipe_servings)
    return tuple(scale_line(line, scale_type_of(line, catalog), factor) for line in lines)
