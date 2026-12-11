"""Shopping list of a week (T24, PIANO.md §4.5): from planned meals to things to buy.

Pure functions, no I/O. The service (``app.services.shopping``) loads the planned
meals and the recipe lines, this module turns them into list items:

1. ``shopping_lines``: each line of a planned recipe scaled to the meal's servings
   with **the** scaling function of the project (``app.domain.scaling``, T16), keeping
   the **exact** quantity (never rounded per line, Lezioni §6.2);
2. ``aggregate``: lines grouped by ingredient and section, quantities summed in a
   common unit and rounded **up** on the totals only:

   - ``buy``: what to buy. An ingredient with a ``purchase_unit`` (basil → bunch,
     garlic → head) is counted in that unit: every convertible quantity is summed in
     grams first (g; ml and spoons through the density; pieces through
     ``piece_weight_g``; the purchase unit through ``purchase_unit_g``), then divided by
     ``purchase_unit_g`` and rounded up (basil 15 g + 10 g → 1 bunch); without
     ``purchase_unit_g`` the grams count as 1 unit (garlic → 1 head); every line that
     cannot be converted adds 1 unit (rosemary "2 rametti" → 1 bunch). Otherwise the
     quantities are normalized (g, ml, spoons, pieces) towards the catalog's default
     unit and incompatible units stay **separate items** (nothing is guessed). Eggs
     and other entries with ``package_size`` are rounded up to whole packages;
   - ``check`` ("Controlla di avere"): q.b. lines, lines without quantity and pinches
     (decision D32), once per ingredient, unless the same ingredient is already bought;
   - ``optional``: optional lines (decision D4 (c), in ``OPTIONAL_SECTION``).

   A line that is not mapped (or points to an id no longer in the catalog) **never
   disappears**: it becomes an item with its own text, summed only with lines of the
   very same text and unit;
3. ``carry_over``: on regeneration, the checks of the old ``plan`` items move to the
   new items with the same key (ingredient id or normalized text, unit, section).
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol

from app.domain.catalog import UNITS, normalize
from app.domain.scaling import (
    COUNT_UNITS,
    EPSILON,
    MASS_VOLUME_UNITS,
    DisplayQuantity,
    Rounding,
    round_quantity,
    scale_lines,
    split_amount,
)
from app.domain.types import (
    IngredientId,
    ParsedLine,
    Reason,
    ShoppingEntry,
    ShoppingLine,
    SlotId,
)

# --- sections, aisles, units ------------------------------------------------------------


class Section(StrEnum):
    BUY = "buy"
    CHECK = "check"  # "controlla di avere": q.b. lines
    OPTIONAL = "optional"  # optional ingredients, decision D4 (c)


#: Display order of the sections.
SECTION_ORDER: tuple[Section, ...] = (Section.BUY, Section.CHECK, Section.OPTIONAL)

#: Decision D4, decided by the owner on 2026-12-10: (c), optional ingredients in a
#: separate "facoltativi" section. The one place to change it: ``Section.BUY`` would
#: include them like the other items (option a), ``None`` would leave them out (b).
OPTIONAL_SECTION: Section | None = Section.OPTIONAL

#: Decision D32 (provisional, PIANO §0): a quantity in these units is not something one
#: buys ("un pizzico di sale"), so the line goes to "Controlla di avere" like a q.b.
#: line. An empty set would list it to buy ("1 pizzico").
CHECK_UNITS: frozenset[str] = frozenset({"pinch"})

#: Aisle of an item whose ingredient is unknown (not mapped, or a manual item).
FALLBACK_AISLE = "other"

#: Millilitres in a spoon (Lezioni §6.2).
SPOON_ML: Mapping[str, float] = {"tbsp": 15.0, "tsp": 5.0}
VOLUME_UNITS: frozenset[str] = frozenset({"ml", *SPOON_ML})


class _ShoppingIngredient(Protocol):
    """What the list needs of a catalog entry (``app.domain.catalog.Ingredient``)."""

    @property
    def id(self) -> IngredientId: ...
    @property
    def name_it(self) -> str: ...
    @property
    def aisle(self) -> str: ...
    @property
    def default_unit(self) -> str: ...
    @property
    def scale_type(self) -> str: ...
    @property
    def density_g_per_ml(self) -> float | None: ...
    @property
    def piece_weight_g(self) -> float | None: ...
    @property
    def purchase_unit(self) -> str | None: ...
    @property
    def purchase_unit_g(self) -> float | None: ...
    @property
    def package_size(self) -> int | None: ...


class ShoppingCatalog(Protocol):
    """The YAML catalog (T05) or the catalog merged with the custom ingredients (T15)."""

    def get(self, ingredient_id: IngredientId, /) -> _ShoppingIngredient | None: ...


# --- 1. lines of the planned meals ------------------------------------------------------


#: Words that join an amount to the name ("400 g **di** pomodori"), dropped from the
#: start of a label once the amount has been taken out.
_LEADING_CONNECTORS: frozenset[str] = frozenset(
    {"di", "d'", "del", "dello", "della", "dei", "degli", "delle", "of"}
)


def line_label(line: ParsedLine) -> str:
    """Text of a line for the list: without its amount when it can be taken out safely.

    "pomodori san marzano 400 g" and "400 g di pomodori san marzano" → "pomodori san
    marzano" (the amount is shown apart, scaled); anything ambiguous keeps the whole
    original text. Only the amount and the joining word go: no word of the name.
    """
    whole = " ".join(line.raw_text.split())
    split = split_amount(line.raw_text, line.quantity, line.unit)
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

    g, ml and spoons use the readable steps of ``round_quantity`` (T16) upwards
    (337 g → 340 g, 1234 g → 1250 g); every other unit (pieces, bunches, pinches…)
    goes to the next whole number, at least 1 for a positive value.
    """
    if value <= EPSILON:
        return 0.0
    if unit is not None and (unit in MASS_VOLUME_UNITS or unit in SPOON_ML):
        rounded = round_quantity(value, unit, Rounding.UP)
        return rounded.amount * 1000 if rounded.unit in ("kg", "l") else rounded.amount
    return float(max(1, math.ceil(value - EPSILON)))


