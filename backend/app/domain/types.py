"""Types shared by the domain modules (catalog, parser, scaling, shopping, pantry).

Rules for changing this module: add fields **additively** with a default so that
existing callers keep working, and mention the change in the task delivery.
"""

from dataclasses import dataclass

#: Slug of a catalog entry (``pine_nuts``): the English id of ``app/seed/ingredients.yaml``.
IngredientId = str
#: Primary key of a recipe.
RecipeId = int
#: Primary key of a plan slot (``meal_slot``).
SlotId = int


@dataclass(frozen=True, slots=True)
class ParsedLine:
    """One ingredient line, as produced by the parser (T07) or loaded from a recipe row.

    ``quantity`` and ``unit`` are what the parser read (``None`` for "q.b." or when
    absent); ``ingredient_id`` is ``None`` when the line is not recognized: it then
    goes to the shopping list with its original text and is not tracked by the
    pantry (PIANO.md §4.3). ``group`` is the section name (``""`` = no section).
    """

    raw_text: str
    quantity: float | None = None
    unit: str | None = None
    ingredient_id: IngredientId | None = None
    note: str = ""
    optional: bool = False
    group: str = ""
