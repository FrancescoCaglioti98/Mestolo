"""Recipe book rules (PIANO.md §4.1, T10): categories, quick filter, tags, stats, search.

Pure functions, no I/O: the services pass plain values read from the database.

- ``RECIPE_CATEGORIES`` (D5): the only place where the categories are listed; the
  names shown to the user live in the translations (namespace ``recipes``).
- ``QUICK_MINUTES``: a recipe is "veloce" when its total time is at most this.
- ``is_done(meal, today)``: the derived "done" state of a plan meal (PIANO.md §3);
  T20 (plan), T31 (pantry uses) and T50 (cards) use the same rule.
- ``recipe_stats``: times cooked, last time, 👍/👎 and stars of a recipe.
- ``search_prefixes``: the prefix terms of the full-text search ("zucchine" →
  ``zucchin``), and ``fts_query`` to turn them into an FTS5 ``MATCH`` expression.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from app.domain.catalog import normalize
from app.domain.types import RecipeId

#: D5 — recipe categories, in the order shown by the editor and the filter chips.
#: Codes in English; the UI translates them (antipasto, primo, secondo, piatto unico,
#: contorno, dolce, altro).
RECIPE_CATEGORIES: Final[tuple[str, ...]] = (
    "appetizer",
    "first_course",
    "main_course",
    "single_course",
    "side_dish",
    "dessert",
    "other",
)

#: Quick filter (PIANO.md §4.1): total time (prep + cook) at most this many minutes.
QUICK_MINUTES: Final = 30

#: Free tags: at most this many per recipe, each at most this many characters.
MAX_TAGS: Final = 20
MAX_TAG_LENGTH: Final = 40

#: Search: words of at least this many letters lose a final "s" and a final vowel, so
#: that singular and plural match ("zucchine" → "zucchin", "eggs" → "egg").
STEM_MIN_LENGTH: Final = 4
#: The shortest prefix a stemmed word can become.
STEM_MIN_PREFIX: Final = 3

_VOWELS = frozenset("aeiou")
#: Endings dropped in this order by the stemming of the search words.
_STEM_ENDINGS: tuple[frozenset[str], ...] = (frozenset("s"), _VOWELS)
_WORD_RE = re.compile(r"\w+", re.UNICODE)

#: Slot kind of a meal with a recipe (``SlotKind.RECIPE`` of ``app.models.enums``).
RECIPE_KIND: Final = "recipe"
#: Rating verdicts (``Verdict`` of ``app.models.enums``).
LIKED: Final = "liked"
DISLIKED: Final = "disliked"


# --- times and tags -----------------------------------------------------------------


def total_minutes(prep_min: int | None, cook_min: int | None) -> int | None:
    """Prep + cook time; a missing value counts 0; ``None`` when both are missing."""
    if prep_min is None and cook_min is None:
        return None
    return (prep_min or 0) + (cook_min or 0)


def is_quick(prep_min: int | None, cook_min: int | None) -> bool:
    """True when the total time is known and at most ``QUICK_MINUTES``."""
    total = total_minutes(prep_min, cook_min)
    return total is not None and total <= QUICK_MINUTES


def clean_tags(tags: Iterable[str]) -> tuple[str, ...]:
    """Free tags as stored: trimmed, single spaces, lowercase, no empties, no duplicates.

    The order of first appearance is kept. Limits (``MAX_TAGS``, ``MAX_TAG_LENGTH``)
    are checked by the API on the cleaned values.
    """
    seen: set[str] = set()
    cleaned: list[str] = []
    for tag in tags:
        value = " ".join(tag.split()).lower()
        if value and value not in seen:
            seen.add(value)
            cleaned.append(value)
    return tuple(cleaned)


def tag_suggestions(recipe_tags: Iterable[Sequence[str]]) -> tuple[str, ...]:
    """Every tag in use, the most used first, then alphabetically (accents ignored)."""
    counts: dict[str, int] = {}
    for tags in recipe_tags:
        for tag in set(tags):
            counts[tag] = counts.get(tag, 0) + 1
    return tuple(sorted(counts, key=lambda tag: (-counts[tag], normalize(tag), tag)))


def title_sort_key(title: str) -> tuple[str, str]:
    """Alphabetical order of the list: case and accents ignored."""
    return (normalize(title), title)


# --- meals done and statistics -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MealRecord:
    """What the rules need of a plan slot (``meal_slot``)."""

    on: dt.date
    kind: str
    skipped: bool
    cooked: bool  # ``cooked_at`` is set (cooking mode, PIANO.md §4.10)


def is_done(meal: MealRecord, today: dt.date) -> bool:
    """A meal is done when it has a recipe, is not skipped, and its date is before
    ``today`` (the client's) or it was cooked with the cooking mode (PIANO.md §3)."""
    return meal.kind == RECIPE_KIND and not meal.skipped and (meal.on < today or meal.cooked)


def is_upcoming(meal: MealRecord, today: dt.date) -> bool:
    """A planned meal from ``today`` on, not skipped and not cooked yet.

    These are the meals that become empty when their recipe is deleted (§4.1).
    """
    return meal.kind == RECIPE_KIND and not meal.skipped and not meal.cooked and meal.on >= today


@dataclass(frozen=True, slots=True)
class RatingRecord:
    """What the statistics need of a rating (``rating``)."""

    verdict: str
    stars: int | None = None


@dataclass(frozen=True, slots=True)
class RecipeStats:
    """History shown on the recipe page (PIANO.md §4.1, §4.9)."""

    times_cooked: int = 0
    last_cooked_on: dt.date | None = None
    liked: int = 0
    disliked: int = 0
    stars_avg: float | None = None
    stars_count: int = 0


def cooking_history(meals: Iterable[MealRecord], today: dt.date) -> tuple[int, dt.date | None]:
    """How many of ``meals`` are done and the date of the last one."""
    done = [meal.on for meal in meals if is_done(meal, today)]
    return len(done), max(done, default=None)


def recipe_stats(
    meals: Iterable[MealRecord], ratings: Iterable[RatingRecord], today: dt.date
) -> RecipeStats:
    """Statistics of one recipe from its plan meals and its ratings."""
    times, last = cooking_history(meals, today)
    ratings = tuple(ratings)
    stars = [r.stars for r in ratings if r.stars is not None]
    return RecipeStats(
        times_cooked=times,
        last_cooked_on=last,
        liked=sum(1 for r in ratings if r.verdict == LIKED),
        disliked=sum(1 for r in ratings if r.verdict == DISLIKED),
        stars_avg=round(sum(stars) / len(stars), 1) if stars else None,
        stars_count=len(stars),
    )


# --- list filters ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecipeFacts:
    """What the quick filters need of a recipe."""

    id: RecipeId
    title: str
    category: str
    is_favorite: bool
    to_try: bool
    prep_min: int | None
    cook_min: int | None
    times_cooked: int


@dataclass(frozen=True, slots=True)
class RecipeFilters:
    """The quick filters of the list (PIANO.md §4.1); they combine with "and"."""

    favorite: bool = False
    to_try: bool = False
    quick: bool = False
    never_cooked: bool = False
    category: str | None = None


def matches_filters(recipe: RecipeFacts, filters: RecipeFilters) -> bool:
    """True when ``recipe`` passes every active filter."""
    return (
        (not filters.favorite or recipe.is_favorite)
        and (not filters.to_try or recipe.to_try)
        and (not filters.quick or is_quick(recipe.prep_min, recipe.cook_min))
        and (not filters.never_cooked or recipe.times_cooked == 0)
        and (filters.category is None or recipe.category == filters.category)
    )


# --- search ----------------------------------------------------------------------------


def _stem(word: str) -> str:
    """Drop a final "s", then a final vowel, from words of ``STEM_MIN_LENGTH``+ letters.

    A letter is dropped only if at least ``STEM_MIN_PREFIX`` letters remain.
    """
    for drop in _STEM_ENDINGS:
        if len(word) >= STEM_MIN_LENGTH and len(word) - 1 >= STEM_MIN_PREFIX and word[-1] in drop:
            word = word[:-1]
    return word


def search_prefixes(query: str) -> tuple[str, ...]:
    """The prefixes to look for: one per word of ``query``, case and accents ignored.

    Words of at least ``STEM_MIN_LENGTH`` letters lose a final "s" and then a final
    vowel, so that Italian and English singular/plural forms meet: "zucchine" →
    "zucchin" (zucchina, zucchine, zucchini, zucchinette), "uova" → "uov", "eggs"
    → "egg". Duplicates are dropped; an empty tuple means "no search".
    """
    prefixes: list[str] = []
    for word in _WORD_RE.findall(normalize(query).replace("_", " ")):
        prefix = _stem(word)
        if prefix not in prefixes:
            prefixes.append(prefix)
    return tuple(prefixes)


def fts_query(prefixes: Sequence[str]) -> str:
    """FTS5 ``MATCH`` expression: every prefix must start a word (implicit AND).

    Each prefix is a quoted string followed by ``*``; the prefixes only contain
    word characters (``search_prefixes``), so no quote can break the expression.
    """
    return " ".join(f'"{prefix}"*' for prefix in prefixes)
