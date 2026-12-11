"""Allowed values of the closed-set columns (PIANO.md §3).

The columns store plain strings; these ``StrEnum`` classes list the values that
the services and the API accept (use them in the request schemas). The recipe
categories are not here: they are a product decision (D5) that lives in
``RECIPE_CATEGORIES`` of ``app/domain/recipes.py`` (T10).
"""

from enum import StrEnum


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class MappingSource(StrEnum):
    """Who chose the ingredient of a recipe line: the parser or the user (alias)."""

    PARSER = "parser"
    USER = "user"


class Verdict(StrEnum):
    LIKED = "liked"
    DISLIKED = "disliked"


class Effort(StrEnum):
    EASY = "easy"
    RIGHT = "right"
    TOO_COMPLEX = "too_complex"


class Meal(StrEnum):
    LUNCH = "lunch"
    DINNER = "dinner"


class SlotKind(StrEnum):
    EMPTY = "empty"
    RECIPE = "recipe"
    LEFTOVER = "leftover"
    FREE = "free"
    OUT = "out"


class Unit(StrEnum):
    """Unit of a pantry product (the catalog's ``default_unit``)."""

    G = "g"
    ML = "ml"
    PIECE = "piece"


class ProductKind(StrEnum):
    FRESH = "fresh"
    LONG_LIFE = "long_life"


class StockState(StrEnum):
    OK = "ok"
    RUNNING_LOW = "running_low"
    FINISHED = "finished"


class PantryEventType(StrEnum):
    PURCHASE = "purchase"
    HAVE = "have"
    TO_BUY = "to_buy"
    FINISHED = "finished"
    RUNNING_LOW = "running_low"
    ENOUGH = "enough"
    MANUAL_SET = "manual_set"
    FRESH_FINISHED = "fresh_finished"
    FRESH_UNCERTAIN = "fresh_uncertain"


class PantryEventSource(StrEnum):
    LIST = "list"
    BULK = "bulk"
    BARCODE = "barcode"
    MANUAL = "manual"
    CARD = "card"
    CHECK = "check"
    QUESTION = "question"
