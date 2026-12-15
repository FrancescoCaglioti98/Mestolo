"""The shopping list (PIANO.md §4.6, §4.7): quantities (T08) and the list itself (T40).

Pure functions, no I/O, no clock: "today" is always an argument. Points 1 to 4 (T08) know
**how much** of each ingredient the planned meals need and how to express it; point 5
(T40, ``build_list``) decides **what** enters the list from the plan, the pantry states
(``app.domain.pantry``), D3 (``UNSEEN_RULE``), D10 (``UNRECOGNIZED_RULE``), stock
products, manual items, the cart of the day and the aisles. The list is never stored: it
is built at every read.

1. ``shopping_lines``: each line of a planned recipe scaled to the meal's servings with
   **the** scaling function of the project (``app.domain.scaling``), keeping the
   **exact** quantity (never rounded per line, Lezioni §6.2). Optional lines are kept
   here but never counted in the need (§4.6, "Fabbisogno").
2. ``aggregate``: one ``NeedEntry`` per ingredient (or per unrecognized text) with the
   **exact** totals, normalized towards the catalog's ``default_unit`` (the product
   unit, also the unit of the pantry): g; ml, spoons and cups through the density; pieces
   (cloves, stalks) through ``piece_weight_g``; the purchase unit through
   ``purchase_unit_g``. What cannot be converted stays a **separate amount** of the
   same entry: nothing is guessed. "q.b." lines and pinches add no quantity
   (``to_taste``). ``origins`` keeps every meal that uses the item and how much, for
   "a cosa serve" (the union of the origins of every line of the entry). A line that is
   not recognized (or points to an id no longer in the catalog) **never disappears**:
   it becomes an entry with its own text, summed only with the same text and unit.
3. ``indicative_quantity``: how the list shows a quantity, as structured data (codes
   and numbers, never sentences): "circa 20 g", "4" (pieces), "1 mazzetto",
   "1 confezione da 6". Totals are rounded **up** (Lezioni §6.2).
4. ``prefill_quantity``: the quantity proposed when an item is checked off (§4.6,
   "Spunta"): the need rounded up to whole pieces, purchase units or packages
   ("4 zucchine", "1 kg"), with the same amount in the product unit for the pantry.
5. ``build_list``: the horizon (``today`` → Sunday, ``meals_in_horizon``), the need of
   those meals, the decision of each item (``decide``: pantry state through
   ``pantry.needs_check``, D3, unrecognized lines, "q.b."), stock products, manual
   items, the cart, the quantity to buy (``to_buy_amounts``: the difference when the
   pantry holds a trusted part), "a cosa serve" and the grouping by aisle.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from typing import Literal, Protocol

from app.domain.catalog import Ingredient, normalize
from app.domain.ingredient_parser import strip_to_taste
from app.domain.pantry import (
    MEDIUM_DAYS,
    CheckDecision,
    Kind,
    PantryState,
    Reason,
    needs_check,
)
from app.domain.recipes import MealRecord, is_done
from app.domain.scaling import (
    CUP_ML,
    EPSILON,
    MASS_VOLUME_UNITS,
    DisplayQuantity,
    Rounding,
    round_quantity,
    scale_lines,
    split_amount,
)
from app.domain.types import IngredientId, ParsedLine, SlotId

# --- units ------------------------------------------------------------------------------

#: Millilitres in a spoon (Lezioni §6.2).
SPOON_ML: Mapping[str, float] = {"tbsp": 15.0, "tsp": 5.0}
#: Volume units and their millilitres (a cup: ``scaling.CUP_ML``, FIX-22).
VOLUME_ML: Mapping[str, float] = {"ml": 1.0, **SPOON_ML, "cup": CUP_ML}
#: Units that count one catalog piece: a clove of garlic and a stalk of celery are the
#: ``piece`` of their entries (``piece_weight_g`` 5 and 40, decision T06).
PIECE_UNITS: frozenset[str] = frozenset({"piece", "clove", "stalk"})
#: A quantity in these units is not something one buys ("un pizzico di sale"): like a
#: q.b. line it adds no quantity, the item depends only on the pantry (Lezioni §6.2).
TO_TASTE_UNITS: frozenset[str] = frozenset({"pinch"})
#: Unit of a line with a bare number and no unit ("2 limoni").
BARE_NUMBER_UNIT = "piece"
#: Aisle of an entry whose ingredient is unknown (not recognized, or not in the catalog).
FALLBACK_AISLE = "other"


class ShoppingCatalog(Protocol):
    """The YAML catalog (``app.domain.catalog.Catalog``) or a fake one in the tests."""

    def get(self, ingredient_id: IngredientId, /) -> Ingredient | None: ...


def _unit(unit: str | None) -> str:
    return BARE_NUMBER_UNIT if unit is None else unit


def _same_unit(a: str, b: str) -> bool:
    return a == b or (a in PIECE_UNITS and b in PIECE_UNITS)


def to_grams(ingredient: Ingredient, quantity: float, unit: str | None) -> float | None:
    """Grams of a quantity of ``ingredient``, or ``None`` when it cannot be converted."""
    unit = _unit(unit)
    if unit == "g":
        return quantity
    if unit in VOLUME_ML:
        density = ingredient.density_g_per_ml
        return quantity * VOLUME_ML[unit] * density if density else None
    if unit == ingredient.purchase_unit and ingredient.purchase_unit_g:
        return quantity * ingredient.purchase_unit_g
    if unit in PIECE_UNITS and ingredient.piece_weight_g:
        return quantity * ingredient.piece_weight_g
    return None


def convert(ingredient: Ingredient, quantity: float, unit: str | None, target: str) -> float | None:
    """``quantity`` (in ``unit``) expressed in ``target``, or ``None`` if not convertible.

    Same unit (a clove or a stalk is a ``piece``) → unchanged; volume ↔ volume through
    the millilitres of a spoon; anything else through the grams (density, weight of a
    piece, grams of a purchase unit), only with the data of the catalog.
    """
    unit = _unit(unit)
    if _same_unit(unit, target):
        return quantity
    if unit in VOLUME_ML and target in VOLUME_ML:
        return quantity * VOLUME_ML[unit] / VOLUME_ML[target]
    grams = to_grams(ingredient, quantity, unit)
    if grams is None:
        return None
    if target == "g":
        return grams
    per_unit = to_grams(ingredient, 1.0, target)
    return grams / per_unit if per_unit else None


def to_product_unit(ingredient: Ingredient, quantity: float, unit: str | None) -> float | None:
    """A quantity in the product unit (``default_unit``: g, ml or piece), or ``None``.

    The unit of the pantry (``pantry_product.unit``): the pantry uses of a meal (T30/T31)
    and the need of the list (T40) are expressed in it. ``None`` means "cannot be
    converted": the caller must not guess (PIANO.md §4.8, rule 2).
    """
    return convert(ingredient, quantity, unit, ingredient.default_unit)


# --- 1. lines of the planned meals ------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShoppingLine:
    """One line of a planned meal, scaled to the meal's servings (exact, not rounded).

    ``label`` is the text of the line without its amount (``line_label``): the name of
    an unrecognized line in the list.
    """

    slot_id: SlotId
    raw_text: str
    label: str
    ingredient_id: IngredientId | None = None
    quantity: float | None = None
    unit: str | None = None
    optional: bool = False


#: Words that join an amount to the name ("400 g **di** pomodori"), dropped from the
#: start of a label once the amount has been taken out.
_LEADING_CONNECTORS: frozenset[str] = frozenset(
    {"di", "d'", "del", "dello", "della", "dei", "degli", "delle", "of"}
)


def line_label(line: ParsedLine) -> str:
    """Text of a line for the list: without its amount when it can be taken out safely,
    and without its "q.b." markers.

    "pomodori san marzano 400 g" and "400 g di pomodori san marzano" → "pomodori san
    marzano" (PIANO.md §4.3: an unrecognized line goes to the list with its original
    text, without the quantity and unit the parser read); "erbette di campo q.b." →
    "erbette di campo" (the parser's markers, ``strip_to_taste``), so a line with and
    one without a quantity are the same item (same ``item_key``, D10). Anything
    ambiguous keeps the whole original text (without the markers). Only the amount,
    the joining word and the markers go: no word of the name, no note.
    """
    text = strip_to_taste(line.raw_text) or line.raw_text
    whole = " ".join(text.split())
    split = split_amount(text, line.quantity, line.unit)
    if split is None:
        return whole
    label = " ".join(split.label.split())
    if split.amount_first:
        lowered = label.casefold()
        for word in sorted(_LEADING_CONNECTORS, key=len, reverse=True):
            joined = word if word.endswith("'") else f"{word} "
            if lowered.startswith(joined) and len(label) > len(joined):
                label = label[len(joined) :].strip()
                break
    if not label or label.casefold() in _LEADING_CONNECTORS:
        return whole
    return label


def shopping_lines(
    slot_id: SlotId,
    lines: Iterable[ParsedLine],
    catalog: ShoppingCatalog,
    recipe_servings: int,
    servings: int,
) -> tuple[ShoppingLine, ...]:
    """The lines of a planned recipe for the meal's ``servings``, exact (not rounded)."""
    scaled = scale_lines(lines, catalog, recipe_servings, servings)
    return tuple(
        ShoppingLine(
            slot_id=slot_id,
            raw_text=s.line.raw_text,
            label=line_label(s.line),
            ingredient_id=s.line.ingredient_id,
            quantity=s.quantity,
            unit=s.unit,
            optional=s.line.optional,
        )
        for s in scaled
    )


# --- rounding ---------------------------------------------------------------------------


def round_up_total(value: float, unit: str | None) -> float:
    """A total rounded **up** to a readable value, in the same unit (Lezioni §6.2).

    g, ml and spoons use the readable steps of ``round_quantity`` upwards (337 g → 340 g,
    1234 g → 1250 g); every other unit (pieces, bunches…) goes to the next whole
    number, at least 1 for a positive value. A tolerance absorbs float noise.
    """
    if value <= EPSILON:
        return 0.0
    if unit is not None and (unit in MASS_VOLUME_UNITS or unit in VOLUME_ML):
        rounded = round_quantity(value, unit, Rounding.UP)
        return rounded.amount * 1000 if rounded.unit in ("kg", "l") else rounded.amount
    return float(max(1, math.ceil(value - EPSILON)))


def display_total(quantity: float, unit: str | None) -> DisplayQuantity:
    """An exact total as the client shows it, rounded **up**: "1,25 kg", "2½ cucchiai", "3"."""
    unit = _unit(unit)
    if quantity <= EPSILON:
        return DisplayQuantity(0.0, unit, 0)
    if unit in MASS_VOLUME_UNITS or unit in VOLUME_ML:
        return round_quantity(quantity, unit, Rounding.UP)
    whole = max(1, math.ceil(quantity - EPSILON))
    return DisplayQuantity(float(whole), unit, whole)


# --- 2. aggregation ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Amount:
    """An exact quantity (not rounded) in a unit of ``catalog.UNITS``."""

    quantity: float
    unit: str


@dataclass(frozen=True, slots=True)
class Origin:
    """One meal that needs an item ("a cosa serve"): how much, and whether "q.b."."""

    slot_id: SlotId
    amounts: tuple[Amount, ...]
    to_taste: bool


@dataclass(frozen=True, slots=True)
class NeedEntry:
    """What the planned meals need of one ingredient (or of one unrecognized text).

    - ``key``: ``item_key`` (ingredient id, or normalized text);
    - ``label``: the Italian name of the ingredient, or the text of the line;
    - ``amounts``: the **exact** totals; for an ingredient, the amount in the product
      unit comes first and the others are quantities that could not be converted;
      empty when every line is "q.b.";
    - ``to_taste``: at least one line had no quantity (q.b., pinch);
    - ``origins``: the meals that need the item, by slot id.
    """

    key: str
    label: str
    aisle: str
    ingredient_id: IngredientId | None
    amounts: tuple[Amount, ...]
    to_taste: bool
    origins: tuple[Origin, ...]

    @property
    def slot_ids(self) -> tuple[SlotId, ...]:
        return tuple(origin.slot_id for origin in self.origins)


def item_key(ingredient_id: IngredientId | None, label: str) -> str:
    """Identity of an item in the list and in the pantry (``item_key`` of the models):
    the ingredient id, or the normalized text of an unrecognized line."""
    return ingredient_id if ingredient_id else normalize(label)


def _has_quantity(line: ShoppingLine) -> bool:
    return (
        line.quantity is not None
        and line.quantity > EPSILON
        and _unit(line.unit) not in TO_TASTE_UNITS
    )


def _sum_by_unit(lines: Iterable[ShoppingLine]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for line in lines:
        assert line.quantity is not None
        unit = _unit(line.unit)
        totals[unit] = totals.get(unit, 0.0) + line.quantity
    return totals


def _normalized(ingredient: Ingredient, lines: Sequence[ShoppingLine]) -> tuple[Amount, ...]:
    """Exact totals of one ingredient: the product unit first, then what cannot be
    converted (weights, volumes, then other units), never guessed."""
    product_unit = ingredient.default_unit
    product = 0.0
    has_product = False
    rest: list[ShoppingLine] = []
    for line in lines:
        assert line.quantity is not None
        converted = to_product_unit(ingredient, line.quantity, line.unit)
        if converted is None:
            rest.append(line)
        else:
            product += converted
            has_product = True
    out: list[Amount] = [Amount(product, product_unit)] if has_product else []
    by_unit = _sum_by_unit(rest)
    volumes = {unit: value for unit, value in by_unit.items() if unit in VOLUME_ML}
    if volumes:
        # Spoons stay spoons ("2 cucchiai", not "30 ml") and cups stay cups ("1 tazza")
        # unless millilitres are written; never millilitres for a solid (FIX-22).
        if len(volumes) == 1:
            ((unit, value),) = volumes.items()
        else:
            unit = next(u for u in ("ml", "cup", "tbsp", "tsp") if u in volumes)
            value = sum(v * VOLUME_ML[u] for u, v in volumes.items()) / VOLUME_ML[unit]
        by_unit = {u: v for u, v in by_unit.items() if u not in VOLUME_ML}
        by_unit[unit] = value
    order = {"g": 0, "ml": 1, "cup": 1, "tbsp": 1, "tsp": 1}
    for unit in sorted(by_unit, key=lambda u: (order.get(u, 2), u)):
        out.append(Amount(by_unit[unit], unit))
    return tuple(out)


def _same_text_amounts(lines: Sequence[ShoppingLine]) -> tuple[Amount, ...]:
    """Exact totals of an unrecognized text: only the very same unit is summed."""
    by_unit = _sum_by_unit(lines)
    return tuple(Amount(by_unit[unit], unit) for unit in sorted(by_unit))


def _entry(
    key: str,
    label: str,
    aisle: str,
    ingredient: Ingredient | None,
    lines: Sequence[ShoppingLine],
) -> NeedEntry:
    def amounts(group: Sequence[ShoppingLine]) -> tuple[Amount, ...]:
        quantified = [line for line in group if _has_quantity(line)]
        if ingredient is None:
            return _same_text_amounts(quantified)
        return _normalized(ingredient, quantified)

    by_slot: dict[SlotId, list[ShoppingLine]] = {}
    for line in lines:
        by_slot.setdefault(line.slot_id, []).append(line)
    origins = tuple(
        Origin(
            slot_id=slot_id,
            amounts=amounts(group),
            to_taste=any(not _has_quantity(line) for line in group),
        )
        for slot_id, group in sorted(by_slot.items())
    )
    return NeedEntry(
        key=key,
        label=label,
        aisle=aisle,
        ingredient_id=None if ingredient is None else ingredient.id,
        amounts=amounts(lines),
        to_taste=any(origin.to_taste for origin in origins),
        origins=origins,
    )


def aggregate(lines: Iterable[ShoppingLine], catalog: ShoppingCatalog) -> tuple[NeedEntry, ...]:
    """The need of the planned meals, one entry per ingredient or text, by label.

    Optional lines are left out (PIANO.md §4.6: "Le righe facoltative non entrano").
    """
    groups: dict[str, list[ShoppingLine]] = {}
    ingredients: dict[str, Ingredient] = {}
    for line in lines:
        if line.optional:
            continue
        ingredient = catalog.get(line.ingredient_id) if line.ingredient_id else None
        if ingredient is not None:
            key = item_key(ingredient.id, ingredient.name_it)
            ingredients[key] = ingredient
        else:
            key = item_key(None, line.label)
        groups.setdefault(key, []).append(line)

    entries: list[NeedEntry] = []
    for key, group in groups.items():
        ingredient = ingredients.get(key)
        if ingredient is None:
            entries.append(_entry(key, group[0].label, FALLBACK_AISLE, None, group))
        else:
            entries.append(_entry(key, ingredient.name_it, ingredient.aisle, ingredient, group))
    return tuple(sorted(entries, key=lambda e: (e.label.casefold(), e.key)))


# --- 3. indicative quantity -------------------------------------------------------------


class QuantityKind(StrEnum):
    """How the client words a quantity (namespace ``quantity`` of the translations)."""

    ABOUT = "about"  # "circa 20 g", "circa 1,25 kg": a rounded weight or volume
    AMOUNT = "amount"  # "1 kg": an exact amount (a whole usual package, a prefill)
    COUNT = "count"  # "4" pieces, "1 mazzetto", "2 teste": whole units
    PACKAGES = "packages"  # "1 confezione da 6": ``display.amount`` packs of ``package_size``


@dataclass(frozen=True, slots=True)
class IndicativeQuantity:
    """A quantity for the list, as data: the client turns it into words.

    ``display`` holds the number and the unit code (``piece``, ``bunch``, ``head``,
    ``pack``, ``g``/``kg``, ``ml``/``l``, ``tbsp``, ``tsp``…); ``package_size`` is the
    content of one pack (pieces, or the product unit), only for ``PACKAGES``.
    """

    kind: QuantityKind
    display: DisplayQuantity
    package_size: float | None = None


def _whole(value: float) -> int:
    return max(1, math.ceil(value - EPSILON))


def purchase_units(ingredient: Ingredient, amounts: Sequence[Amount]) -> int:
    """How many purchase units (bunches, heads, packs) the amounts need, at least 1.

    Amounts already in the purchase unit count as they are; everything convertible is
    summed in grams first and divided by ``purchase_unit_g`` (basil 15 g + 10 g → 1
    bunch); without ``purchase_unit_g`` the grams count as 1 unit (garlic → 1 head);
    every amount that cannot be converted adds 1 unit.
    """
    unit = ingredient.purchase_unit
    units = 0.0
    grams = 0.0
    has_grams = False
    for amount in amounts:
        if amount.unit == unit:
            units += amount.quantity
            continue
        converted = to_grams(ingredient, amount.quantity, amount.unit)
        if converted is None:
            units += 1
        else:
            grams += converted
            has_grams = True
    if has_grams:
        per_unit = ingredient.purchase_unit_g
        units += grams / per_unit if per_unit else 1
    return _whole(units)


def _plain(amount: Amount) -> IndicativeQuantity:
    """A single amount: "circa" for weights, volumes and spoons, whole units otherwise."""
    if amount.unit in MASS_VOLUME_UNITS or amount.unit in VOLUME_ML:
        return IndicativeQuantity(QuantityKind.ABOUT, display_total(amount.quantity, amount.unit))
    return IndicativeQuantity(QuantityKind.COUNT, display_total(amount.quantity, amount.unit))


def _packages(count: int, size: float) -> IndicativeQuantity:
    return IndicativeQuantity(
        QuantityKind.PACKAGES, DisplayQuantity(float(count), "pack", count), package_size=size
    )


def indicative_quantity(
    ingredient: Ingredient | None, amounts: Sequence[Amount]
) -> tuple[IndicativeQuantity, ...]:
    """How the list shows these amounts (PIANO.md §4.6, "Quantità solo indicative").

    - an ingredient with a ``purchase_unit``: whole purchase units ("1 mazzetto");
    - an ingredient sold in packs of ``package_size`` pieces: whole packs
      ("1 confezione da 6");
    - otherwise one quantity per amount, rounded **up**: "circa 20 g" for weights,
      volumes and spoons, whole numbers for pieces ("4").

    ``amounts`` are exact (``NeedEntry.amounts``, or what is left after the pantry,
    computed by T40). No amounts (q.b. only) → nothing to show.
    """
    positive = [a for a in amounts if a.quantity > EPSILON]
    if not positive:
        return ()
    if ingredient is not None and ingredient.purchase_unit:
        units = purchase_units(ingredient, positive)
        display = DisplayQuantity(float(units), ingredient.purchase_unit, units)
        return (IndicativeQuantity(QuantityKind.COUNT, display),)
    if ingredient is not None and ingredient.package_size:
        size = ingredient.package_size
        pieces = [a for a in positive if a.unit in PIECE_UNITS]
        others = [a for a in positive if a.unit not in PIECE_UNITS]
        out: list[IndicativeQuantity] = []
        if pieces:
            total = _whole(sum(a.quantity for a in pieces))
            out.append(_packages(_whole(total / size), size))
        return (*out, *(_plain(a) for a in others))
    return tuple(_plain(a) for a in positive)


# --- 4. quantity proposed when checking an item off -------------------------------------


@dataclass(frozen=True, slots=True)
class Prefill:
    """The quantity proposed when an item is checked off (PIANO.md §4.6, "Spunta").

    ``shown`` is what the client shows ("4 zucchine", "1 kg", "1 confezione da 6");
    ``amount`` is the same quantity in ``unit`` (the product unit), the amount of the
    pantry ``purchase`` event, or ``None`` when it cannot be known (a head of garlic):
    the purchase is then recorded without a quantity.
    """

    shown: IndicativeQuantity
    amount: float | None
    unit: str


def prefill_quantity(ingredient: Ingredient, amounts: Sequence[Amount]) -> Prefill | None:
    """The need rounded up to what one buys: packs, purchase units, usual packages,
    whole pieces or a readable amount. ``None`` when there is no amount (q.b. only).

    In order: packs of ``package_size`` (eggs: 6); purchase units (basil: 1 bunch =
    30 g); multiples of ``usual_package`` (rice 340 g → 1 kg; stock cubes → 1 pack of
    10); whole pieces through ``piece_weight_g`` (zucchini 600 g → 4); whole pieces
    of a counted product; otherwise the total rounded up. Amounts that cannot be
    converted to the product unit are left out of ``amount`` (the pantry then
    estimates less, never more: PIANO.md §1); if nothing converts, ``amount`` is
    ``None`` and ``shown`` is the indicative quantity.
    """
    unit = ingredient.default_unit
    positive = [a for a in amounts if a.quantity > EPSILON]
    if not positive:
        return None
    if ingredient.purchase_unit:
        count = purchase_units(ingredient, positive)
        shown = IndicativeQuantity(
            QuantityKind.COUNT, DisplayQuantity(float(count), ingredient.purchase_unit, count)
        )
        return Prefill(shown, convert(ingredient, count, ingredient.purchase_unit, unit), unit)
    need = sum(a.quantity for a in positive if _same_unit(a.unit, unit))
    if need <= EPSILON:
        return Prefill(indicative_quantity(ingredient, positive)[0], None, unit)
    if ingredient.package_size and unit == "piece":
        size = ingredient.package_size
        packs = _whole(_whole(need) / size)
        return Prefill(_packages(packs, size), float(packs * size), unit)
    package = ingredient.usual_package
    if package is not None and package.unit == unit:
        packs = _whole(need / package.amount)
        total = packs * package.amount
        if unit == "piece":
            return Prefill(_packages(packs, package.amount), total, unit)
        shown = IndicativeQuantity(QuantityKind.AMOUNT, round_quantity(total, unit))
        return Prefill(shown, total, unit)
    if unit == "piece":
        pieces = _whole(need)
    elif ingredient.piece_weight_g:
        in_pieces = convert(ingredient, need, unit, "piece")
        pieces = _whole(in_pieces) if in_pieces is not None else 0
    else:
        pieces = 0
    if pieces:
        shown = IndicativeQuantity(
            QuantityKind.COUNT, DisplayQuantity(float(pieces), "piece", pieces)
        )
        return Prefill(shown, convert(ingredient, pieces, "piece", unit), unit)
    total = round_up_total(need, unit)
    return Prefill(
        IndicativeQuantity(QuantityKind.AMOUNT, round_quantity(total, unit)), total, unit
    )


# --- 5. the list (T40) ------------------------------------------------------------------

#: D3 (PIANO.md §0): a product **never seen** by the pantry and needed by a planned
#: recipe. Fresh → to buy; long-life → "Controlla prima di uscire". The one place to
#: change the decision.
UNSEEN_RULE: Mapping[Kind, CheckDecision] = {"fresh": "buy", "long_life": "check"}

#: D10 options (PIANO.md §0) for an unrecognized line the pantry knows only by its text
#: (ticked once): no use ever lowers it (§4.3, "in dispensa non si traccia").
#: ``always_buy``: always to buy (except in today's cart); ``until_used_buy`` /
#: ``until_used_check``: it follows the pantry state until a done meal that uses it falls
#: on or after the last alignment (purchase or answer), then to buy / "Controlla".
UnrecognizedRule = Literal["always_buy", "until_used_buy", "until_used_check"]

#: D10 (PIANO.md §0): the one place to change the decision. "Controlla" is rule 11 of
#: §4.8 (no "buy" without an explicit answer) and costs no tap: unanswered it is bought.
UNRECOGNIZED_RULE: UnrecognizedRule = "until_used_check"

#: How far back the plan is read to find the done meals that used an unrecognized item
#: (``plan_window``): beyond ``MEDIUM_DAYS`` the pantry trusts no estimate anyway (rule 7),
#: and an unrecognized item aligned before the window counts as used up (in doubt, check).
UNRECOGNIZED_LOOKBACK_DAYS = MEDIUM_DAYS

#: Never in the list from the plan or the pantry: tap water is recognized in recipes but
#: never bought (T06). A manual item still enters (the user asked for it).
NEVER_SHOPPED: frozenset[IngredientId] = frozenset({"water"})

#: The only kind of slot whose recipe adds to the list (leftovers, free, out add nothing).
RECIPE_SLOT = "recipe"

#: Order of the two meals of a day in "a cosa serve".
_MEAL_ORDER: Mapping[str, int] = {"lunch": 0, "dinner": 1}

#: Where an item is shown: ``buy`` (to buy, by aisle), ``check`` ("Controlla prima di
#: uscire", on top), ``cart`` ("Nel carrello": ticked today, struck through at the end).
Section = Literal["buy", "check", "cart"]


@dataclass(frozen=True, slots=True)
class PlannedMeal:
    """One slot of the plan, as the service reads it (T41).

    ``kind`` is the ``meal_slot.kind`` code; only ``recipe`` slots add to the list.
    ``cooked`` is true when the slot has ``cooked_at`` (cooked with the cooking mode):
    such a meal is done even on the day itself. ``lines`` are the recipe lines as
    saved (``ParsedLine``); optional lines are left out by ``aggregate``.
    """

    slot_id: SlotId
    on: date
    meal: str
    kind: str
    recipe_title: str = ""
    recipe_servings: int = 1
    servings: int = 1
    lines: tuple[ParsedLine, ...] = ()
    skipped: bool = False
    cooked: bool = False


@dataclass(frozen=True, slots=True)
class ManualItem:
    """A ``shopping_manual_item`` still open (or ticked today, then also in the cart)."""

    id: int
    label: str
    ingredient_id: IngredientId | None = None
    aisle: str = FALLBACK_AISLE

    @property
    def key(self) -> str:
        return item_key(self.ingredient_id, self.label)


@dataclass(frozen=True, slots=True)
class ItemUse:
    """ "A cosa serve": one meal that uses the item and how much ("risotto (mar) 400 g").

    ``amounts`` are the meal's quantities rounded **up** for display (none if "q.b.");
    ``to_taste`` is true when the meal uses the item without a quantity.
    """

    slot_id: SlotId
    on: date
    meal: str
    recipe_title: str
    amounts: tuple[DisplayQuantity, ...]
    to_taste: bool


@dataclass(frozen=True, slots=True)
class ListItem:
    """One item of the list, identified by ``key`` (``item_key``: tick, cart, aisle).

    - ``quantity``: what to buy, indicative and rounded up; when the pantry holds a
      trusted part of the need, the difference (PIANO.md §4.6);
    - ``needed``: what the meals need until Sunday (shown in "Controlla", §4.7);
    - ``prefill``: the quantity proposed when the item is ticked (``None``: no amount,
      the purchase is recorded without a quantity);
    - ``uses``: "a cosa serve", by date and meal;
    - ``manual_ids``: the manual items behind this item (empty if none);
    - ``need_amount``: the exact need until Sunday in the product unit (``None``: not
      quantified), the ``amount`` of a "ce l'ho" event and the ``need`` of
      ``pantry.calibrate`` when "Controlla" is answered.
    """

    key: str
    label: str
    ingredient_id: IngredientId | None
    aisle: str
    section: Section
    quantity: tuple[IndicativeQuantity, ...] = ()
    needed: tuple[IndicativeQuantity, ...] = ()
    prefill: Prefill | None = None
    uses: tuple[ItemUse, ...] = ()
    manual_ids: tuple[int, ...] = ()
    need_amount: float | None = None


@dataclass(frozen=True, slots=True)
class AisleGroup:
    """The items to buy of one aisle, by label."""

    aisle: str
    items: tuple[ListItem, ...]


@dataclass(frozen=True, slots=True)
class ShoppingList:
    """The list of one day (always derived: ``build_list`` at every read).

    ``check`` is "Controlla prima di uscire" (on top, in aisle order); ``aisles`` the
    items to buy grouped by aisle in the user's order; ``cart`` the items ticked today.
    """

    check: tuple[ListItem, ...]
    aisles: tuple[AisleGroup, ...]
    cart: tuple[ListItem, ...]

    @property
    def to_buy(self) -> tuple[ListItem, ...]:
        """The items to buy, in aisle order (without "Controlla")."""
        return tuple(item for group in self.aisles for item in group.items)

    @property
    def items_to_buy(self) -> tuple[ListItem, ...]:
        """Items to buy **including** "Controlla" items without an answer (PIANO.md §4.7:
        in doubt, buy): what "Invia a Bring!" sends and "Ho fatto la spesa" proposes.

        An answered item is no longer in ``check``: "ce l'ho" removes it, "da comprare"
        moves it to ``to_buy``; so every item still in ``check`` is unanswered.
        """
        return self.check + self.to_buy


def week_bounds(day: date) -> tuple[date, date]:
    """Monday and Sunday of the week of ``day`` (week = Monday to Sunday)."""
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=6)


def horizon(today: date) -> tuple[date, date]:
    """First and last day of the list: ``today`` → Sunday of the week of ``today``.

    On Monday the horizon is the whole new week (PIANO.md §4.6, "Orizzonte").
    """
    return today, week_bounds(today)[1]


def plan_window(today: date) -> tuple[date, date]:
    """The slots ``build_list`` must receive: from ``UNRECOGNIZED_LOOKBACK_DAYS`` before
    ``today`` (the done meals that used an unrecognized item, D10) to Sunday."""
    return today - timedelta(days=UNRECOGNIZED_LOOKBACK_DAYS), horizon(today)[1]


def last_unrecognized_uses(
    meals: Iterable[PlannedMeal], today: date, catalog: ShoppingCatalog
) -> dict[str, date]:
    """``item_key`` → day of the last **done** meal that uses each unrecognized item (a
    line with no ingredient, or with an id no longer in the catalog). Optional lines
    are left out, as in the need."""
    last: dict[str, date] = {}
    for meal in meals:
        if not is_done(MealRecord(meal.on, meal.kind, meal.skipped, meal.cooked), today):
            continue
        for entry in plan_need((meal,), catalog):
            if entry.ingredient_id is None:
                last[entry.key] = max(meal.on, last.get(entry.key, meal.on))
    return last


def is_used_up(state: PantryState, last_use: date | None, window_start: date) -> bool:
    """D10: an unrecognized item known to the pantry is no longer trusted at home when a
    done meal used it on or after the last alignment (same day included: the meal may
    come after the purchase), or when the alignment is older than the plan read
    (``window_start``: the uses since then are unknown)."""
    aligned = state.aligned_on
    if aligned is None or aligned < window_start:
        return True
    return last_use is not None and last_use >= aligned


def meals_in_horizon(meals: Iterable[PlannedMeal], today: date) -> tuple[PlannedMeal, ...]:
    """The meals whose recipe the list must buy for: ``recipe`` slots from ``today`` to
    Sunday, not skipped and not done yet (a meal of today is done only if cooked)."""
    first, last = horizon(today)
    return tuple(
        meal
        for meal in meals
        if meal.kind == RECIPE_SLOT
        and not meal.skipped
        and not meal.cooked
        and first <= meal.on <= last
    )


def plan_need(meals: Iterable[PlannedMeal], catalog: ShoppingCatalog) -> tuple[NeedEntry, ...]:
    """The need of ``meals`` (all of them: filter with ``meals_in_horizon`` first)."""
    lines: list[ShoppingLine] = []
    for meal in meals:
        lines.extend(
            shopping_lines(meal.slot_id, meal.lines, catalog, meal.recipe_servings, meal.servings)
        )
    return aggregate(lines, catalog)


def _product_need(entry: NeedEntry, ingredient: Ingredient | None) -> float | None:
    """The need in the product unit, or ``None`` (only "q.b." or unconvertible lines)."""
    if ingredient is None or not entry.amounts:
        return None
    first = entry.amounts[0]
    return first.quantity if first.unit == ingredient.default_unit else None


def _unconverted(entry: NeedEntry, ingredient: Ingredient | None) -> tuple[Amount, ...]:
    """The amounts of the entry that are not in the product unit."""
    if _product_need(entry, ingredient) is None:
        return entry.amounts
    return entry.amounts[1:]


def is_never_seen(state: PantryState | None) -> bool:
    """No state, or a state never aligned by a purchase or an answer (D3)."""
    return state is None or state.status == "sconosciuto"


def decide(
    entry: NeedEntry,
    ingredient: Ingredient | None,
    state: PantryState | None,
    *,
    used_up: bool = False,
) -> CheckDecision:
    """What the list does with an item needed by the planned meals (PIANO.md §4.6).

    - not recognized and unknown to the pantry → ``buy`` (with its original text);
    - not recognized and known to the pantry → D10 (``UNRECOGNIZED_RULE``): always
      ``buy``, or the pantry state until ``used_up`` (``is_used_up``), then ``buy`` or
      ``check``;
    - never seen by the pantry → D3 (``UNSEEN_RULE``), by the pantry's or the
      catalog's kind;
    - otherwise ``pantry.needs_check`` with the need in the product unit (``None`` for
      "q.b." lines: they enter only according to the pantry state). When part of the
      need cannot be converted and the pantry has a quantity, "enough" is not certain:
      ``check``, unless "ce l'ho" / "Abbastanza" was answered and no meal used it since
      (``answered_present``: the answer covers the whole need, FIX-17).
    """
    if ingredient is None and (state is None or UNRECOGNIZED_RULE == "always_buy"):
        return "buy"
    if is_never_seen(state):
        kind: Kind = state.kind if state is not None else _kind(ingredient)
        return UNSEEN_RULE[kind]
    assert state is not None
    decision = needs_check(state, _product_need(entry, ingredient))
    unconverted = _unconverted(entry, ingredient)
    if decision == "none" and state.amount is not None and unconverted:
        return "none" if answered_present(state) else "check"
    if decision == "none" and ingredient is None and used_up:
        return "buy" if UNRECOGNIZED_RULE == "until_used_buy" else "check"
    return decision


def answered_present(state: PantryState) -> bool:
    """ "Ce l'ho" / "Abbastanza" is the pantry's last alignment and no use came after it
    (the amount is still the one the answer fixed, no use of unknown quantity)."""
    return (
        bool(state.reasons)
        and state.reasons[0] in (Reason.ANSWERED_HAVE, Reason.ANSWERED_ENOUGH)
        and state.amount == state.reference_amount
        and Reason.UNKNOWN_USE not in state.reasons
    )


def _kind(ingredient: Ingredient | None) -> Kind:
    """The catalog's kind (validated at startup: ``fresh`` or ``long_life``)."""
    assert ingredient is not None
    return "fresh" if ingredient.kind == "fresh" else "long_life"


def _trusted_amount(state: PantryState | None) -> float | None:
    """What the pantry surely holds, or ``None`` when its estimate cannot be used to
    buy less: unknown, uncertain, low, finished, answered, or low confidence."""
    if (
        state is None
        or state.amount is None
        or state.amount <= EPSILON
        or state.answer is not None
        or state.status not in ("in_casa", "ok")
        or state.confidence == "low"
    ):
        return None
    return state.amount


def to_buy_amounts(
    entry: NeedEntry, ingredient: Ingredient | None, state: PantryState | None
) -> tuple[Amount, ...]:
    """The exact amounts to buy: the need, minus what the pantry trustedly holds.

    Only the amount in the product unit is reduced. If the pantry seems to hold all of
    it (the item is in the list only because the estimate is not sure), the whole
    need is bought: in doubt, buy (PIANO.md §4.7).
    """
    need = _product_need(entry, ingredient)
    held = _trusted_amount(state)
    if need is None or held is None or ingredient is None:
        return entry.amounts
    rest = need - held
    if rest <= EPSILON:
        return entry.amounts
    return (Amount(rest, ingredient.default_unit), *entry.amounts[1:])


def _uses(entry: NeedEntry, meals: Mapping[SlotId, PlannedMeal]) -> tuple[ItemUse, ...]:
    uses = [
        ItemUse(
            slot_id=origin.slot_id,
            on=meals[origin.slot_id].on,
            meal=meals[origin.slot_id].meal,
            recipe_title=meals[origin.slot_id].recipe_title,
            amounts=tuple(display_total(a.quantity, a.unit) for a in origin.amounts),
            to_taste=origin.to_taste,
        )
        for origin in entry.origins
        if origin.slot_id in meals
    ]
    return tuple(sorted(uses, key=lambda use: (use.on, _MEAL_ORDER.get(use.meal, 2), use.slot_id)))


@dataclass(slots=True)
class _Draft:
    """An item while the list is built (private, mutable on purpose)."""

    key: str
    label: str
    ingredient_id: IngredientId | None
    aisle: str
    decision: CheckDecision
    quantity: tuple[IndicativeQuantity, ...] = ()
    needed: tuple[IndicativeQuantity, ...] = ()
    prefill: Prefill | None = None
    uses: tuple[ItemUse, ...] = ()
    manual_ids: tuple[int, ...] = ()
    need_amount: float | None = None


def _need_draft(
    entry: NeedEntry,
    catalog: ShoppingCatalog,
    state: PantryState | None,
    meals: Mapping[SlotId, PlannedMeal],
    used_up: bool,
) -> _Draft:
    ingredient = catalog.get(entry.ingredient_id) if entry.ingredient_id else None
    amounts = to_buy_amounts(entry, ingredient, state)
    return _Draft(
        key=entry.key,
        label=entry.label,
        ingredient_id=entry.ingredient_id,
        aisle=entry.aisle,
        decision=decide(entry, ingredient, state, used_up=used_up),
        quantity=indicative_quantity(ingredient, amounts),
        needed=indicative_quantity(ingredient, entry.amounts),
        prefill=prefill_quantity(ingredient, amounts) if ingredient is not None else None,
        uses=_uses(entry, meals),
        need_amount=_product_need(entry, ingredient),
    )


def _bare_draft(key: str, catalog: ShoppingCatalog, decision: CheckDecision) -> _Draft:
    """An item known only by its key (a stock product, a ticked item no longer needed)."""
    ingredient = catalog.get(key)
    if ingredient is None:
        return _Draft(key, key, None, FALLBACK_AISLE, decision)
    return _Draft(key, ingredient.name_it, ingredient.id, ingredient.aisle, decision)


def _section(draft: _Draft, cart: Collection[str]) -> Section | None:
    if draft.key in cart:
        return "cart"
    if draft.manual_ids or draft.decision == "buy":
        return "buy"
    if draft.decision == "check":
        return "check"
    return None


def build_list(
    plan_needs: Iterable[PlannedMeal],
    pantry_states: Mapping[str, PantryState],
    manual_items: Iterable[ManualItem],
    today: date,
    *,
    catalog: ShoppingCatalog,
    aisle_order: Sequence[str],
    aisle_overrides: Mapping[str, str] | None = None,
    cart: Collection[str] = frozenset(),
) -> ShoppingList:
    """The shopping list of ``today`` (PIANO.md §4.6 and §4.7), always derived.

    - ``plan_needs``: the slots of the plan of ``plan_window(today)``; only the meals
      of ``meals_in_horizon`` add a need, the done ones tell when an unrecognized item
      was used up (D10, ``last_unrecognized_uses``);
    - ``pantry_states``: ``pantry.estimate`` of every pantry product, by ``item_key``
      (a missing key = never seen by the pantry);
    - ``manual_items``: the open manual items (always to buy);
    - ``aisle_order``: the aisles in the user's order; ``aisle_overrides``:
      ``item_key → aisle`` for the items moved by the user;
    - ``cart``: the ``item_key`` ticked today ("Nel carrello"): shown in ``cart``
      whatever the plan says, so a ticked item never disappears the same day.

    An item enters when the planned meals need it and the pantry says ``buy`` or
    ``check`` (``decide``); stock products "sta finendo"/finished (``buy``) or with
    their purchase rhythm due (``check``) enter even with no meal; manual items always.
    """
    overrides = aisle_overrides or {}
    slots = tuple(plan_needs)
    meals = meals_in_horizon(slots, today)
    by_slot = {meal.slot_id: meal for meal in meals}
    last_uses = last_unrecognized_uses(slots, today, catalog)
    window_start = plan_window(today)[0]

    drafts: dict[str, _Draft] = {}
    for entry in plan_need(meals, catalog):
        if entry.ingredient_id in NEVER_SHOPPED:
            continue
        state = pantry_states.get(entry.key)
        used_up = state is not None and is_used_up(state, last_uses.get(entry.key), window_start)
        drafts[entry.key] = _need_draft(entry, catalog, state, by_slot, used_up)

    for key, state in sorted(pantry_states.items()):
        if key in drafts or key in NEVER_SHOPPED or not state.is_stock:
            continue
        decision = needs_check(state, 0.0)
        if decision != "none":
            drafts[key] = _bare_draft(key, catalog, decision)

    for manual in manual_items:
        key = manual.key
        draft = drafts.get(key)
        if draft is None:
            draft = _Draft(key, manual.label, manual.ingredient_id, manual.aisle, "buy")
            drafts[key] = draft
        draft.manual_ids = (*draft.manual_ids, manual.id)

    for key in sorted(set(cart) - drafts.keys()):
        drafts[key] = _bare_draft(key, catalog, "none")

    rank = {aisle: position for position, aisle in enumerate(aisle_order)}

    def order(item: ListItem) -> tuple[int, str, str, str]:
        return (rank.get(item.aisle, len(rank)), item.aisle, item.label.casefold(), item.key)

    sections: dict[Section, list[ListItem]] = {"buy": [], "check": [], "cart": []}
    for draft in drafts.values():
        section = _section(draft, cart)
        if section is None:
            continue
        sections[section].append(
            ListItem(
                key=draft.key,
                label=draft.label,
                ingredient_id=draft.ingredient_id,
                aisle=overrides.get(draft.key, draft.aisle),
                section=section,
                quantity=draft.quantity,
                needed=draft.needed,
                prefill=draft.prefill,
                uses=draft.uses,
                manual_ids=tuple(sorted(draft.manual_ids)),
                need_amount=draft.need_amount,
            )
        )

    groups: dict[str, list[ListItem]] = {}
    for item in sorted(sections["buy"], key=order):
        groups.setdefault(item.aisle, []).append(item)
    return ShoppingList(
        check=tuple(sorted(sections["check"], key=order)),
        aisles=tuple(AisleGroup(aisle, tuple(items)) for aisle, items in groups.items()),
        cart=tuple(sorted(sections["cart"], key=lambda i: (i.label.casefold(), i.key))),
    )


# --- 6. ticking items off (T41) ---------------------------------------------------------

#: D1 (PIANO.md §0): "Ho fatto la spesa" — a sheet with the items still to buy, all
#: selected; "Conferma" marks the selected ones bought with the rules of the tick. The
#: one place to turn it off (the page hides the button, the route answers 404).
BULK_PURCHASE_ENABLED = True

#: Units a bought quantity can be typed in (pieces, weight, packs: PIANO.md §4.6).
PurchaseUnit = Literal["g", "ml", "piece", "pack"]


def enters_pantry(item: ListItem) -> bool:
    """Whether ticking ``item`` writes a purchase in the pantry (PIANO.md §4.6, §4.3).

    A catalog product does (except ``NEVER_SHOPPED``); an unrecognized line of a planned
    recipe does too, as a product known by its text, so that it is not bought again the
    next day (D10). A manual item written as free text that no meal uses is not a pantry
    product ("detersivo"): it only goes to the cart.
    """
    if item.ingredient_id is not None:
        return item.ingredient_id not in NEVER_SHOPPED
    return bool(item.uses)


def purchase_units_offered(ingredient: Ingredient | None, product_unit: str) -> tuple[str, ...]:
    """The units offered to change a bought quantity: the product unit, pieces when a
    piece has a known weight, packs when the catalog knows the pieces per pack or a usual
    package in the product unit. A product known by its text: its unit only."""
    units = [product_unit]
    if ingredient is None:
        return tuple(units)
    if product_unit != "piece" and ingredient.piece_weight_g:
        units.append("piece")
    package = ingredient.usual_package
    has_pack = (ingredient.package_size and product_unit == "piece") or (
        package is not None and package.unit == product_unit
    )
    if has_pack:
        units.append("pack")
    return tuple(units)


def pack_pieces(ingredient: Ingredient | None, pack_size: float | None) -> float | None:
    """Pieces in one pack: the size typed by the user, else the catalog's ``package_size``
    (``None`` when neither is known: the usual package then decides)."""
    if pack_size is not None:
        return pack_size
    if ingredient is not None and ingredient.package_size:
        return float(ingredient.package_size)
    return None


def purchased_quantity(
    ingredient: Ingredient | None, amount: float | None, unit: str
) -> IndicativeQuantity | None:
    """How the cart shows a bought ``amount`` (product unit): as it was proposed when it
    is a whole purchase form ("4 zucchine", "1 kg", "1 confezione da 6"), otherwise
    "circa …". ``None`` for a purchase without a quantity."""
    if amount is None or amount <= EPSILON:
        return None
    bought = (Amount(amount, unit),)
    if ingredient is None:
        return _plain(bought[0])
    proposed = prefill_quantity(ingredient, bought)
    if (
        proposed is not None
        and proposed.amount is not None
        and abs(proposed.amount - amount) <= EPSILON * max(1.0, amount)
    ):
        return proposed.shown
    return _plain(bought[0])
