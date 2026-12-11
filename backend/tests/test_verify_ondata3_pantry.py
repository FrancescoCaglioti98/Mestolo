"""Adversarial tests of the wave-3 verifier on the pantry estimate (CLAUDE.md, "Verifica di
fine ondata", point 7; PIANO.md §4.8 and §1: "in doubt the estimate is lower, never
higher"; a product never becomes "finished" without an explicit answer).

Each test tries to make the estimate claim more than is safe, or to reach "finished" /
"to buy" without an explicit answer. The tests marked ``xfail(strict=True)`` reproduce
problems reported in the wave-3 verdict: they fail today; once the problem is fixed they
pass, ``strict`` turns that into a failure and the marker must be removed.
"""

from datetime import date, timedelta
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain import pantry
from app.domain.catalog import UsualPackage
from app.domain.pantry import INITIAL_MARGIN, Event, Product, Use, estimate, needs_check

MONDAY = date(2026, 12, 14)
EPSILON = 1e-6
SETTINGS = settings(max_examples=300, derandomize=True, database=None, deadline=None)


def day(offset: int) -> date:
    return MONDAY + timedelta(days=offset)


def stock(item_key: str, unit: str, package: float) -> Product:
    return Product(
        item_key=item_key,
        kind="long_life",
        is_stock=True,
        unit=unit,  # type: ignore[arg-type]
        margin=INITIAL_MARGIN,
        shelf_life_days=365,
        usual_package=UsualPackage(package, unit),
    )


# --- 1. never "to buy" / "finished" without an explicit answer ------------------------------

# Events that are NOT an explicit "finished / to buy / running low" answer.
QUIET_EVENTS = ["purchase", "purchase", "have", "enough", "manual_set", "fresh_uncertain"]
quiet_products = st.builds(
    Product,
    item_key=st.just("item"),
    kind=st.sampled_from(["fresh", "long_life"]),
    is_stock=st.booleans(),
    unit=st.just("g"),
    margin=st.integers(min_value=100, max_value=200).map(lambda p: p / 100),
    shelf_life_days=st.integers(min_value=1, max_value=30),
    usual_package=st.one_of(
        st.none(), st.builds(UsualPackage, amount=st.integers(1, 3000), unit=st.just("g"))
    ),
    expires_on=st.one_of(st.none(), st.integers(0, 90).map(day)),
)
amounts = st.one_of(st.none(), st.integers(0, 3000).map(float))
quiet_steps = st.lists(
    st.tuples(
        st.integers(0, 10),
        st.one_of(
            st.tuples(st.just("event"), st.sampled_from(QUIET_EVENTS), amounts),
            # Uses that empty the product: big doses, unknown and "q.b." uses.
            st.tuples(st.just("use"), amounts, st.booleans()),
        ),
    ),
    max_size=25,
)


@SETTINGS
@given(
    quiet_products,
    quiet_steps,
    st.integers(0, 120),
    st.one_of(st.none(), st.integers(0, 5000).map(float)),
)
def test_no_sequence_without_an_explicit_answer_leads_to_finished_or_to_buy(
    product: Product,
    steps: list[tuple[int, tuple[object, ...]]],
    later: int,
    need: float | None,
) -> None:
    """Rules 10 and 11: emptied by uses, expired, stale, card ignored, rhythm due… the
    product can go to "Controlla" but never becomes ``finito`` nor goes straight to
    "da comprare" (``buy``): only an explicit answer can do that."""
    on = day(0)
    events: list[Event] = []
    uses: list[Use] = []
    for gap, step in steps:
        on += timedelta(days=gap)
        if step[0] == "event":
            events.append(Event(step[1], on, step[2], "list"))  # type: ignore[arg-type]
        else:
            amount, to_taste = step[1], step[2]
            uses.append(Use(on, amount, "plan", bool(to_taste) and amount is None))  # type: ignore[arg-type]
    state = estimate(product, events, uses, on + timedelta(days=later))
    assert state.status != "finito"
    assert state.stock_state == "ok"
    assert state.answer is None
    assert needs_check(state, need) != "buy"


# --- 2. a rotten fresh product is never carried into a new purchase -------------------------


def test_fresh_past_its_shelf_life_or_with_an_ignored_card_is_not_carried_over() -> None:
    """Rule 1 carries the previous estimate only with ``high`` confidence: 600 g of
    zucchini bought 7 days ago (shelf life 5) or whose card was ignored are not 600 g
    more in the house after a new purchase."""
    zucchini = Product("zucchini", "fresh", False, "g", INITIAL_MARGIN, 5)
    old = estimate(
        zucchini, [Event("purchase", day(0), 600), Event("purchase", day(7), 600)], [], day(7)
    )
    assert old.amount == pytest.approx(600)

    ignored = estimate(
        zucchini,
        [
            Event("purchase", day(0), 600),
            Event("fresh_uncertain", day(2), source="card"),
            Event("purchase", day(3), 600),
        ],
        [],
        day(3),
    )
    assert ignored.amount == pytest.approx(600)


# --- 3. D9: a "q.b." use must not make the estimate higher than option (a) -----------------


@pytest.mark.xfail(
    strict=True,
    reason="wave-3 verdict: with D9 (b) a 'q.b.' use keeps the confidence high, so the next "
    "purchase carries the whole previous amount although an unknown quantity was used",
)
def test_to_taste_uses_never_make_the_estimate_higher_than_option_a() -> None:
    """D9 (PIANO.md §0) says option (b) "non alza mai la stima". Salt: 1 kg bought, two
    dinners with "sale q.b.", 1 kg bought again. Under (a) the estimate is 1 kg (the
    unknown uses lower the confidence, nothing is carried); under (b) it must not be more:
    the q.b. uses consumed an unknown quantity of the first kilo."""
    salt = stock("salt", "g", 1000)
    events = [Event("purchase", day(0), 1000, "list"), Event("purchase", day(5), 1000, "list")]
    uses = [Use(day(1), None, "plan", True), Use(day(2), None, "plan", True)]

    with patch.object(pantry, "TO_TASTE_USE_LOWERS_CONFIDENCE", True):
        option_a = estimate(salt, events, uses, day(6))
    option_b = estimate(salt, events, uses, day(6))

    assert option_a.amount == pytest.approx(1000)
    assert option_a.amount is not None and option_b.amount is not None
    assert option_b.amount <= option_a.amount + EPSILON


# --- 4. "sta finendo" gives an upper bound, not a quantity to carry -------------------------


@pytest.mark.xfail(
    strict=True,
    reason="wave-3 verdict: after 'running_low' the cap (LOW_FRACTION x usual_package, an "
    "upper bound) is carried into the next purchase with high confidence",
)
def test_running_low_then_purchase_does_not_carry_the_upper_bound() -> None:
    """Rule 5 caps the estimate at ``LOW_FRACTION * usual_package`` after "Sta finendo":
    the code itself calls it "an upper bound, not a quantity". The usual flow is "Sta
    finendo" on Thursday, a new bottle of oil on Friday: the estimate must not claim
    the bottle plus the whole cap (1 l + 200 ml) as if the remainder were known."""
    oil = stock("olive_oil", "ml", 1000)
    state = estimate(
        oil,
        [
            Event("purchase", day(0), 1000, "list"),
            Event("running_low", day(3), source="question"),
            Event("purchase", day(4), 1000, "list"),
        ],
        [],
        day(4),
    )
    assert state.amount == pytest.approx(1000)
