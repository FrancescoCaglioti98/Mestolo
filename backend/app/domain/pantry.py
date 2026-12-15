"""Pantry estimate (PIANO.md §4.8): pure functions, no I/O, no clock.

The state of a pantry product is computed from its events (purchases, answers) and
from the uses derived from the plan and from the cooking mode. Nothing here reads
the database, the catalog file or the system clock: ``today`` is always an argument.

Guiding rule (PIANO.md §1, LEZIONI.md §8): **in doubt the estimate is lower, never
higher**, and a product never becomes "finished" without an explicit answer.

Inputs
    ``Product`` (the ``pantry_product`` row plus ``shelf_life_days`` and
    ``usual_package`` from the catalog), ``Event`` (the ``pantry_event`` rows, in time
    order, with their local day), ``Use`` (one per done meal or off-plan cooking that
    uses the product, in the product's unit) and ``today`` (from the client).

Output
    ``PantryState`` with ``amount`` (``None`` = unknown), ``confidence``, ``status``
    and ``reasons`` (codes for the "why" in the UI), plus the derived fields the
    shopping list, the cards and the home need.

Functions
    ``estimate``, ``calibrate``, ``purchase_rhythm``, ``confidence``, ``needs_check``,
    ``prudent_check``, ``is_counted_shortage``, ``counts_as_to_buy``, ``shows_on_card``,
    ``is_expiring_soon``, ``urgent_questions``, ``rhythm_question_paused``,
    ``shown_estimate``, ``is_in_doubt``, ``attribute_change_doubt``.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from itertools import pairwise
from statistics import median
from typing import Literal

from app.domain.catalog import UsualPackage
from app.domain.scaling import DisplayQuantity, Rounding, round_quantity

# --- constants (PIANO.md §4.8 and §0): each one is defined here and only here ------

INITIAL_MARGIN = 1.15
MARGIN_MIN = 1.0
MARGIN_MAX = 2.0
MARGIN_UP = 1.10
MARGIN_DOWN = 0.95
LOW_FRACTION = 0.2
RHYTHM_WINDOW = 5
RHYTHM_DUE_FACTOR = 0.9
HIGH_DAYS = 14
HIGH_USES = 4
MEDIUM_DAYS = 35
NEAR_ZERO_FRACTION = 0.25
MAX_URGENT = 2
EXPIRY_SOON_DAYS = 5
TO_TASTE_USE_LOWERS_CONFIDENCE = False
# D15 (b) (PIANO.md §0, FIX-16): after "Abbastanza" or "ce l'ho" the home's question on a
# stock whose purchase rhythm is due does not come back for these days
# (``rhythm_question_paused``). The rhythm still counts from the last purchase, so the
# stock stays in "Controlla prima di uscire" until the next purchase.
RHYTHM_QUESTION_PAUSE_DAYS = 7
# D16 (PIANO.md §0, FIX-17): what the list does with an estimate that the counted uses
# alone brought below the need (or to zero): only the alignment's quantity minus the
# done meals' exact doses, with no unknown or "q.b." use, no "sta finendo", no answer,
# confidence ``high``/``medium`` from time and uses and the purchase rhythm not due
# (``is_counted_shortage``). "buy" = (a): to buy, and a zero reached this way does not
# lower the confidence to ``low`` (the status stays ``basso``/``incerto``, never
# ``finito``); "check" = (c): "Controlla prima di uscire" (rules 10-11 to the letter).
# The estimate itself never changes, and the home's urgent questions (rule 12) neither.
CountedShortageRule = Literal["buy", "check"]
COUNTED_SHORTAGE_RULE: CountedShortageRule = "buy"
# D17 (PIANO.md §0, FIX-17): a counted shortage that also has a doubt which can only lower
# the estimate (``LOWERING_DOUBTS``: a fresh product past its typical shelf life, a card
# ignored, the expiry date passed, the purchase rhythm due; not the rhythm of a stock,
# which D15 keeps in "Controlla" until the next purchase). "buy" = (a): to buy anyway, the
# estimate is already short and the doubt says there may be even less; "check" = (b): in
# "Controlla prima di uscire", as D16 reads to the letter. Only with D16 (a). Unknown and
# "q.b." uses stay with D16: the amount is not counted, so they keep "Controlla".
LoweringDoubtRule = Literal["buy", "check"]
SHORTAGE_WITH_LOWERING_DOUBT_RULE: LoweringDoubtRule = "buy"
# D11 (PIANO.md §0): which dose a done meal uses when its recipe changed afterwards
# (``app.domain.pantry_uses.dose_versions``). "as_cooked" = (a), the recipe as it was
# when the meal was cooked; "lowest_estimate" = (b), the old or the new one, whichever
# uses more; "current" = (c), the recipe as it is now (raises the estimate).
DoneMealDoseRule = Literal["as_cooked", "lowest_estimate", "current"]
DONE_MEAL_DOSE_RULE: DoneMealDoseRule = "as_cooked"
# A product known only by its text (no catalog entry: an unrecognized line ticked in
# the list, a free-text "Aggiungi", T31) has no kind and no typical shelf life.
# Fresh is the prudent kind (it becomes "incerto" with time); 7 days is the median of
# the catalog's fresh entries and one plan week, so an item bought for the week stays
# until a meal uses it (D10) and then becomes uncertain (docs/DECISIONI.md, T31).
TEXT_PRODUCT_KIND: Literal["fresh", "long_life"] = "fresh"
TEXT_PRODUCT_SHELF_LIFE_DAYS = 7
# D12 (PIANO.md §0, T23): a fresh product "in casa" is an ingredient to use in the last
# days of its typical shelf life (``app.domain.wishes.pantry_to_use``).
FRESH_NEAR_END_DAYS = 2

# --- closed sets of values ---------------------------------------------------------
# The strings are the ones stored in the tables (``app.models.enums``, checked by a
# test); the domain does not import the models package.

Kind = Literal["fresh", "long_life"]
Unit = Literal["g", "ml", "piece"]
EventType = Literal[
    "purchase",
    "have",
    "to_buy",
    "finished",
    "running_low",
    "enough",
    "manual_set",
    "fresh_finished",
    "fresh_uncertain",
]
EventSource = Literal["list", "bulk", "barcode", "manual", "card", "check", "question"]
#: ``plan``: a done meal of the plan; ``cooking``: the cooking mode outside the plan.
UseSource = Literal["plan", "cooking"]
Confidence = Literal["high", "medium", "low"]
#: Fresh products: ``in_casa|incerto|finito|sconosciuto``; long-life products:
#: ``ok|basso|finito|sconosciuto`` (codes of PIANO.md §4.8, translated by the UI).
Status = Literal["in_casa", "incerto", "finito", "sconosciuto", "ok", "basso"]
StockState = Literal["ok", "running_low", "finished"]
#: ``none``: enough; ``check``: "Controlla prima di uscire"; ``buy``: to buy.
CheckDecision = Literal["none", "check", "buy"]
#: Explicit answer still in force since the last alignment.
ExplicitAnswer = Literal["to_buy", "finished"]


class Reason(StrEnum):
    """Codes that explain a state or a question (the UI translates them)."""

    NEVER_SEEN = "never_seen"
    PURCHASED = "purchased"
    PURCHASED_USUAL_PACKAGE = "purchased_usual_package"
    PURCHASED_UNKNOWN_AMOUNT = "purchased_unknown_amount"
    CARRIED_OVER = "carried_over"
    ANSWERED_HAVE = "answered_have"
    ANSWERED_ENOUGH = "answered_enough"
    ANSWERED_TO_BUY = "answered_to_buy"
    ANSWERED_FINISHED = "answered_finished"
    MANUAL_SET = "manual_set"
    RUNNING_LOW = "running_low"
    CARD_IGNORED = "card_ignored"
    #: A doubt kept without an answer: ``fresh_uncertain`` not from a card (FIX-25: the
    #: product's kind, stock flag or expiry date changed while it was in doubt).
    DOUBT_KEPT = "doubt_kept"
    UNKNOWN_USE = "unknown_use"
    ESTIMATE_ZERO = "estimate_zero"
    MANY_USES = "many_uses"
    NOT_RECENT = "not_recent"
    STALE = "stale"
    RHYTHM_DUE = "rhythm_due"
    SHELF_LIFE_PASSED = "shelf_life_passed"
    EXPIRED = "expired"
    NEEDED_SOON = "needed_soon"


_CONFIDENCE_RANK: dict[Confidence, int] = {"low": 0, "medium": 1, "high": 2}

# Events that fix a quantity (rule 1): after one of them the uses start again.
_ALIGNING: frozenset[EventType] = frozenset(
    {"purchase", "have", "enough", "manual_set", "to_buy", "finished", "fresh_finished"}
)
#: Explicit answers saying the product is there ("ce l'ho", "Abbastanza"): D15.
_CONFIRMING: frozenset[EventType] = frozenset({"have", "enough"})
#: Doubts that can only lower an estimate (D17): a fresh product past its typical shelf
#: life, a card ignored (it may be finished), the expiry date passed, the purchase rhythm
#: due (it is usually bought again by now). A doubt kept across a change of the product's
#: attributes (FIX-25) stands for one of these: the other doubts do not depend on them.
LOWERING_DOUBTS: frozenset[Reason] = frozenset(
    {
        Reason.SHELF_LIFE_PASSED,
        Reason.CARD_IGNORED,
        Reason.EXPIRED,
        Reason.RHYTHM_DUE,
        Reason.DOUBT_KEPT,
    }
)
#: Statuses that already say "in doubt" (with ``low`` confidence: ``is_in_doubt``).
_DOUBTFUL_STATUSES: frozenset[Status] = frozenset({"incerto", "basso", "sconosciuto"})


# --- inputs and outputs ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Product:
    """A pantry product: the ``pantry_product`` row plus catalog data.

    ``margin`` is the stored per-product margin (``INITIAL_MARGIN`` for a new
    product, then changed only by ``calibrate``). ``usual_package`` is used only if
    its unit is the product's unit.
    """

    item_key: str
    kind: Kind
    is_stock: bool
    unit: Unit
    margin: float
    shelf_life_days: int
    usual_package: UsualPackage | None = None
    expires_on: date | None = None


@dataclass(frozen=True, slots=True)
class Event:
    """A ``pantry_event``. ``on`` is its **local** day (the service converts ``at``).

    ``amount`` is in the product's unit. For ``have``/``enough`` it is the quantity
    needed until Sunday when the answer was given (``None`` if nothing quantified).
    """

    type: EventType
    on: date
    amount: float | None = None
    source: EventSource = "manual"


@dataclass(frozen=True, slots=True)
class Use:
    """One done meal (or off-plan cooking) that uses the product.

    ``amount`` is the recipe dose scaled to the meal's servings, in the product's
    unit; ``None`` when the line does not convert (incompatible unit) or is "q.b."
    (then ``to_taste`` is true).
    """

    on: date
    amount: float | None
    source: UseSource = "plan"
    to_taste: bool = False


@dataclass(frozen=True, slots=True)
class PantryState:
    """Estimated state of one product on ``today`` (PIANO.md §4.8, "Uscita")."""

    item_key: str
    kind: Kind
    is_stock: bool
    amount: float | None
    confidence: Confidence
    status: Status
    reasons: tuple[Reason, ...] = ()
    stock_state: StockState = "ok"
    #: Explicit "to buy" / "finished" answer still in force (only these lead to ``buy``).
    answer: ExplicitAnswer | None = None
    rhythm_due: bool = False
    #: Amount fixed by the last alignment (``A + carried`` after a purchase).
    reference_amount: float | None = None
    aligned_on: date | None = None
    last_purchase_on: date | None = None
    #: Last day an urgent question about the product was answered.
    last_question_on: date | None = None
    #: Day of the last "ce l'ho" / "Abbastanza" (any source) when it is the product's
    #: last event: no purchase or other answer after it (D15, ``rhythm_question_paused``).
    confirmed_on: date | None = None
    #: D16: confidence of ``amount`` from time and uses alone (rule 7 and the alignment)
    #: when it is the alignment's quantity minus counted uses only (no unknown or "q.b."
    #: use, no "sta finendo", no explicit answer); ``None`` otherwise. It leaves out the
    #: doubts that can only lower the estimate (``LOWERING_DOUBTS``, D17).
    counted_confidence: Confidence | None = None


@dataclass(frozen=True, slots=True)
class UrgentQuestion:
    """A question for the home (answers: Abbastanza / Sta finendo / Finito)."""

    item_key: str
    reason: Reason


# --- small pure helpers --------------------------------------------------------------


def clamp_margin(margin: float) -> float:
    """The margin always stays in ``[MARGIN_MIN, MARGIN_MAX]`` (rule 3)."""
    return min(MARGIN_MAX, max(MARGIN_MIN, margin))


def min_confidence(*levels: Confidence) -> Confidence:
    """The lowest of the given confidence levels."""
    return min(levels, key=lambda level: _CONFIDENCE_RANK[level])


def confidence_rank(level: Confidence) -> int:
    """``low`` < ``medium`` < ``high`` as 0, 1, 2 (for comparisons)."""
    return _CONFIDENCE_RANK[level]


def purchase_rhythm(purchases: Iterable[date]) -> float | None:
    """Median of the days between the last ``RHYTHM_WINDOW`` purchases (rule 6).

    Purchases on the same day count once (one shopping trip). ``None`` with fewer
    than two purchase days.
    """
    days = sorted(set(purchases))[-RHYTHM_WINDOW:]
    if len(days) < 2:
        return None
    return float(median((later - earlier).days for earlier, later in pairwise(days)))


def is_rhythm_due(purchases: Iterable[date], today: date) -> bool:
    """Days since the last purchase ≥ ``RHYTHM_DUE_FACTOR`` * rhythm (rule 6)."""
    days = sorted(set(purchases))
    rhythm = purchase_rhythm(days)
    if rhythm is None:
        return False
    return (today - days[-1]).days >= RHYTHM_DUE_FACTOR * rhythm


def confidence(
    days_since_alignment: int, uses_since: int, unknown_uses: int, rhythm_due: bool
) -> Confidence:
    """Confidence over time (rule 7).

    ``high`` within ``HIGH_DAYS`` days and ``HIGH_USES`` uses of the alignment, with no
    unknown use and the purchase rhythm not due; ``medium`` up to ``MEDIUM_DAYS``
    days; otherwise ``low``. An unknown use always gives ``low`` (rule 2: better to
    ask than to invent).
    """
    if unknown_uses > 0:
        return "low"
    if days_since_alignment <= HIGH_DAYS and uses_since <= HIGH_USES and not rhythm_due:
        return "high"
    if days_since_alignment <= MEDIUM_DAYS:
        return "medium"
    return "low"


def calibrate(
    margin: float, estimate_before: float | None, answer: EventType, need: float | None = None
) -> float:
    """New margin after an answer (rule 4).

    ``finished``/``fresh_finished``/``to_buy`` while the estimate said there was at
    least what was needed (and more than nothing) → ``* MARGIN_UP``; ``have``/``enough``
    while the estimate was zero or below the need → ``* MARGIN_DOWN``; otherwise
    unchanged. An unknown estimate teaches nothing. Always within the bounds.
    """
    current = clamp_margin(margin)
    if estimate_before is None:
        return current
    required = need if need is not None and need > 0 else 0.0
    if answer in ("finished", "fresh_finished", "to_buy"):
        if estimate_before > 0 and estimate_before >= required:
            return clamp_margin(current * MARGIN_UP)
    elif answer in ("have", "enough") and (estimate_before <= 0 or estimate_before < required):
        return clamp_margin(current * MARGIN_DOWN)
    return current


def is_expiring_soon(product: Product, today: date) -> bool:
    """The product expires within ``EXPIRY_SOON_DAYS`` (D4), or has expired."""
    if product.expires_on is None:
        return False
    return (product.expires_on - today).days <= EXPIRY_SOON_DAYS


# --- the estimate ----------------------------------------------------------------------


class _Fold:
    """Running state while the timeline is replayed (private, mutable on purpose)."""

    __slots__ = (
        "aligned_on",
        "amount",
        "answer",
        "base",
        "bound_only",
        "present",
        "reasons",
        "reference",
        "running_low",
        "uncertain",
        "unknown_uses",
        "uses",
    )

    def __init__(self) -> None:
        self.aligned_on: date | None = None
        self.amount: float | None = None
        self.reference: float | None = None
        self.base: Confidence = "low"
        self.answer: ExplicitAnswer | None = None
        self.uses = 0
        self.unknown_uses = 0
        self.running_low = False
        self.uncertain = False
        # The amount is only an upper bound (a "q.b." use of unknown size, or the cap of
        # "sta finendo"): it is never carried into a purchase (rule 1, D9, FIX-2/3).
        self.bound_only = False
        # "I have it" said on a zero estimate without a quantity: present until a use.
        self.present = False
        self.reasons: list[Reason] = []

    def align(
        self,
        on: date,
        amount: float | None,
        base: Confidence,
        reason: Reason,
        answer: ExplicitAnswer | None = None,
    ) -> None:
        self.aligned_on = on
        self.amount = amount
        self.reference = amount
        self.base = base
        self.answer = answer
        self.uses = 0
        self.unknown_uses = 0
        self.running_low = False
        self.uncertain = False
        self.bound_only = False
        self.present = False
        self.reasons = [reason]

    def counted(self) -> bool:
        """The amount is the alignment's quantity minus counted uses only (D16): at least
        one use since the alignment, no unknown or "q.b." use, no "sta finendo", no
        explicit answer, no "ce l'ho" said on a zero estimate without a quantity."""
        return (
            self.aligned_on is not None
            and self.amount is not None
            and self.uses > 0
            and self.answer is None
            and not self.bound_only
            and self.unknown_uses == 0
            and not self.running_low
            and not self.present
        )

    def zero_estimate(self) -> bool:
        """The estimate reached zero without an explicit answer (rule 10)."""
        return (
            self.answer is None
            and not self.present
            and self.amount is not None
            and self.amount <= 0
        )


def _usual_amount(product: Product) -> float | None:
    package = product.usual_package
    if package is None or package.unit != product.unit or package.amount <= 0:
        return None
    return package.amount


def _shelf_life_passed(product: Product, fold: _Fold, day: date) -> bool:
    if product.kind != "fresh" or fold.aligned_on is None or fold.answer is not None:
        return False
    return (day - fold.aligned_on).days >= product.shelf_life_days


def _is_expired(product: Product, day: date) -> bool:
    return product.expires_on is not None and product.expires_on < day


def _time_confidence(fold: _Fold, purchases: Sequence[date], day: date) -> Confidence:
    """Confidence from the alignment, the time and the uses alone (rule 7)."""
    if fold.aligned_on is None:
        return "low"
    days = max(0, (day - fold.aligned_on).days)
    return min_confidence(
        fold.base,
        confidence(days, fold.uses, fold.unknown_uses, is_rhythm_due(purchases, day)),
    )


def _counted_zero(fold: _Fold, purchases: Sequence[date], day: date) -> bool:
    """D16 (a): a zero reached by counted uses alone, the rhythm not due."""
    return COUNTED_SHORTAGE_RULE == "buy" and fold.counted() and not is_rhythm_due(purchases, day)


def _confidence_on(
    product: Product, fold: _Fold, purchases: Sequence[date], day: date
) -> Confidence:
    """Confidence of the running state on ``day`` (also used for ``carried``, rule 1).

    A zero estimate lowers it to ``low`` (rule 10) unless the counted uses alone brought
    it there (D16 (a), ``_counted_zero``)."""
    if fold.aligned_on is None:
        return "low"
    level = _time_confidence(fold, purchases, day)
    if (
        fold.uncertain
        or (fold.zero_estimate() and not _counted_zero(fold, purchases, day))
        or _is_expired(product, day)
        or _shelf_life_passed(product, fold, day)
    ):
        return "low"
    return level


def _apply_event(product: Product, fold: _Fold, event: Event, purchases: list[date]) -> None:
    amount = None if event.amount is None else max(0.0, event.amount)
    kind = event.type
    if kind == "purchase":
        before = _confidence_on(product, fold, purchases, event.on)
        if amount is not None:
            # Rule 1: carried only if trusted; an upper bound is never carried (FIX-2/3).
            trusted = before == "high" and not fold.bound_only
            carried = fold.amount if trusted and fold.amount is not None else 0.0
            fold.align(event.on, amount + carried, "high", Reason.PURCHASED)
            if carried > 0:
                fold.reasons.append(Reason.CARRIED_OVER)
        elif product.kind == "fresh":
            fold.align(event.on, None, "high", Reason.PURCHASED)
        elif (package := _usual_amount(product)) is not None:
            fold.align(event.on, package, "medium", Reason.PURCHASED_USUAL_PACKAGE)
        else:
            fold.align(event.on, None, "medium", Reason.PURCHASED_UNKNOWN_AMOUNT)
        purchases.append(event.on)
    elif kind in ("have", "enough"):
        # "I have it": at least what was needed (rule 5). On a zero estimate with no
        # quantity it stays zero but "present" (not "low") until the next use, so
        # the uses after the answer can still bring it back to "low".
        known = [value for value in (fold.amount, amount) if value is not None]
        reason = Reason.ANSWERED_HAVE if kind == "have" else Reason.ANSWERED_ENOUGH
        fold.align(event.on, max(known) if known else None, "medium", reason)
        fold.present = fold.amount is not None and fold.amount <= 0
    elif kind == "manual_set":
        fold.align(
            event.on, amount if amount is not None else fold.amount, "medium", Reason.MANUAL_SET
        )
    elif kind == "to_buy":
        fold.align(event.on, 0.0, "high", Reason.ANSWERED_TO_BUY, answer="to_buy")
    elif kind in ("finished", "fresh_finished"):
        fold.align(event.on, 0.0, "high", Reason.ANSWERED_FINISHED, answer="finished")
    elif kind == "running_low":
        package = _usual_amount(product)
        base = package if package is not None else fold.reference
        cap = LOW_FRACTION * base if base is not None else None
        # min(unknown, cap) stays unknown: the cap is an upper bound, not a quantity.
        if fold.amount is not None and cap is not None:
            fold.amount = min(fold.amount, cap)
        fold.running_low = True
        fold.bound_only = True
        fold.reasons.append(Reason.RUNNING_LOW)
    else:  # fresh_uncertain: a card ignored, or a doubt kept (FIX-25)
        fold.uncertain = True
        fold.reasons.append(Reason.CARD_IGNORED if event.source == "card" else Reason.DOUBT_KEPT)


def _apply_use(fold: _Fold, use: Use, margin: float) -> None:
    if fold.aligned_on is None:
        return  # nothing to scale before the first alignment
    fold.uses += 1
    if use.amount is None:
        if TO_TASTE_USE_LOWERS_CONFIDENCE or not use.to_taste:
            fold.unknown_uses += 1
        # D9 (b): the confidence stays, but an unknown quantity was used.
        fold.bound_only = True
        return
    if use.amount > 0:
        fold.present = False
    if fold.amount is not None:
        fold.amount = max(0.0, fold.amount - max(0.0, use.amount) * margin)


def _status(product: Product, fold: _Fold, today: date) -> Status:
    fresh = product.kind == "fresh"
    if fold.answer == "finished":
        return "finito"
    if fold.aligned_on is None:
        if fold.running_low:
            return "incerto" if fresh else "basso"
        if fold.uncertain and fresh:
            return "incerto"
        return "sconosciuto"
    zero = fold.zero_estimate()
    if fresh:
        uncertain = (
            fold.answer is not None
            or fold.uncertain
            or fold.running_low
            or zero
            or _shelf_life_passed(product, fold, today)
            or _is_expired(product, today)
        )
        return "incerto" if uncertain else "in_casa"
    if fold.answer is not None or fold.running_low or zero:
        return "basso"
    return "ok"


def _degradation_reasons(
    product: Product, fold: _Fold, purchases: Sequence[date], today: date
) -> list[Reason]:
    reasons: list[Reason] = []
    if fold.aligned_on is None:
        return [Reason.NEVER_SEEN]
    days = (today - fold.aligned_on).days
    if fold.unknown_uses > 0:
        reasons.append(Reason.UNKNOWN_USE)
    if fold.zero_estimate():
        reasons.append(Reason.ESTIMATE_ZERO)
    if fold.uses > HIGH_USES:
        reasons.append(Reason.MANY_USES)
    if days > MEDIUM_DAYS:
        reasons.append(Reason.STALE)
    elif days > HIGH_DAYS:
        reasons.append(Reason.NOT_RECENT)
    if is_rhythm_due(purchases, today):
        reasons.append(Reason.RHYTHM_DUE)
    if _shelf_life_passed(product, fold, today):
        reasons.append(Reason.SHELF_LIFE_PASSED)
    if _is_expired(product, today):
        reasons.append(Reason.EXPIRED)
    return reasons


def _stock_state(fold: _Fold) -> StockState:
    if fold.answer == "finished":
        return "finished"
    if fold.answer == "to_buy" or fold.running_low:
        return "running_low"
    return "ok"


def estimate(
    product: Product, events: Sequence[Event], uses: Sequence[Use], today: date
) -> PantryState:
    """State of ``product`` on ``today`` from its events and uses (PIANO.md §4.8).

    The timeline is replayed by day; on the same day the events come first (in the
    given order) and the uses after them, so a use is never lost before a purchase
    of the same day (the lower estimate). Each use after the alignment removes
    ``amount * margin`` (rule 2); the amount never goes below zero and never becomes
    "finished" without an explicit answer (rule 10).
    """
    margin = clamp_margin(product.margin)
    timeline: list[tuple[date, int, int, Event | Use]] = [
        (event.on, 0, index, event) for index, event in enumerate(events)
    ]
    timeline += [(use.on, 1, index, use) for index, use in enumerate(uses)]
    timeline.sort(key=lambda entry: (entry[0], entry[1], entry[2]))

    fold = _Fold()
    purchases: list[date] = []
    last_question_on: date | None = None
    confirmed_on: date | None = None
    for _, _, _, entry in timeline:
        if isinstance(entry, Event):
            _apply_event(product, fold, entry, purchases)
            if entry.source == "question":
                last_question_on = entry.on
            # Any later event (a purchase restarts the rhythm; "sta finendo", "finito",
            # "da comprare" say otherwise) ends the confirmation (D15).
            confirmed_on = entry.on if entry.type in _CONFIRMING else None
        else:
            _apply_use(fold, entry, margin)

    reasons = list(
        dict.fromkeys(fold.reasons + _degradation_reasons(product, fold, purchases, today))
    )
    return PantryState(
        item_key=product.item_key,
        kind=product.kind,
        is_stock=product.is_stock,
        amount=fold.amount,
        confidence=_confidence_on(product, fold, purchases, today),
        status=_status(product, fold, today),
        reasons=tuple(reasons),
        stock_state=_stock_state(fold),
        answer=fold.answer,
        rhythm_due=is_rhythm_due(purchases, today),
        reference_amount=fold.reference,
        aligned_on=fold.aligned_on,
        last_purchase_on=max(purchases) if purchases else None,
        last_question_on=last_question_on,
        confirmed_on=confirmed_on,
        counted_confidence=_time_confidence(fold, purchases, today) if fold.counted() else None,
    )


# --- decisions for the list, the cards and the home -------------------------------------


def shown_estimate(amount: float, unit: str) -> DisplayQuantity:
    """What the UI shows of an estimate ("circa 130 g"): never more than ``amount``.

    The readable steps of ``app.domain.scaling`` rounded **down** (FIX-20: 136 g →
    130 g, 425 ml → 420 ml; the shopping list rounds its totals up instead). A positive
    estimate below the first step is not shown as 0, which would look finished without
    an answer (rule 10): it is the first step with ``below`` true ("meno di ½").
    """
    return round_quantity(amount, unit, Rounding.DOWN)


def is_counted_shortage(state: PantryState, need: float | None) -> bool:
    """D16 (a): the counted uses alone brought the estimate below ``need`` (or to zero).

    The amount is the alignment's quantity minus the exact doses of the done meals
    (``PantryState.counted_confidence`` is set) and that confidence is ``high`` or
    ``medium``; the product is needed (``need`` is ``None`` or positive) or is a stock.
    A doubt that can only lower the estimate (``LOWERING_DOUBTS``: shelf life, card
    ignored, expiry, purchase rhythm) keeps it out unless D17 (a) applies; a stock whose
    purchase rhythm is due always stays in "Controlla" until the next purchase (D15).
    Always false with ``COUNTED_SHORTAGE_RULE == "check"``.
    """
    if COUNTED_SHORTAGE_RULE != "buy" or state.amount is None:
        return False
    if state.is_stock and state.rhythm_due:
        return False  # D15: a stock whose rhythm is due stays in "Controlla" until bought
    if state.counted_confidence is None or state.counted_confidence == "low":
        return False
    doubt = state.rhythm_due or bool(LOWERING_DOUBTS & set(state.reasons))
    if doubt and SHORTAGE_WITH_LOWERING_DOUBT_RULE != "buy":
        return False
    if need is not None and need <= 0 and not state.is_stock:
        return False
    if state.amount <= 0:
        return True
    return need is not None and state.amount < need


def needs_check(state: PantryState, need: float | None) -> CheckDecision:
    """What the shopping list does with a product (rule 11, PIANO.md §4.6, §4.7).

    ``prudent_check`` (rule 11 to the letter), except that a counted shortage
    (``is_counted_shortage``, D16 (a)) is ``buy``: the app knows the planned meals used
    it, and unanswered it would be bought anyway (§4.7).
    """
    decision = prudent_check(state, need)
    if decision == "check" and is_counted_shortage(state, need):
        return "buy"
    return decision


def prudent_check(state: PantryState, need: float | None) -> CheckDecision:
    """Rule 11 to the letter, without D16 (also what the urgent questions ask about).

    ``need`` is the quantity needed until Sunday in the product's unit; ``None``
    means "needed without a quantity" (q.b., unconvertible line) and ``0`` "not
    needed by any meal" (stocks are still checked: rhythm, "sta finendo", finished).

    In doubt the more prudent answer wins: between ``none`` and ``check`` it is
    ``check``; ``buy`` only after an explicit answer (finished, to buy, running low).
    A never-seen product gives ``check``: D3 (``UNSEEN_RULE``) is applied by the list.

    A stock product is checked even when no meal needs it (FIX-6, §4.7 and rule 10):
    purchase rhythm due, an estimate low or at zero, an uncertain or never-aligned state,
    or a low confidence (time passing). A product that is not a stock and that no meal
    needs is never in the list.
    """
    needed = need is None or need > 0
    if not needed and not state.is_stock:
        return "none"
    if state.answer is not None or state.status == "finito":
        return "buy"
    if state.is_stock and state.stock_state != "ok":
        return "buy"
    if state.is_stock and state.rhythm_due:
        return "check"
    if state.status in ("sconosciuto", "incerto", "basso") or state.confidence == "low":
        return "check"
    if not needed:
        return "none"
    if state.amount is None:
        # Present with an unknown quantity: enough for a fresh product (rule 8) or for
        # a line without quantity; a quantity can't be promised.
        return "none" if state.kind == "fresh" or need is None else "check"
    if need is not None and state.amount < need:
        return "check"
    return "none"


def counts_as_to_buy(decision: CheckDecision) -> bool:
    """A ``check`` item without an answer is bought: in doubt, buy (PIANO.md §4.7)."""
    return decision != "none"


def is_in_doubt(state: PantryState) -> bool:
    """The state says "check it" by itself: ``low`` confidence, or a status ``incerto``,
    ``basso`` or ``sconosciuto`` (the page's "Da controllare", "Quasi finito", "Non so")."""
    return state.confidence == "low" or state.status in _DOUBTFUL_STATUSES


def attribute_change_doubt(
    before: PantryState, after: PantryState, need: float | None, on: date
) -> Event | None:
    """FIX-25: the doubt to keep when the product's sheet changes its attributes.

    "Fresco / lunga conservazione", "Scorta sì/no" and the expiry date are not answers:
    they say nothing about how much is left (§4.8, "nel dubbio stimare meno, mai di più").
    But the estimate reads them: a card ignored and the typical shelf life count only for
    a fresh product (rule 8), a fresh product bought without a quantity is "in casa" with
    ``high`` confidence while a long-life one is ``medium`` (rule 1), an expired product is
    ``low``, a stock with the purchase rhythm due is checked (§4.7). So a change could
    clear a doubt that only an answer or a new alignment may clear.

    ``before`` and ``after`` are the estimates of ``on`` with the old and the new
    attributes (same events and uses; ``need`` is the need until Sunday, ``0`` if no
    meal needs it). If ``after`` claims more than ``before`` (a higher confidence or
    amount, an amount that became unknown, no longer in doubt, out of the list), the
    answer is a ``fresh_uncertain`` event on ``on`` to store (source ``manual``, reason
    ``doubt_kept``): ``low`` confidence ("Da controllare", "incerto" if fresh) until the
    next alignment (a purchase, "ce l'ho", "Abbastanza", "finito", ...). Otherwise
    ``None``: the change only lowers (or keeps) the estimate, nothing to keep.
    """
    raised = (
        confidence_rank(after.confidence) > confidence_rank(before.confidence)
        or (is_in_doubt(before) and not is_in_doubt(after))
        or (before.amount is not None and (after.amount is None or after.amount > before.amount))
        or (
            counts_as_to_buy(needs_check(before, need))
            and not counts_as_to_buy(needs_check(after, need))
        )
    )
    return Event("fresh_uncertain", on, None, "manual") if raised else None


def shows_on_card(state: PantryState) -> bool:
    """A fresh product appears as a chip on the meal card (PIANO.md §4.9, rule 9).

    Fresh products without a quantity always; with a quantity only when the estimate
    is at most ``NEAR_ZERO_FRACTION`` of the amount fixed by the last alignment.
    Never once "finished".
    """
    if state.kind != "fresh" or state.status == "finito":
        return False
    if state.amount is None:
        return True
    reference = state.reference_amount
    return reference is None or state.amount <= NEAR_ZERO_FRACTION * reference


def rhythm_question_paused(state: PantryState, today: date) -> bool:
    """D15 (b): the rhythm question is paused after "Abbastanza" or "ce l'ho".

    For ``RHYTHM_QUESTION_PAUSE_DAYS`` days from the answer (the answer's day included,
    so with 7 it comes back on the 7th day after it) the home does not ask about a stock
    because its purchase rhythm is due. Only the question is paused: ``rhythm_due``, the
    confidence, the estimate and ``needs_check`` (so "Controlla prima di uscire") do not
    change, and a purchase restarts the rhythm as usual.
    """
    confirmed = state.confirmed_on
    if confirmed is None:
        return False
    return 0 <= (today - confirmed).days < RHYTHM_QUESTION_PAUSE_DAYS


def urgent_questions(
    states: Mapping[str, PantryState],
    needs_next_day: Mapping[str, float | None],
    stock: Mapping[str, PantryState],
    today: date,
) -> tuple[UrgentQuestion, ...]:
    """At most ``MAX_URGENT`` questions for the home (rule 12).

    First the products needed by today's or tomorrow's meals (``needs_next_day``:
    item → quantity, ``None`` = without a quantity) with an estimate short or not
    trusted (``prudent_check``: D16 moves a counted shortage to "da comprare" in the
    list, but the question before the meal stays, as rule 12 says); then the stock
    products whose purchase rhythm is due or whose estimate is ``basso``. Products
    already answered today (an event with source ``question``) and products with an
    explicit answer are skipped; each group is in ``item_key`` order. Ignoring the
    questions changes nothing.

    D15 (b): the rhythm question is not asked during the pause after "Abbastanza" or
    "ce l'ho" (``rhythm_question_paused``); the ``needed_soon`` questions and the
    ``estimate_zero`` one (it comes back only after a use brought the estimate to zero
    again: new information) are not paused.
    """

    def askable(state: PantryState) -> bool:
        return state.last_question_on != today and state.answer is None

    questions: list[UrgentQuestion] = []
    for key in sorted(needs_next_day):
        state = states.get(key)
        if state is None or not askable(state):
            continue
        if prudent_check(state, needs_next_day[key]) == "check":
            questions.append(UrgentQuestion(key, Reason.NEEDED_SOON))
    chosen = {question.item_key for question in questions}
    for key in sorted(stock):
        state = stock[key]
        if key in chosen or not state.is_stock or not askable(state):
            continue
        if state.stock_state != "ok":
            continue
        if state.rhythm_due and not rhythm_question_paused(state, today):
            questions.append(UrgentQuestion(key, Reason.RHYTHM_DUE))
        elif state.status == "basso":
            questions.append(UrgentQuestion(key, Reason.ESTIMATE_ZERO))
    return tuple(questions[:MAX_URGENT])