def display_of(quantity: float | None, unit: str | None) -> DisplayQuantity | None:
    """How the client shows a stored (already rounded) quantity: "1,25 kg", "2½ cucchiai"."""
    if quantity is None:
        return None
    if unit is None:
        whole = math.floor(quantity + EPSILON)
        return DisplayQuantity(float(round(quantity, 6)), "piece", whole)
    if unit in MASS_VOLUME_UNITS or unit in SPOON_ML or unit in COUNT_UNITS:
        if quantity <= EPSILON:
            return DisplayQuantity(0.0, unit, 0)
        return round_quantity(quantity, unit, Rounding.UP)
    return DisplayQuantity(float(round(quantity, 6)), unit, math.floor(quantity + EPSILON))


# --- 2. aggregation ---------------------------------------------------------------------


def item_key(section: str, ingredient_id: IngredientId | None, label: str, unit: str | None) -> str:
    """Identity of an item across regenerations: section, ingredient (or text), unit."""
    what = f"id:{ingredient_id}" if ingredient_id else f"text:{normalize(label)}"
    return f"{section}|{what}|{unit or ''}"


def section_of(line: ShoppingLine) -> Section | None:
    """Section of a line; ``None`` = not in the list (only if D4 is set to exclude)."""
    if line.optional:
        return OPTIONAL_SECTION
    if line.quantity is None or line.unit in CHECK_UNITS:
        return Section.CHECK
    return Section.BUY


def _piece_unit(ingredient: _ShoppingIngredient) -> str:
    """The countable unit ``piece_weight_g`` refers to (a clove of garlic, a stalk…)."""
    default = ingredient.default_unit
    return default if default in COUNT_UNITS else "piece"


