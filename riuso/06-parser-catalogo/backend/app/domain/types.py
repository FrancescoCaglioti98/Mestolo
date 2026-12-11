"""Shared domain types (PIANO.md §3.1).

Immutable dataclasses with no database dependency, used by restrictions,
parser, scaling, planner and shopping list. Collections are tuples or
frozensets so that instances stay immutable and hashable.

Rules for changing this module:
- add fields **additively** with a default, so existing callers keep working,
  and mention the change in the PR;
- later tasks add their own types here (``PlannerSlot``, ``PlannerCandidate``,
  ``Proposal`` added by T23, at the end of the module; ``ShoppingLine``,
  ``ShoppingEntry`` with T24).

Person ids are ``int`` (database primary keys); ingredient ids are catalog
slugs (``str``, e.g. ``"pine_nuts"``).
"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import NoReturn, Self

PersonId = int
IngredientId = str
RecipeId = int
SlotId = int
# Values allowed in reason parameters: plain JSON scalars, translated by the client.
ParamValue = str | int | float | bool


@dataclass(frozen=True, slots=True)
class ParsedLine:
    """One ingredient line, as produced by the parser (or loaded from a recipe row).

    ``ingredient_id`` is ``None`` when the line is not mapped (the restrictions
    engine treats it as UNKNOWN). ``traces`` stays empty until the line is
    linked to a packaged product (phase 5).
    """

    raw_text: str
    quantity: float | None = None
    unit: str | None = None
    ingredient_id: IngredientId | None = None
    note: str = ""
    optional: bool = False
    group: str = ""
    traces: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Restrictions:
    """Restrictions of one person eating a meal.

    ``excluded`` holds ingredient ids and family ids prefixed with ``family:``
    (decision D12). ``accepts_animal_rennet`` is only meaningful if the owner
    picks option (c) of decision D1; the provisional behaviour ignores it.
    """

    person_id: PersonId
    name: str
    allergens: frozenset[str] = frozenset()
    diets: frozenset[str] = frozenset()
    excluded: frozenset[str] = frozenset()
    severe_traces: bool = False
    accepts_animal_rennet: bool = False


class FrozenParams(dict[str, ParamValue]):
    """Read-only ``dict`` for reason parameters.

    A ``dict`` subclass (not a ``MappingProxyType``) so that it serializes like
    a plain JSON object (FastAPI/pydantic, ``json``, ``dataclasses.asdict``) and
    survives ``pickle`` and ``copy.deepcopy``. Every mutating method raises
    ``TypeError``; the instance is hashable by content.
    """

    __slots__ = ()

    def _readonly(self, *_args: object, **_kwargs: object) -> NoReturn:
        raise TypeError("Reason params are read-only")

    __setitem__ = _readonly
    __delitem__ = _readonly
    __ior__ = _readonly
    clear = _readonly
    pop = _readonly
    popitem = _readonly
    setdefault = _readonly
    update = _readonly

    def __hash__(self) -> int:  # type: ignore[override]
        return hash(frozenset(self.items()))

    def __reduce__(self) -> tuple[type[Self], tuple[dict[str, ParamValue]]]:
        # Rebuild through __init__: the default dict pickling calls __setitem__.
        return (type(self), (dict(self),))

    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, _memo: dict[int, object]) -> Self:
        return self  # immutable, and its values are immutable scalars


@dataclass(frozen=True, slots=True)
class Reason:
    """Why a recipe is blocked, unknown or carries a warning: a code plus parameters.

    The server never returns sentences: the client translates ``code`` with
    ``params`` (e.g. ``code="allergen"``, ``params={"allergen": "tree_nuts"}``).
    ``params`` is copied into a ``FrozenParams`` (read-only, serializable dict),
    so a ``Reason`` can be returned by an endpoint as
    ``{"code", "person_id", "ingredient_id", "params"}``.
    """

    code: str
    person_id: PersonId | None = None
    ingredient_id: IngredientId | None = None
    params: Mapping[str, ParamValue] = field(default_factory=FrozenParams)

    def __post_init__(self) -> None:
        object.__setattr__(self, "params", FrozenParams(self.params))


class CompatibilityStatus(StrEnum):
    OK = "OK"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class Compatibility:
    """Result of the restrictions engine for a recipe and a set of people.

    ``reasons`` explain a BLOCKED or UNKNOWN status; ``warnings`` never block
    (omit an optional ingredient, traces, precautions) but must always be shown
    where the user decides or cooks.
    """

    status: CompatibilityStatus
    reasons: tuple[Reason, ...] = ()
    warnings: tuple[Reason, ...] = ()


# --- weekly plan (T20, T23, PIANO.md §3 and §4.4) ------------------------------------------


class Meal(StrEnum):
    """Meals of a day in the plan, **in display order** (breakfast, lunch, dinner).

    Decision D9 (b), decided by the owner on 2026-12-10 and applied by P03: breakfast
    is a third meal, so a week has 21 slots. The generator fills a breakfast only with
    recipes tagged "colazione" (``app.domain.planner.BREAKFAST_TAGS``); by hand any
    recipe can be assigned, always through the restrictions engine. Re-exported by
    ``app.models.enums`` (the column ``meal_slot.meal`` is a plain string, no CHECK).
    """

    breakfast = "breakfast"
    lunch = "lunch"
    dinner = "dinner"


# --- weekly plan generator (T23, PIANO.md §4.4) ------------------------------------------


@dataclass(frozen=True, slots=True)
class PlannerSlot:
    """One meal slot of the plan, as the generator sees it (a ``meal_slot`` row).

    ``kind`` and ``meal`` are the string values of ``SlotKind`` and ``Meal``
    (``app.models.enums``; the domain does not import the models). ``cooked`` is
    true when the slot has ``cooked_at``.
    """

    slot_id: SlotId
    date: dt.date
    meal: str
    kind: str = "empty"
    participants: tuple[PersonId, ...] = ()
    locked: bool = False
    recipe_id: RecipeId | None = None
    cooked: bool = False


@dataclass(frozen=True, slots=True)
class PlannerCandidate:
    """A recipe the generator may propose, with its already parsed ingredient lines.

    ``expiring_ingredients`` is the hook for the pantry bonus of T53 (number of
    the recipe's ingredients expiring within the warning threshold): it stays 0
    until T53 fills it. ``tags`` are the recipe's tags as saved (``recipe.tags``):
    a breakfast slot is filled only with a recipe tagged "colazione" (D9, P03).
    """

    recipe_id: RecipeId
    lines: tuple[ParsedLine, ...] = ()
    prep_min: int | None = None
    cook_min: int | None = None
    is_favorite: bool = False
    expiring_ingredients: int = 0
    tags: tuple[str, ...] = ()

    @property
    def total_minutes(self) -> int | None:
        """Prep + cook time; ``None`` when the recipe declares neither."""
        if self.prep_min is None and self.cook_min is None:
            return None
        return (self.prep_min or 0) + (self.cook_min or 0)


@dataclass(frozen=True, slots=True)
class Proposal:
    """A recipe proposed by the generator for a slot.

    ``reasons`` are **positive** reasons only (the "why?" chip, PIANO §4.4);
    ``warnings`` are the engine warnings of the (OK) recipe for the slot's
    participants, which must be shown too (PIANO §1). ``score`` is for debugging
    and tests, not for the UI.
    """

    slot_id: SlotId
    recipe_id: RecipeId
    reasons: tuple[Reason, ...] = ()
    warnings: tuple[Reason, ...] = ()
    score: float = 0.0


# --- shopping list (T24, PIANO.md §4.5) ------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShoppingLine:
    """One ingredient line of a planned meal, scaled to the meal's servings, **not rounded**.

    ``quantity`` is the exact scaled quantity (``ScaledLine.quantity`` of
    ``app.domain.scaling``), ``None`` for a q.b. line or a line without quantity.
    ``label`` is the text shown for a line that is not mapped: the text of the line
    without its amount when the amount can be taken out safely, else the whole text.
    """

    slot_id: SlotId
    raw_text: str
    label: str
    ingredient_id: IngredientId | None = None
    quantity: float | None = None
    unit: str | None = None
    optional: bool = False


@dataclass(frozen=True, slots=True)
class ShoppingEntry:
    """One item of the shopping list, aggregated over the week and rounded **up**.

    ``section``: ``buy`` (to buy) · ``check`` ("controlla di avere": q.b. lines) ·
    ``optional`` (optional ingredients, decision D4 (c)). ``quantity`` is ``None``
    when there is nothing to count (``check``, an optional ingredient without a
    quantity). ``key`` identifies the item across regenerations (checks survive).
    """

    key: str
    section: str
    label: str
    aisle: str
    ingredient_id: IngredientId | None = None
    quantity: float | None = None
    unit: str | None = None
    from_slots: tuple[SlotId, ...] = ()
