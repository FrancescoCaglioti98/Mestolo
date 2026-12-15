"""Properties P1-P9 of the pantry estimate (PIANO.md §4.8: "in doubt, estimate less").

Random sequences of purchases, uses, answers and days. Deterministic (``derandomize``,
no example database) so every run and every worktree sees the same examples.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.catalog import UsualPackage
from app.domain.pantry import (
    MARGIN_MAX,
    MARGIN_MIN,
    Event,
    EventType,
    PantryState,
    Product,
    Use,
    calibrate,
    confidence_rank,
    estimate,
    shown_estimate,
)

PROPERTY_SETTINGS = settings(max_examples=300, derandomize=True, database=None, deadline=None)
START = date(2026, 11, 2)
EPSILON = 1e-6

ALIGNING: frozenset[str] = frozenset(
    {"purchase", "have", "enough", "manual_set", "to_buy", "finished", "fresh_finished"}
)
FINISHING: frozenset[str] = frozenset({"finished", "fresh_finished"})


@dataclass(frozen=True)
class Story:
    product: Product
    events: tuple[Event, ...]
    uses: tuple[Use, ...]
    last_day: date


# Quantities in grams (whole or tenths), as the list and the recipes produce them:
# Hypothesis' float edge cases (subnormals) would hide differences below EPSILON.
grams = st.integers(min_value=0, max_value=30000).map(lambda tenths: tenths / 10)
amounts = st.one_of(st.none(), grams)
positive_amounts = st.integers(min_value=10, max_value=30000).map(lambda tenths: tenths / 10)
# Doses of a meal: mostly smaller than a pack, so estimates stay above zero for a while.
doses = st.one_of(st.none(), st.integers(min_value=0, max_value=4000).map(lambda t: t / 10))

products = st.builds(
    Product,
    item_key=st.just("item"),
    kind=st.sampled_from(["fresh", "long_life"]),
    is_stock=st.booleans(),
    unit=st.just("g"),
    margin=st.integers(min_value=100, max_value=200).map(lambda percent: percent / 100),
    shelf_life_days=st.integers(min_value=1, max_value=30),
    usual_package=st.one_of(
        st.none(), st.builds(UsualPackage, amount=positive_amounts, unit=st.just("g"))
    ),
    expires_on=st.one_of(
        st.none(), st.integers(min_value=0, max_value=120).map(lambda d: START + timedelta(d))
    ),
)

event_types = st.sampled_from(
    [
        "purchase",
        "purchase",
        "have",
        "enough",
        "to_buy",
        "finished",
        "fresh_finished",
        "running_low",
        "manual_set",
        "fresh_uncertain",
    ]
)
sources = st.sampled_from(["list", "bulk", "barcode", "manual", "card", "check", "question"])

# One step: days that pass, then either an event or a use.
event_steps = st.tuples(st.just("event"), event_types, amounts, sources)
use_steps = st.tuples(st.just("use"), st.sampled_from(["plan", "cooking"]), doses, st.booleans())
steps = st.lists(
    st.tuples(st.integers(min_value=0, max_value=8), st.one_of(event_steps, use_steps, use_steps)),
    max_size=25,
)


@st.composite
def stories(draw: st.DrawFn, allow_finished: bool = True) -> Story:
    product = draw(products)
    on = START
    events: list[Event] = []
    if draw(st.booleans()):  # most real stories start with a purchase
        events.append(Event("purchase", on, draw(positive_amounts), "list"))
    uses: list[Use] = []
    for gap, step in draw(steps):
        on += timedelta(days=gap)
        if step[0] == "event":
            _, kind, amount, source = step
            if not allow_finished and kind in FINISHING:
                continue
            events.append(Event(kind, on, amount, source))  # type: ignore[arg-type]
        else:
            _, use_source, amount, to_taste = step
            uses.append(Use(on, amount, use_source, to_taste and amount is None))  # type: ignore[arg-type]
    return Story(product, tuple(events), tuple(uses), on)


def not_more(after: float | None, before: float | None) -> bool:
    """``after`` claims no more than ``before`` (an unknown amount claims nothing)."""
    if after is None:
        return True
    if before is None:
        return False
    return after <= before + EPSILON


def not_more_state(after: PantryState, before: PantryState) -> bool:
    return not_more(after.amount, before.amount) and confidence_rank(
        after.confidence
    ) <= confidence_rank(before.confidence)


def run(story: Story, today: date | None = None) -> PantryState:
    return estimate(story.product, story.events, story.uses, today or story.last_day)


# --- P1 -----------------------------------------------------------------------------------


aligning_types = st.sampled_from(sorted(ALIGNING))
tail_steps = st.lists(
    st.tuples(
        st.integers(min_value=0, max_value=5),
        st.one_of(
            st.tuples(st.just("use"), st.sampled_from(["plan", "cooking"]), doses, st.booleans()),
            st.tuples(st.just("event"), st.sampled_from(["running_low", "fresh_uncertain"])),
        ),
    ),
    max_size=15,
)


@PROPERTY_SETTINGS
@given(stories(), aligning_types, amounts, tail_steps, st.integers(min_value=0, max_value=60))
def test_p1_estimate_never_exceeds_alignment_minus_exact_doses(
    story: Story,
    kind: str,
    amount: float | None,
    tail: list[tuple[int, tuple[object, ...]]],
    later: int,
) -> None:
    aligned_on = story.last_day + timedelta(days=1)
    alignment = Event(kind, aligned_on, amount, "check")  # type: ignore[arg-type]
    events = [*story.events, alignment]
    at_alignment = estimate(story.product, events, story.uses, aligned_on)

    uses = list(story.uses)
    on = aligned_on
    for gap, step in tail:
        on += timedelta(days=gap)
        if step[0] == "use":
            _, source, dose, to_taste = step
            uses.append(Use(on, dose, source, bool(to_taste) and dose is None))  # type: ignore[arg-type]
        else:
            events.append(Event(step[1], on))  # type: ignore[arg-type]
    final = estimate(story.product, events, uses, on + timedelta(days=later))

    if at_alignment.amount is None:
        return  # quantity unknown since the alignment: nothing is claimed
    exact = sum(use.amount or 0 for use in uses[len(story.uses) :])
    assert final.amount is not None
    assert final.amount <= max(0.0, at_alignment.amount - exact) + EPSILON


# --- P2 -----------------------------------------------------------------------------------


@PROPERTY_SETTINGS
@given(stories(), st.integers(min_value=1, max_value=90))
def test_p2_time_passing_never_raises_estimate_or_confidence(story: Story, later: int) -> None:
    assert not_more_state(run(story, story.last_day + timedelta(days=later)), run(story))


@PROPERTY_SETTINGS
@given(stories(), st.data())
def test_p2_unknown_use_never_raises_estimate_or_confidence(
    story: Story, data: st.DataObject
) -> None:
    offset = data.draw(st.integers(min_value=0, max_value=(story.last_day - START).days))
    extra = Use(START + timedelta(days=offset), None, "plan")
    more = replace(story, uses=(*story.uses, extra))
    assert not_more_state(run(more), run(story))


@PROPERTY_SETTINGS
@given(stories(), st.data())
def test_p2_ignored_card_never_raises_estimate_or_confidence(
    story: Story, data: st.DataObject
) -> None:
    position = data.draw(st.integers(min_value=0, max_value=len(story.events)))
    on = story.events[position - 1].on if position > 0 else START
    ignored = Event("fresh_uncertain", on, None, "card")
    more = replace(story, events=(*story.events[:position], ignored, *story.events[position:]))
    assert not_more_state(run(more), run(story))


@PROPERTY_SETTINGS
@given(stories(), st.data(), positive_amounts)
def test_p2_off_plan_use_never_raises_estimate_or_confidence(
    story: Story, data: st.DataObject, amount: float
) -> None:
    offset = data.draw(st.integers(min_value=0, max_value=(story.last_day - START).days))
    extra = Use(START + timedelta(days=offset), amount, "cooking")
    more = replace(story, uses=(*story.uses, extra))
    assert not_more_state(run(more), run(story))


# --- P3 and P8 --------------------------------------------------------------------------


@PROPERTY_SETTINGS
@given(stories(), st.data(), positive_amounts)
def test_p3_more_done_meals_never_raise_the_estimate(
    story: Story, data: st.DataObject, amount: float
) -> None:
    offset = data.draw(st.integers(min_value=0, max_value=(story.last_day - START).days))
    more = replace(story, uses=(*story.uses, Use(START + timedelta(days=offset), amount, "plan")))
    assert not_more(run(more).amount, run(story).amount)


@PROPERTY_SETTINGS
@given(stories(), st.data())
def test_p8_skipping_a_done_meal_never_lowers_the_estimate(
    story: Story, data: st.DataObject
) -> None:
    if not story.uses:
        return
    index = data.draw(st.integers(min_value=0, max_value=len(story.uses) - 1))
    skipped = replace(story, uses=story.uses[:index] + story.uses[index + 1 :])
    assert not_more(run(story).amount, run(skipped).amount)


# --- P4 -----------------------------------------------------------------------------------


@PROPERTY_SETTINGS
@given(stories(allow_finished=False), st.integers(min_value=0, max_value=120))
def test_p4_never_finished_without_a_finished_answer(story: Story, later: int) -> None:
    state = run(story, story.last_day + timedelta(days=later))
    assert state.status != "finito"
    assert state.stock_state != "finished"


# --- P5 -----------------------------------------------------------------------------------


@PROPERTY_SETTINGS
@given(stories(), st.integers(min_value=1, max_value=20), positive_amounts, sources)
def test_p5_purchase_sets_the_amount_bought_plus_at_most_the_previous_estimate(
    story: Story, gap: int, amount: float, source: str
) -> None:
    purchase_day = story.last_day + timedelta(days=gap)
    before = run(story, purchase_day)
    purchase: EventType = "purchase"
    bought = replace(story, events=(*story.events, Event(purchase, purchase_day, amount, source)))  # type: ignore[arg-type]
    after = run(bought, purchase_day)
    assert after.amount is not None
    previous = before.amount or 0.0
    assert amount - EPSILON <= after.amount <= amount + previous + EPSILON
    if before.confidence != "high":
        assert after.amount == amount


# --- P6 -----------------------------------------------------------------------------------


answers = st.sampled_from(
    ["have", "enough", "to_buy", "finished", "fresh_finished", "running_low", "manual_set"]
)


@PROPERTY_SETTINGS
@given(
    st.floats(min_value=0, max_value=10, allow_nan=False),
    st.lists(st.tuples(amounts, answers, amounts), max_size=40),
)
def test_p6_margin_always_within_bounds(
    margin: float, answers_given: list[tuple[float | None, str, float | None]]
) -> None:
    current = calibrate(margin, None, "have")
    assert MARGIN_MIN <= current <= MARGIN_MAX
    for estimate_before, answer, need in answers_given:
        current = calibrate(current, estimate_before, answer, need)  # type: ignore[arg-type]
        assert MARGIN_MIN <= current <= MARGIN_MAX


# --- P7 -----------------------------------------------------------------------------------


@PROPERTY_SETTINGS
@given(stories(), st.integers(min_value=0, max_value=120), st.integers(min_value=0, max_value=120))
def test_p7_confidence_never_rises_with_the_days_alone(
    story: Story, first: int, second: int
) -> None:
    earlier, later = sorted((first, second))
    at_earlier = run(story, story.last_day + timedelta(days=earlier))
    at_later = run(story, story.last_day + timedelta(days=later))
    assert confidence_rank(at_later.confidence) <= confidence_rank(at_earlier.confidence)


# --- P9 (FIX-20) ----------------------------------------------------------------------------


def shown_in_unit(amount: float, unit: str) -> tuple[float, bool]:
    """What the UI shows of ``amount``, back in ``unit`` (kg/l → g/ml), and "less than"."""
    shown = shown_estimate(amount, unit)
    return shown.amount * (1000 if shown.unit in {"kg", "l"} else 1), shown.below


def assert_never_more_than(amount: float, unit: str) -> None:
    shown, below = shown_in_unit(amount, unit)
    if below:  # "meno di ½": the estimate is positive and less than what is written
        assert 0 < amount < shown
    else:
        assert shown <= amount + EPSILON
        assert shown > 0 or amount <= EPSILON  # never 0 for a positive estimate


@PROPERTY_SETTINGS
@given(stories(), st.integers(min_value=0, max_value=60))
def test_p9_the_shown_estimate_is_never_more_than_the_estimate(story: Story, later: int) -> None:
    state = run(story, story.last_day + timedelta(days=later))
    if state.amount is not None:
        assert_never_more_than(state.amount, story.product.unit)


@PROPERTY_SETTINGS
@given(
    st.floats(min_value=0, max_value=100_000, allow_nan=False, allow_subnormal=False),
    st.sampled_from(["g", "ml", "piece"]),
)
def test_p9_any_estimate_in_any_pantry_unit_is_shown_rounded_down(amount: float, unit: str) -> None:
    assert_never_more_than(amount, unit)