def to_grams(ingredient: _ShoppingIngredient, quantity: float, unit: str | None) -> float | None:
    """Grams of a quantity of ``ingredient``, or ``None`` when it cannot be converted."""
    if unit == "g":
        return quantity
    if unit in VOLUME_UNITS:
        millilitres = quantity * SPOON_ML.get(unit, 1.0)
        density = ingredient.density_g_per_ml
        return millilitres * density if density else None
    if unit is not None and unit == ingredient.purchase_unit and ingredient.purchase_unit_g:
        return quantity * ingredient.purchase_unit_g
    if ingredient.piece_weight_g and unit == _piece_unit(ingredient):
        return quantity * ingredient.piece_weight_g
    return None


def purchase_units(ingredient: _ShoppingIngredient, lines: Sequence[ShoppingLine]) -> int:
    """How many purchase units (bunches, heads, packs…) the lines need, at least 1."""
    unit = ingredient.purchase_unit
    direct = 0.0  # quantities already written in the purchase unit
    grams = 0.0
    has_grams = False
    loose = 0  # lines that cannot be converted: 1 unit each
    for line in lines:
        if line.quantity is None:
            loose += 1
        elif line.unit == unit:
            direct += line.quantity
        else:
            converted = to_grams(ingredient, line.quantity, line.unit)
            if converted is None:
                loose += 1
            else:
                grams += converted
                has_grams = True
    units = direct + loose
    if has_grams:
        per_unit = ingredient.purchase_unit_g
        units += grams / per_unit if per_unit else 1
    return max(1, math.ceil(units - EPSILON))


@dataclass(slots=True)
class _Buckets:
    """Quantities of one ingredient, summed by kind of unit."""

    mass: float = 0.0
    has_mass: bool = False
    volume: float = 0.0  # ml
    has_volume: bool = False
    spoons_only: bool = True
    counts: dict[str | None, float] | None = None

    def add(self, quantity: float, unit: str | None) -> None:
        if unit == "g":
            self.mass += quantity
            self.has_mass = True
        elif unit in VOLUME_UNITS:
            self.volume += quantity * SPOON_ML.get(unit, 1.0)
            self.has_volume = True
            self.spoons_only = self.spoons_only and unit in SPOON_ML
        else:
            if self.counts is None:
                self.counts = {}
            self.counts[unit] = self.counts.get(unit, 0.0) + quantity


def _normalized_amounts(
    ingredient: _ShoppingIngredient, lines: Sequence[ShoppingLine]
) -> list[tuple[str | None, float]]:
    """The totals of one ingredient without a purchase unit, one per incompatible unit."""
    buckets = _Buckets()
    for line in lines:
        assert line.quantity is not None
        buckets.add(line.quantity, line.unit)
    counts = buckets.counts or {}
    default = ingredient.default_unit
    density = ingredient.density_g_per_ml
    # Weight and volume meet through the density, towards the catalog's default unit.
    if density and buckets.has_volume and default not in VOLUME_UNITS:
        buckets.mass += buckets.volume * density
        buckets.has_mass = True
        buckets.volume, buckets.has_volume = 0.0, False
    elif density and buckets.has_mass and default in VOLUME_UNITS:
        buckets.volume += buckets.mass / density
        buckets.has_volume = True
        buckets.spoons_only = False
        buckets.mass, buckets.has_mass = 0.0, False
    # Weight and pieces meet through the weight of a piece: towards pieces when the
    # catalog counts the ingredient (eggs, onions, lemons), towards grams otherwise,
    # and only if the ingredient already appears in grams (Lezioni §6.2).
    weight = ingredient.piece_weight_g
    piece_unit = _piece_unit(ingredient)
    if weight and buckets.has_mass and default in COUNT_UNITS:
        counts[piece_unit] = counts.get(piece_unit, 0.0) + buckets.mass / weight
        buckets.mass, buckets.has_mass = 0.0, False
    elif weight and buckets.has_mass and piece_unit in counts:
        buckets.mass += counts.pop(piece_unit) * weight

    out: list[tuple[str | None, float]] = []
    if buckets.has_mass:
        out.append(("g", round_up_total(buckets.mass, "g")))
    if buckets.has_volume:
        # Spoons stay spoons ("2 cucchiai", not "30 ml") unless the catalog measures the
        # ingredient in ml or a quantity was written in ml.
        if default in SPOON_ML or (buckets.spoons_only and default != "ml"):
            spoon = default if default in SPOON_ML else "tbsp"
            value = buckets.volume / SPOON_ML[spoon]
            out.append((spoon, round_up_total(value, spoon)))
        else:
            out.append(("ml", round_up_total(buckets.volume, "ml")))
    for unit, value in counts.items():
        total = round_up_total(value, unit)
        package = ingredient.package_size
        if unit == "piece" and package and total > 0:
            total = float(math.ceil(total / package - EPSILON) * package)
        out.append((unit, total))
    return out


