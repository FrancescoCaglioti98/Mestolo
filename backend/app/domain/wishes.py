"""Wishes of the week (PIANO.md §4.4): pure rules, no I/O, no clock.

A week has wishes chosen by hand (tags of the recipe book, free words, ingredients to
use: a catalog id or a text) and **automatic** ingredients to use, derived at every read
from the pantry with the client's ``today`` and never stored:

- a product whose hand-written expiry date falls within ``EXPIRY_SOON_DAYS`` (D4) from
  ``today`` (an expired product is not "to use" any more);
- a fresh product "in casa" in the last ``FRESH_NEAR_END_DAYS`` (D12) days of its
  typical shelf life.

Neither a finished product, nor one answered "to buy", nor one whose estimate reached
zero is "to use". The automatic ingredients belong to the weeks that touch the days
from ``today`` to ``today + EXPIRY_SOON_DAYS``.

``proposal_wishes`` builds the ``Wishes`` input of Proponimi (``app.domain.proposals``).
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from app.domain.catalog import normalize
from app.domain.pantry import (
    EXPIRY_SOON_DAYS,
    FRESH_NEAR_END_DAYS,
    PantryState,
    Product,
    Reason,
)
from app.domain.plan import WEEK_DAYS
from app.domain.proposals import IngredientToUse, Wishes
from app.domain.shopping import item_key

#: Limits of the free words and of the ingredients chosen by hand (the tags use the
#: limits of the recipes: ``recipes.MAX_TAGS``, ``recipes.MAX_TAG_LENGTH``).
MAX_WORDS = 10
MAX_WORD_LENGTH = 40
MAX_INGREDIENTS = 20
MAX_INGREDIENT_TEXT = 80

ToUseReason = Literal["expiring_soon", "fresh_near_end"]


def clean_text(text: str) -> str:
    """Spaces at the sides removed, inner runs of spaces made single."""
    return " ".join(text.split())


def clean_words(words: Iterable[str]) -> tuple[str, ...]:
    """Free words as stored: an entry with commas becomes several words; each one
    cleaned; empties and duplicates (case and accents ignored) dropped, order kept."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for entry in words:
        for part in entry.split(","):
            word = clean_text(part)
            key = normalize(word)
            if word and key not in seen:
                seen.add(key)
                cleaned.append(word)
    return tuple(cleaned)


@dataclass(frozen=True, slots=True)
class ChosenIngredient:
    """An ingredient to use chosen by hand: a catalog id (``text`` empty) or a text."""

    ingredient_id: str | None = None
    text: str = ""

    @property
    def key(self) -> str:
        """Identity of the product, as in the pantry and the shopping list."""
        return item_key(self.ingredient_id, self.text)


def unique_ingredients(items: Iterable[ChosenIngredient]) -> tuple[ChosenIngredient, ...]:
    """The ingredients without duplicates (same ``key``), the first one kept."""
    seen: set[str] = set()
    unique: list[ChosenIngredient] = []
    for item in items:
        if item.key not in seen:
            seen.add(item.key)
            unique.append(item)
    return tuple(unique)


@dataclass(frozen=True, slots=True)
class PantryToUse:
    """An automatic ingredient to use: the pantry product, why, and until when."""

    item_key: str
    reason: ToUseReason
    #: The expiry date, or the day the fresh product becomes uncertain.
    until: date


def week_in_reach(week_start: date, today: date) -> bool:
    """The week touches the days from ``today`` to ``today + EXPIRY_SOON_DAYS``."""
    week_end = week_start + timedelta(days=WEEK_DAYS - 1)
    return week_start <= today + timedelta(days=EXPIRY_SOON_DAYS) and week_end >= today


def to_use(product: Product, state: PantryState, today: date) -> PantryToUse | None:
    """Why ``product`` is an ingredient to use on ``today`` (or ``None``)."""
    gone = (
        state.status == "finito"
        or state.answer is not None
        or Reason.ESTIMATE_ZERO in state.reasons
    )
    if gone:
        return None
    if product.expires_on is not None:
        days_left = (product.expires_on - today).days
        if 0 <= days_left <= EXPIRY_SOON_DAYS:
            return PantryToUse(product.item_key, "expiring_soon", product.expires_on)
    if product.kind == "fresh" and state.status == "in_casa" and state.aligned_on is not None:
        end = state.aligned_on + timedelta(days=product.shelf_life_days)
        if 0 < (end - today).days <= FRESH_NEAR_END_DAYS:
            return PantryToUse(product.item_key, "fresh_near_end", end)
    return None


def pantry_to_use(
    products: Iterable[tuple[Product, PantryState]],
    today: date,
    week_start: date,
    *,
    chosen: Collection[str] = (),
) -> tuple[PantryToUse, ...]:
    """The automatic ingredients to use of the week starting on ``week_start``.

    ``products`` are the pantry products with their estimate on ``today``; ``chosen``
    are the keys already chosen by hand (not repeated). Order: by ``until``, then key.
    """
    if not week_in_reach(week_start, today):
        return ()
    found = [
        item
        for product, state in products
        if product.item_key not in chosen and (item := to_use(product, state, today)) is not None
    ]
    return tuple(sorted(found, key=lambda item: (item.until, item.item_key)))


def _ingredient_to_use(key: str, ingredient_id: str | None, text: str) -> IngredientToUse:
    if ingredient_id is not None:
        return IngredientToUse(ingredient_id=ingredient_id)
    return IngredientToUse(text=text or key)


def proposal_wishes(
    tags: Iterable[str],
    words: Iterable[str],
    chosen: Iterable[ChosenIngredient],
    automatic: Iterable[tuple[PantryToUse, str | None]],
) -> Wishes:
    """The ``Wishes`` of Proponimi: the wishes chosen by hand plus the automatic
    ingredients (each with its catalog id, ``None`` for a text product), no duplicates."""
    items = [_ingredient_to_use(c.key, c.ingredient_id, c.text) for c in chosen]
    items += [_ingredient_to_use(a.item_key, ingredient_id, "") for a, ingredient_id in automatic]
    return Wishes(
        tags=tuple(tags),
        words=tuple(words),
        ingredients_to_use=tuple(dict.fromkeys(items)),
    )
