"""Proponimi (PIANO.md §4.5): pure scoring and proposals for the empty meals of a week.

Nothing here reads the database, the catalog file or the clock: ``today`` and the
``seed`` are arguments, so the same inputs always give the same proposals.

Inputs (built by the service of T25 from the database, contract in ``docs/API.md``,
"Proponimi: dominio")
    ``Candidate``: every recipe of the cookbook with its statistics (ratings, last
    done meal, ingredients and searchable text); ``WeekSlot``: the 14 slots of the
    shown week; ``Wishes``: the wishes of that week and the ingredients to use.

Output
    ``Proposal`` (slot, recipe, score, at most ``MAX_REASONS`` positive reasons) for
    every proposable slot (``propose_week``) or for one slot ("cambia",
    ``change_proposal``, which never proposes a recipe rejected in this round).

Rules
    - Proposable recipe: only the categories of ``PROPOSABLE_CATEGORIES`` (D14 a:
      primo, secondo, piatto unico, altro). Appetizers, side dishes and desserts are
      never a draft, whatever their score (to-try, wishes, ingredients to use); they
      stay assignable by hand. Every candidate still counts for variety.
    - Proposable slot: ``kind == "empty"`` and date >= ``today`` (never past, free,
      out, leftover or recipe slots; leftover slots count as full).
    - Score: the weights of LEZIONI.md §6.4 plus to-try, wishes, ingredients to use,
      long recipes on weekdays and variety (PIANO.md §4.5), each defined once below.
    - Reasons ("perché"): only positive signals, never a penalty.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from hashlib import blake2b
from typing import Final, Literal

from app.domain.catalog import normalize
from app.domain.recipes import search_prefixes
from app.domain.types import IngredientId, RecipeId, SlotId

#: D14 (a): the recipe categories (``RECIPE_CATEGORIES`` codes, D5) that Proponimi
#: proposes as a meal: primo, secondo, piatto unico, altro. Antipasto, contorno and
#: dolce are never proposed (week or "cambia") but stay assignable by hand. The only
#: place to change it.
PROPOSABLE_CATEGORIES: Final[frozenset[str]] = frozenset(
    {"first_course", "main_course", "single_course", "other"}
)

# --- weights (LEZIONI.md §6.4, PIANO.md §4.5): each one is defined here and only here

FAVORITE = 2.0
#: The mean of the stars adds ``mean - RATING_NEUTRAL_STARS``.
RATING_NEUTRAL_STARS = 3.0
LIKED_VOTE = 0.5
DISLIKED_VOTE = -2.0
#: Added when the latest rating is 👎.
LAST_DISLIKED = -3.0
#: "Troppo complicata" on a weekday: per vote; the latest rating's vote weighs more.
TOO_COMPLEX_WEEKDAY = -2.0
TOO_COMPLEX_WEEKDAY_LAST = -3.0
TOO_COMPLEX_WEEKEND = -0.5
COOKED_RECENTLY = -3.0
COOKED_RECENTLY_DAYS = 7
NOT_COOKED_LATELY = 1.0
NOT_COOKED_LATELY_DAYS = 21
NEVER_COOKED = 0.5
TO_TRY = 3.0
WISH = 2.0
WISH_MAX = 4.0
INGREDIENT_TO_USE = 1.5
INGREDIENT_TO_USE_MAX = 4.5
#: Weekdays (Monday-Friday) with a total time above ``WEEKDAY_MAX_MINUTES``.
LONG_WEEKDAY = -2.0
WEEKDAY_MAX_MINUTES = 45
#: Per use of the same recipe in the week (planned, leftovers, proposals of the round).
SAME_RECIPE_IN_WEEK = -5.0
SAME_CATEGORY_AS_PREVIOUS = -0.5
#: Deterministic noise in ``[0, NOISE_MAX)``, from the seed, the slot and the recipe.
NOISE_MAX = 0.5
MAX_REASONS = 2
#: ``date.weekday()`` of Saturday: from here on it is the weekend.
FIRST_WEEKEND_DAY = 5
#: Words of a word wish that describe no dish: fillers, articles, prepositions and
#: conjunctions (it + en). They are left out before the search, so the wish
#: "qualcosa al forno" of PIANO.md §4.4 looks for "forno" (every other word is still
#: required: "pasta al forno" does not find "Orata al forno"). Compared after
#: ``normalize`` (lowercase, no accents); "un'" and "d'" split into "un" and "d".
WISH_FILLER_WORDS = frozenset(
    {
        "qualcosa", "qualcosina", "qualche", "something", "anything", "some",
        "il", "lo", "la", "i", "gli", "le", "l", "un", "uno", "una",
        "di", "d", "a", "da", "in", "con", "su", "per", "tra", "fra",
        "del", "dello", "della", "dei", "degli", "delle",
        "al", "allo", "alla", "ai", "agli", "alle",
        "dal", "dallo", "dalla", "dai", "dagli", "dalle",
        "nel", "nello", "nella", "nei", "negli", "nelle",
        "sul", "sullo", "sulla", "sui", "sugli", "sulle", "col", "coi",
        "e", "ed", "o", "an", "the", "of", "with", "on", "and", "or",
    }
)  # fmt: skip

# --- closed sets of values ---------------------------------------------------------
# The strings are the ones stored in the tables (``app.models.enums``, checked by a
# test); the domain does not import the models package.

Meal = Literal["lunch", "dinner"]
SlotKind = Literal["empty", "recipe", "leftover", "free", "out"]
Verdict = Literal["liked", "disliked"]
Effort = Literal["easy", "right", "too_complex"]
#: Outcome of "cambia".
ChangeOutcome = Literal["proposed", "no_other_proposal"]

_MEAL_ORDER: dict[Meal, int] = {"lunch": 0, "dinner": 1}


class ReasonCode(StrEnum):
    """Positive reasons of a proposal (the "perché" chip, translated by the UI).

    Params: ``wish`` → ``{"wish": <the wish as written>}``; ``uses_ingredient`` →
    ``{"ingredient_id": <catalog id>}`` or ``{"text": <free text>}``;
    ``not_cooked_lately`` → ``{"days": <days since the last time>}``; the others
    have no params. Listed in display priority.
    """

    TO_TRY = "to_try"
    WISH = "wish"
    USES_INGREDIENT = "uses_ingredient"
    FAVORITE = "favorite"
    LIKED = "liked"
    NOT_COOKED_LATELY = "not_cooked_lately"
    NEVER_COOKED = "never_cooked"


class Signal(StrEnum):
    """Every term of the score (``Score.parts``), positive or negative."""

    FAVORITE = "favorite"
    RATING_MEAN = "rating_mean"
    LIKED_VOTES = "liked_votes"
    DISLIKED_VOTES = "disliked_votes"
    LAST_DISLIKED = "last_disliked"
    TOO_COMPLEX = "too_complex"
    COOKED_RECENTLY = "cooked_recently"
    NOT_COOKED_LATELY = "not_cooked_lately"
    NEVER_COOKED = "never_cooked"
    TO_TRY = "to_try"
    WISH = "wish"
    USES_INGREDIENT = "uses_ingredient"
    LONG_WEEKDAY = "long_weekday"
    SAME_RECIPE_IN_WEEK = "same_recipe_in_week"
    SAME_CATEGORY_AS_PREVIOUS = "same_category_as_previous"
    NOISE = "noise"


_RATING_SIGNALS = frozenset(
    {Signal.RATING_MEAN, Signal.LIKED_VOTES, Signal.DISLIKED_VOTES, Signal.LAST_DISLIKED}
)

# --- inputs ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RatingInfo:
    """One ``rating`` row of the recipe."""

    on: date
    verdict: Verdict
    stars: int | None = None
    effort: Effort | None = None


@dataclass(frozen=True, slots=True)
class Candidate:
    """A recipe that can be proposed, with what the score needs.

    ``total_min`` = ``prep_min + cook_min`` (``None`` if both are unknown).
    ``ingredient_ids``: catalog ids of the recognized lines. ``ingredient_texts``:
    the ``raw_text`` of every line plus the ``catalog_terms`` of the recognized ones
    (searched by word wishes and by free-text ingredients to use). ``ratings`` in any
    order (sorted by date here; same date: the given order). ``last_cooked``: date of
    the latest **done** meal with this recipe (not skipped, not leftovers), ``None``
    if never. ``to_try_since``: day the recipe was marked "da provare"; the bonus
    stops once the recipe is cooked on or after that day (PIANO.md §4.1).
    """

    recipe_id: RecipeId
    title: str
    category: str
    tags: tuple[str, ...] = ()
    total_min: int | None = None
    is_favorite: bool = False
    to_try: bool = False
    to_try_since: date | None = None
    ingredient_ids: frozenset[IngredientId] = frozenset()
    ingredient_texts: tuple[str, ...] = ()
    ratings: tuple[RatingInfo, ...] = ()
    last_cooked: date | None = None


@dataclass(frozen=True, slots=True)
class WeekSlot:
    """A ``meal_slot`` of the shown week.

    ``recipe_id``: the recipe of a ``recipe`` slot, or the recipe of the origin meal
    of a ``leftover`` slot (both count for variety). ``draft_recipe_id`` and
    ``draft_rejected`` are the stored draft of the round (used by "cambia").
    """

    slot_id: SlotId
    on: date
    meal: Meal
    kind: SlotKind
    recipe_id: RecipeId | None = None
    skipped: bool = False
    draft_recipe_id: RecipeId | None = None
    draft_rejected: tuple[RecipeId, ...] = ()


@dataclass(frozen=True, slots=True)
class IngredientToUse:
    """An ingredient to use: a catalog id (``text`` is then only a label) or free text."""

    ingredient_id: IngredientId | None = None
    text: str = ""


@dataclass(frozen=True, slots=True)
class Wishes:
    """``week_wishes`` of the shown week plus the automatic ingredients to use."""

    tags: tuple[str, ...] = ()
    words: tuple[str, ...] = ()
    ingredients_to_use: tuple[IngredientToUse, ...] = ()


# --- outputs -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Reason:
    """A positive reason: code + params (the UI writes the sentence)."""

    code: ReasonCode
    params: tuple[tuple[str, str | int], ...] = ()

    def as_dict(self) -> dict[str, object]:
        """JSON shape stored in ``meal_slot.draft_reasons``: ``{"code", "params"}``."""
        return {"code": self.code.value, "params": dict(self.params)}


@dataclass(frozen=True, slots=True)
class Part:
    """One term of the score; ``detail`` names the wish, the ingredient or the days."""

    signal: Signal
    value: float
    detail: str | int | None = None


@dataclass(frozen=True, slots=True)
class Score:
    recipe_id: RecipeId
    total: float
    parts: tuple[Part, ...]
    reasons: tuple[Reason, ...]


@dataclass(frozen=True, slots=True)
class Proposal:
    slot_id: SlotId
    recipe_id: RecipeId
    score: float
    reasons: tuple[Reason, ...]


@dataclass(frozen=True, slots=True)
class Change:
    """Result of "cambia" on one slot.

    ``rejected`` is the new ``draft_rejected`` of the slot (the old one plus the
    draft just discarded); ``proposal`` is ``None`` when no other recipe is left
    (outcome ``no_other_proposal``).
    """

    slot_id: SlotId
    proposal: Proposal | None
    rejected: tuple[RecipeId, ...]

    @property
    def outcome(self) -> ChangeOutcome:
        return "proposed" if self.proposal is not None else "no_other_proposal"


class SlotNotProposableError(ValueError):
    """The slot is unknown, not empty or in the past: Proponimi does not touch it."""

    def __init__(self, slot_id: SlotId) -> None:
        super().__init__(f"slot {slot_id} is not proposable")
        self.slot_id = slot_id


# --- text matching (the search of PIANO.md §4.1, ``recipes.search_prefixes``) --------

_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> tuple[str, ...]:
    return tuple(_WORD.findall(normalize(text)))


def _wish_query(wish: str) -> str:
    """The words of a word wish that describe a dish (``WISH_FILLER_WORDS`` left out)."""
    return " ".join(w for w in _words(wish) if w not in WISH_FILLER_WORDS)


def _found(query: str, words: frozenset[str]) -> bool:
    """Every search prefix of ``query`` starts a word of the text, as in the recipe
    search of §4.1: "zucchine" → ``zucchin*`` finds "zucchina" (§4.4)."""
    wanted = search_prefixes(query)
    return bool(wanted) and all(any(w.startswith(q) for w in words) for q in wanted)


@dataclass(frozen=True, slots=True)
class _Prepared:
    candidate: Candidate
    tags: frozenset[str]
    all_words: frozenset[str]
    ingredient_words: frozenset[str]
    ratings: tuple[RatingInfo, ...]


def _prepare(candidate: Candidate) -> _Prepared:
    ingredient_words = frozenset(w for text in candidate.ingredient_texts for w in _words(text))
    tag_words = frozenset(w for tag in candidate.tags for w in _words(tag))
    return _Prepared(
        candidate=candidate,
        tags=frozenset(normalize(tag) for tag in candidate.tags),
        all_words=frozenset(_words(candidate.title)) | tag_words | ingredient_words,
        ingredient_words=ingredient_words,
        ratings=tuple(sorted(candidate.ratings, key=lambda r: r.on)),
    )


# --- slots -------------------------------------------------------------------------


def is_weekend(day: date) -> bool:
    return day.weekday() >= FIRST_WEEKEND_DAY


def is_proposable(slot: WeekSlot, today: date) -> bool:
    """Only empty slots from today on (a pending draft does not make a slot full)."""
    return slot.kind == "empty" and slot.on >= today


def is_proposable_recipe(candidate: Candidate) -> bool:
    """A recipe Proponimi may draft: its category is in ``PROPOSABLE_CATEGORIES`` (D14)."""
    return candidate.category in PROPOSABLE_CATEGORIES


def _meal_key(slot: WeekSlot) -> tuple[date, int]:
    return (slot.on, _MEAL_ORDER[slot.meal])


def _previous_meal(slot: WeekSlot) -> tuple[date, Meal]:
    if slot.meal == "dinner":
        return (slot.on, "lunch")
    return (slot.on - timedelta(days=1), "dinner")


def _eaten_recipe(slot: WeekSlot, drafts: Mapping[SlotId, RecipeId]) -> RecipeId | None:
    """Recipe of a slot for variety: planned (or leftovers of) or proposed in this round."""
    if slot.kind in ("recipe", "leftover") and not slot.skipped:
        return slot.recipe_id
    return drafts.get(slot.slot_id)


@dataclass(frozen=True, slots=True)
class WeekContext:
    """What the rest of the week says about one slot (variety)."""

    uses: Mapping[RecipeId, int]
    previous_category: str | None = None


def _context(
    target: WeekSlot,
    slots: Sequence[WeekSlot],
    drafts: Mapping[SlotId, RecipeId],
    categories: Mapping[RecipeId, str],
) -> WeekContext:
    uses: Counter[RecipeId] = Counter()
    previous_key = _previous_meal(target)
    previous_category: str | None = None
    for slot in slots:
        if slot.slot_id == target.slot_id:
            continue
        recipe_id = _eaten_recipe(slot, drafts)
        if recipe_id is None:
            continue
        uses[recipe_id] += 1
        if (slot.on, slot.meal) == previous_key:
            previous_category = categories.get(recipe_id)
    return WeekContext(uses=uses, previous_category=previous_category)


# --- score -------------------------------------------------------------------------


def _noise(seed: int, slot_id: SlotId, recipe_id: RecipeId) -> float:
    digest = blake2b(f"{seed}:{slot_id}:{recipe_id}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") / 2**64 * NOISE_MAX


def _rating_parts(ratings: Sequence[RatingInfo], weekend: bool) -> list[Part]:
    if not ratings:
        return []
    parts: list[Part] = []
    stars = [r.stars for r in ratings if r.stars is not None]
    if stars:
        parts.append(Part(Signal.RATING_MEAN, sum(stars) / len(stars) - RATING_NEUTRAL_STARS))
    liked = sum(1 for r in ratings if r.verdict == "liked")
    disliked = len(ratings) - liked
    if liked:
        parts.append(Part(Signal.LIKED_VOTES, liked * LIKED_VOTE, liked))
    if disliked:
        parts.append(Part(Signal.DISLIKED_VOTES, disliked * DISLIKED_VOTE, disliked))
    last = ratings[-1]
    if last.verdict == "disliked":
        parts.append(Part(Signal.LAST_DISLIKED, LAST_DISLIKED))
    complex_votes = sum(1 for r in ratings if r.effort == "too_complex")
    if complex_votes:
        if weekend:
            value = complex_votes * TOO_COMPLEX_WEEKEND
        elif last.effort == "too_complex":
            value = (complex_votes - 1) * TOO_COMPLEX_WEEKDAY + TOO_COMPLEX_WEEKDAY_LAST
        else:
            value = complex_votes * TOO_COMPLEX_WEEKDAY
        parts.append(Part(Signal.TOO_COMPLEX, value, complex_votes))
    return parts


def _history_parts(candidate: Candidate, day: date) -> list[Part]:
    if candidate.last_cooked is None:
        return [Part(Signal.NEVER_COOKED, NEVER_COOKED)]
    days = max(0, (day - candidate.last_cooked).days)
    if days <= COOKED_RECENTLY_DAYS:
        return [Part(Signal.COOKED_RECENTLY, COOKED_RECENTLY, days)]
    if days >= NOT_COOKED_LATELY_DAYS:
        return [Part(Signal.NOT_COOKED_LATELY, NOT_COOKED_LATELY, days)]
    return []


def _still_to_try(candidate: Candidate) -> bool:
    if not candidate.to_try:
        return False
    cooked, since = candidate.last_cooked, candidate.to_try_since
    return cooked is None or since is None or cooked < since


def _capped(signal: Signal, details: Iterable[str], weight: float, cap: float) -> list[Part]:
    parts: list[Part] = []
    total = 0.0
    for detail in details:
        value = min(weight, cap - total)
        if value <= 0:
            break
        parts.append(Part(signal, value, detail))
        total += value
    return parts


def _matched_wishes(prepared: _Prepared, wishes: Wishes) -> list[str]:
    matched: list[str] = []
    seen: set[str] = set()
    for wish, is_tag in [(t, True) for t in wishes.tags] + [(w, False) for w in wishes.words]:
        key = normalize(wish)
        if not key or key in seen:
            continue
        seen.add(key)
        if (key in prepared.tags) if is_tag else _found(_wish_query(wish), prepared.all_words):
            matched.append(wish)
    return matched


def _ingredient_key(item: IngredientToUse) -> str:
    if item.ingredient_id is not None:
        return f"id:{item.ingredient_id}"
    return f"text:{normalize(item.text)}"


def _matched_ingredients(prepared: _Prepared, wishes: Wishes) -> list[IngredientToUse]:
    matched: list[IngredientToUse] = []
    seen: set[str] = set()
    for item in wishes.ingredients_to_use:
        key = _ingredient_key(item)
        if key in seen or key == "text:":
            continue
        seen.add(key)
        if item.ingredient_id is not None:
            found = item.ingredient_id in prepared.candidate.ingredient_ids
        else:
            found = _found(item.text, prepared.ingredient_words)
        if found:
            matched.append(item)
    return matched


def _ingredient_reason(item: IngredientToUse) -> Reason:
    if item.ingredient_id is not None:
        return Reason(ReasonCode.USES_INGREDIENT, (("ingredient_id", item.ingredient_id),))
    return Reason(ReasonCode.USES_INGREDIENT, (("text", item.text),))


def _reasons(
    parts: Sequence[Part], prepared: _Prepared, ingredients: Sequence[IngredientToUse]
) -> tuple[Reason, ...]:
    """At most ``MAX_REASONS`` positive reasons, in ``ReasonCode`` priority."""
    signals = {p.signal: p for p in parts}
    reasons: list[Reason] = []
    if Signal.TO_TRY in signals:
        reasons.append(Reason(ReasonCode.TO_TRY))
    reasons.extend(
        Reason(ReasonCode.WISH, (("wish", str(p.detail)),))
        for p in parts
        if p.signal is Signal.WISH
    )
    reasons.extend(_ingredient_reason(item) for item in ingredients)
    if Signal.FAVORITE in signals:
        reasons.append(Reason(ReasonCode.FAVORITE))
    rating_total = sum(p.value for p in parts if p.signal in _RATING_SIGNALS)
    if rating_total > 0 and prepared.ratings[-1].verdict == "liked":
        reasons.append(Reason(ReasonCode.LIKED))
    lately = signals.get(Signal.NOT_COOKED_LATELY)
    if lately is not None and isinstance(lately.detail, int):
        reasons.append(Reason(ReasonCode.NOT_COOKED_LATELY, (("days", lately.detail),)))
    if Signal.NEVER_COOKED in signals and Signal.TO_TRY not in signals:
        reasons.append(Reason(ReasonCode.NEVER_COOKED))
    return tuple(reasons[:MAX_REASONS])


def _score(
    prepared: _Prepared, slot: WeekSlot, wishes: Wishes, context: WeekContext, seed: int
) -> Score:
    candidate = prepared.candidate
    weekend = is_weekend(slot.on)
    parts: list[Part] = []
    if candidate.is_favorite:
        parts.append(Part(Signal.FAVORITE, FAVORITE))
    parts.extend(_rating_parts(prepared.ratings, weekend))
    parts.extend(_history_parts(candidate, slot.on))
    if _still_to_try(candidate):
        parts.append(Part(Signal.TO_TRY, TO_TRY))
    parts.extend(_capped(Signal.WISH, _matched_wishes(prepared, wishes), WISH, WISH_MAX))
    ingredients = _matched_ingredients(prepared, wishes)
    ingredient_parts = _capped(
        Signal.USES_INGREDIENT,
        [_ingredient_key(item) for item in ingredients],
        INGREDIENT_TO_USE,
        INGREDIENT_TO_USE_MAX,
    )
    parts.extend(ingredient_parts)
    ingredients = ingredients[: len(ingredient_parts)]
    total_min = candidate.total_min
    if not weekend and total_min is not None and total_min > WEEKDAY_MAX_MINUTES:
        parts.append(Part(Signal.LONG_WEEKDAY, LONG_WEEKDAY, total_min))
    uses = context.uses.get(candidate.recipe_id, 0)
    if uses:
        parts.append(Part(Signal.SAME_RECIPE_IN_WEEK, uses * SAME_RECIPE_IN_WEEK, uses))
    if context.previous_category is not None and context.previous_category == candidate.category:
        parts.append(Part(Signal.SAME_CATEGORY_AS_PREVIOUS, SAME_CATEGORY_AS_PREVIOUS))
    parts.append(Part(Signal.NOISE, _noise(seed, slot.slot_id, candidate.recipe_id)))
    return Score(
        recipe_id=candidate.recipe_id,
        total=sum(p.value for p in parts),
        parts=tuple(parts),
        reasons=_reasons(parts, prepared, ingredients),
    )


def score_candidate(
    candidate: Candidate,
    slot: WeekSlot,
    *,
    wishes: Wishes | None = None,
    context: WeekContext | None = None,
    seed: int = 0,
) -> Score:
    """Score of one recipe for one slot, with every term (``parts``) and the reasons."""
    return _score(
        _prepare(candidate), slot, wishes or Wishes(), context or WeekContext(uses={}), seed
    )


def _best(
    prepared: Sequence[_Prepared],
    slot: WeekSlot,
    wishes: Wishes,
    context: WeekContext,
    seed: int,
    excluded: frozenset[RecipeId],
) -> Proposal | None:
    best: Score | None = None
    for item in prepared:
        if item.candidate.recipe_id in excluded or not is_proposable_recipe(item.candidate):
            continue
        score = _score(item, slot, wishes, context, seed)
        # Highest score; equal scores: the lowest recipe id (deterministic).
        if best is None or (score.total, -score.recipe_id) > (best.total, -best.recipe_id):
            best = score
    if best is None:
        return None
    return Proposal(slot.slot_id, best.recipe_id, best.total, best.reasons)


# --- Proponimi and "cambia" ----------------------------------------------------------


def propose_week(
    candidates: Iterable[Candidate],
    slots: Iterable[WeekSlot],
    *,
    today: date,
    seed: int,
    wishes: Wishes | None = None,
) -> tuple[Proposal, ...]:
    """One proposal for every proposable slot of the week (a new round).

    Slots are filled in meal order; each proposal counts for the variety of the next
    ones. Pending drafts and ``draft_rejected`` of the previous round are ignored (a
    new round replaces them). No proposable candidates → no proposals.
    """
    prepared = [_prepare(c) for c in candidates]
    categories = {p.candidate.recipe_id: p.candidate.category for p in prepared}
    ordered = sorted(slots, key=_meal_key)
    assigned: dict[SlotId, RecipeId] = {}
    proposals: list[Proposal] = []
    for slot in ordered:
        if not is_proposable(slot, today):
            continue
        context = _context(slot, ordered, assigned, categories)
        proposal = _best(prepared, slot, wishes or Wishes(), context, seed, frozenset())
        if proposal is None:
            break
        assigned[slot.slot_id] = proposal.recipe_id
        proposals.append(proposal)
    return tuple(proposals)


def change_proposal(
    slot_id: SlotId,
    candidates: Iterable[Candidate],
    slots: Iterable[WeekSlot],
    *,
    today: date,
    seed: int,
    wishes: Wishes | None = None,
) -> Change:
    """The "cambia" action: the best next recipe for one slot, minus the rejected ones.

    The current draft counts as rejected (it is a "no"). The other drafts of the week
    count for variety. Nothing else changes: the caller stores ``rejected`` in the
    slot's ``draft_rejected`` and the new draft; a new ``propose_week`` starts over.
    Raises ``SlotNotProposableError`` for an unknown or not proposable slot.
    """
    ordered = sorted(slots, key=_meal_key)
    target = next((s for s in ordered if s.slot_id == slot_id), None)
    if target is None or not is_proposable(target, today):
        raise SlotNotProposableError(slot_id)
    rejected = list(dict.fromkeys(target.draft_rejected))
    if target.draft_recipe_id is not None and target.draft_recipe_id not in rejected:
        rejected.append(target.draft_recipe_id)
    drafts = {
        s.slot_id: s.draft_recipe_id
        for s in ordered
        if s.draft_recipe_id is not None and s.slot_id != slot_id and is_proposable(s, today)
    }
    prepared = [_prepare(c) for c in candidates]
    categories = {p.candidate.recipe_id: p.candidate.category for p in prepared}
    context = _context(target, ordered, drafts, categories)
    proposal = _best(prepared, target, wishes or Wishes(), context, seed, frozenset(rejected))
    return Change(slot_id=slot_id, proposal=proposal, rejected=tuple(rejected))