def _ingredient_entries(
    section: Section, ingredient: _ShoppingIngredient, lines: Sequence[ShoppingLine]
) -> list[ShoppingEntry]:
    slots = _slots(lines)

    def entry(unit: str | None, quantity: float | None) -> ShoppingEntry:
        return ShoppingEntry(
            key=item_key(section, ingredient.id, ingredient.name_it, unit),
            section=section.value,
            label=ingredient.name_it,
            aisle=ingredient.aisle,
            ingredient_id=ingredient.id,
            quantity=quantity,
            unit=unit,
            from_slots=slots,
        )

    if section is Section.CHECK:
        return [entry(None, None)]
    if ingredient.purchase_unit:
        return [entry(ingredient.purchase_unit, float(purchase_units(ingredient, lines)))]
    quantified = [line for line in lines if line.quantity is not None]
    if not quantified:
        return [entry(None, None)]
    return [entry(unit, total) for unit, total in _normalized_amounts(ingredient, quantified)]


def _unmapped_entries(section: Section, lines: Sequence[ShoppingLine]) -> list[ShoppingEntry]:
    """Lines not recognized: their own text, summed only with the same text and unit."""
    label = lines[0].label
    if section is Section.CHECK:
        return [_text_entry(section, label, None, None, lines)]
    by_unit: dict[str | None, list[ShoppingLine]] = {}
    for line in lines:
        if line.quantity is not None:
            by_unit.setdefault(line.unit, []).append(line)
    if not by_unit:
        return [_text_entry(section, label, None, None, lines)]
    out: list[ShoppingEntry] = []
    for unit, group in by_unit.items():
        total = sum(line.quantity for line in group if line.quantity is not None)
        out.append(_text_entry(section, label, unit, round_up_total(total, unit), group))
    return out


def _text_entry(
    section: Section,
    label: str,
    unit: str | None,
    quantity: float | None,
    lines: Sequence[ShoppingLine],
) -> ShoppingEntry:
    return ShoppingEntry(
        key=item_key(section, None, label, unit),
        section=section.value,
        label=label,
        aisle=FALLBACK_AISLE,
        ingredient_id=None,
        quantity=quantity,
        unit=unit,
        from_slots=_slots(lines),
    )


def _slots(lines: Iterable[ShoppingLine]) -> tuple[SlotId, ...]:
    return tuple(sorted({line.slot_id for line in lines}))


def entry_sort_key(entry: ShoppingEntry) -> tuple[int, str, str, str]:
    section = SECTION_ORDER.index(Section(entry.section))
    return (section, entry.label.casefold(), entry.unit or "", entry.key)


def aggregate(lines: Iterable[ShoppingLine], catalog: ShoppingCatalog) -> tuple[ShoppingEntry, ...]:
    """The items of the list for these lines, sorted by section and label."""
    groups: dict[tuple[Section, str], list[ShoppingLine]] = {}
    ingredients: dict[str, _ShoppingIngredient] = {}
    for line in lines:
        section = section_of(line)
        if section is None:
            continue
        ingredient = catalog.get(line.ingredient_id) if line.ingredient_id else None
        if ingredient is not None:
            group = f"id:{ingredient.id}"
            ingredients[group] = ingredient
        else:
            group = f"text:{normalize(line.label)}"
        groups.setdefault((section, group), []).append(line)

    entries: list[ShoppingEntry] = []
    for (section, group), group_lines in groups.items():
        ingredient = ingredients.get(group)
        if ingredient is None:
            entries.extend(_unmapped_entries(section, group_lines))
        else:
            entries.extend(_ingredient_entries(section, ingredient, group_lines))
    # "Controlla di avere" is pointless for an ingredient that is bought anyway: the
    # check item goes, but its meals move to the items that buy the ingredient, so that
    # the engine's notes about those meals (warnings, D33 blocks) still reach an item.
    absorbed: dict[IngredientId, set[SlotId]] = {}
    bought = {e.ingredient_id for e in entries if e.section == Section.BUY and e.ingredient_id}
    kept: list[ShoppingEntry] = []
    for e in entries:
        if e.section == Section.CHECK and e.ingredient_id and e.ingredient_id in bought:
            absorbed.setdefault(e.ingredient_id, set()).update(e.from_slots)
        else:
            kept.append(e)
    entries = [
        replace(e, from_slots=tuple(sorted({*e.from_slots, *absorbed[e.ingredient_id]})))
        if e.section == Section.BUY and e.ingredient_id in absorbed
        else e
        for e in kept
    ]
    return tuple(sorted(entries, key=entry_sort_key))


# --- 3. regeneration --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ItemState:
    """What the user did on an item: checked it, then hid it with "svuota spuntati".

    ``quantity`` is the total the state was given for (old items only, in
    ``carry_over``): a check means "I have this much", not "I have this ingredient".
    """

    checked: bool = False
    cleared: bool = False
    quantity: float | None = None


def _grew(old: float | None, new: float | None) -> bool:
    """More to buy than when the item was checked (``None``: no quantity)."""
    if new is None:
        return False
    return old is None or new > old + EPSILON


def carry_over(
    old: Iterable[tuple[str, ItemState]], entries: Iterable[ShoppingEntry]
) -> list[tuple[ShoppingEntry, ItemState]]:
    """New ``plan`` items with the state of the old items with the same key.

    ``old`` are the ``plan`` items being replaced, as ``(key, state)`` with the
    quantity of the old item in ``state.quantity``. A key that appears more than once
    keeps the "most done" state (checked wins). A check or "svuota spuntati" is kept
    only if the new total is not larger: when the plan now needs **more** (riso 200 g
    checked, then 500 g), the item comes back to buy, unchecked and with the whole new
    total (PIANO §4.5: the list holds what is still to buy). A new key (other unit or
    section) starts unchecked. The returned states carry no quantity.
    """
    states: dict[str, ItemState] = {}
    for key, state in old:
        previous = states.get(key)
        if previous is None or (state.checked and not previous.checked):
            states[key] = state
    kept: list[tuple[ShoppingEntry, ItemState]] = []
    for entry in entries:
        done = states.get(entry.key)
        if done is None or _grew(done.quantity, entry.quantity):
            kept.append((entry, ItemState()))
        else:
            kept.append((entry, ItemState(checked=done.checked, cleared=done.cleared)))
    return kept


def plan_signature(
    items: Iterable[tuple[str, float | None]],
) -> frozenset[tuple[str, float | None]]:
    """What the ``plan`` items say (key and quantity), to tell whether the list is stale."""
    return frozenset((key, None if q is None else round(q, 6)) for key, q in items)


# --- dates ------------------------------------------------------------------------------


def week_bounds(day: dt.date) -> tuple[dt.date, dt.date]:
    """Monday and Sunday of the week of ``day``."""
    monday = day - dt.timedelta(days=day.weekday())
    return monday, monday + dt.timedelta(days=6)


def default_from_date(week_start: dt.date, today: dt.date) -> dt.date:
    """First day of the list: the client's today in the current week, else Monday.

    PIANO §4.5: from the chosen date (default today, or Monday for a future week)
    to Sunday. A past week starts on its Monday (the whole week).
    """
    monday, sunday = week_bounds(week_start)
    if monday <= today <= sunday:
        return today
    return monday


# --- manual items -----------------------------------------------------------------------

LABEL_MAX = 200
QUANTITY_MAX = 100_000.0


@dataclass(frozen=True, slots=True)
class FieldError:
    field: str
    code: str
    params: Mapping[str, str | int | float] | None = None


@dataclass(frozen=True, slots=True)
class ManualItem:
    label: str
    quantity: float | None
    unit: str | None


def validate_manual(
    label: str, quantity: float | None, unit: str | None
) -> tuple[ManualItem | None, list[FieldError]]:
    """Check a manual item: a label (1..200 characters), an optional positive quantity
    and a unit among the catalog units (only with a quantity)."""
    errors: list[FieldError] = []
    clean = " ".join(label.split())
    if not clean:
        errors.append(FieldError("label", "required"))
    elif len(clean) > LABEL_MAX:
        errors.append(FieldError("label", "too_long", {"max": LABEL_MAX}))
    if quantity is not None and not (0 < quantity <= QUANTITY_MAX and math.isfinite(quantity)):
        errors.append(FieldError("quantity", "out_of_range", {"min": 0, "max": QUANTITY_MAX}))
    if unit is not None:
        if unit not in UNITS:
            errors.append(
                FieldError("unit", "invalid_choice", {"choices": ",".join(sorted(UNITS))})
            )
        elif quantity is None:
            errors.append(FieldError("unit", "quantity_required"))
    if errors:
        return None, errors
    return ManualItem(clean, quantity, unit), []


# --- warnings ---------------------------------------------------------------------------


def item_warnings(
    ingredient_id: IngredientId | None,
    from_slots: Iterable[SlotId],
    warnings_by_slot: Mapping[SlotId, Sequence[Reason]],
) -> tuple[Reason, ...]:
    """The engine warnings about this ingredient in the meals it comes from (PIANO §1:
    "nota sulla voce della lista della spesa"), each once ("ometti i pinoli per Marco")."""
    if not ingredient_id:
        return ()
    seen: set[Reason] = set()
    out: list[Reason] = []
    for slot_id in from_slots:
        for reason in warnings_by_slot.get(slot_id, ()):
            if reason.ingredient_id == ingredient_id and reason not in seen:
                seen.add(reason)
                out.append(reason)
    return tuple(out)


def unplaced_reasons(
    flagged: Mapping[SlotId, Sequence[Reason]],
    shown: Iterable[tuple[IngredientId | None, Iterable[SlotId]]],
) -> dict[SlotId, tuple[Reason, ...]]:
    """The reasons of flagged meals (D13, D33) that no visible item shows.

    ``flagged`` are the reasons of each flagged meal; ``shown`` the visible items as
    ``(ingredient_id, from_slots)``. An item shows the reasons of its meals about its
    ingredient (``item_warnings``). What is left (a reason without an ingredient, such
    as an unrecognized line or an unknown id in a profile; an ingredient whose item is
    hidden or was never generated, as when the meal was planned after the generation)
    goes in a notice at the top of the list, so that a block is never invisible. A
    flagged meal without reasons (nobody at the table) is returned with none.
    """
    placed: set[tuple[SlotId, Reason]] = set()
    for ingredient_id, from_slots in shown:
        if not ingredient_id:
            continue
        for slot_id in from_slots:
            for reason in flagged.get(slot_id, ()):
                if reason.ingredient_id == ingredient_id:
                    placed.add((slot_id, reason))
    out: dict[SlotId, tuple[Reason, ...]] = {}
    for slot_id, reasons in flagged.items():
        left = tuple(dict.fromkeys(r for r in reasons if (slot_id, r) not in placed))
        if left or not reasons:
            out[slot_id] = left
    return out
