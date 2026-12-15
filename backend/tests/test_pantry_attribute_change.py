"""FIX-25: a change of the product's attributes is not an answer (PIANO.md §4.8).

"Fresco / lunga conservazione", "Scorta sì/no" and the expiry date are changed from the
product's sheet. They say nothing about how much is left, so a doubt the product had
(a card ignored, the typical shelf life passed, an expiry passed, a purchase rhythm due)
stays until an answer or a new alignment: ``attribute_change_doubt`` returns the
``fresh_uncertain`` event the service stores with the change.

The scenarios replay what the service does: the estimate before the change (with the
synthetic events of the ignored cards, which only a fresh product gets) and after it
(without them, the worst case), then the stored event.
"""

from dataclasses import replace
from datetime import date, timedelta

from hypothesis import given
from hypothesis import strategies as st

from app.domain.catalog import UsualPackage
from app.domain.pantry import (
    Event,
    PantryState,
    Product,
    Reason,
    Use,
    attribute_change_doubt,
    confidence_rank,
    counts_as_to_buy,
    estimate,
    needs_check,
)
from tests.test_pantry_properties import (
    EPSILON,
    PROPERTY_SETTINGS,
    START,
    Story,
    doses,
    stories,
)

MON = date(2028, 12, 11)


def day(n: int) -> date:
    return MON + timedelta(days=n)


GARLIC = Product("garlic", "fresh", False, "piece", 1.15, 60)
CARD = Event("fresh_uncertain", day(2), None, "card")


def with_cards(product: Product, events: list[Event], cards: tuple[Event, ...]) -> list[Event]:
    """``events`` with the ignored cards' ones, which only a fresh product gets (first on
    their day, as ``app.domain.cards.merge_events`` puts them)."""
    extra = cards if product.kind == "fresh" else ()
    return sorted([*extra, *events], key=lambda e: e.on)


def change(
    old: Product,
    new: Product,
    events: list[Event],
    uses: list[Use],
    on: date,
    need: float | None = 0.0,
    card_events: tuple[Event, ...] = (),
) -> tuple[PantryState, list[Event]]:
    """The state before the change and the stored events after it (with the kept doubt,
    if any). ``card_events``: the synthetic events of the ignored cards."""
    before = estimate(old, with_cards(old, events, card_events), uses, on)
    after = estimate(new, with_cards(new, events, card_events), uses, on)
    kept = attribute_change_doubt(before, after, need, on)
    stored = [*events, kept] if kept is not None else list(events)
    return before, stored


# --- the garlic of the final test, and the other doubts ---------------------------------


def test_garlic_with_an_ignored_card_stays_to_check_after_becoming_long_life() -> None:
    """The collaudo's case: garlic bought without a quantity, the card of the meal that
    used it ignored ("incerto", ``low``); "Lunga conservazione" must not make it "C'è"."""
    bought = [Event("purchase", MON, None, "list")]
    uses = [Use(MON, 2.0)]
    long_life = replace(GARLIC, kind="long_life")
    before, events = change(GARLIC, long_life, bought, uses, day(3), card_events=(CARD,))
    assert (before.status, before.confidence) == ("incerto", "low")

    for today in (day(3), day(4), day(10)):
        state = estimate(long_life, events, uses, today)
        assert state.confidence == "low", today  # the page's "Da controllare"
        assert Reason.DOUBT_KEPT in state.reasons
        assert needs_check(state, 2.0) == "check"
    # Back to fresh: still "incerto" (and the card's event is back too).
    back = estimate(GARLIC, with_cards(GARLIC, events, (CARD,)), uses, day(4))
    assert (back.status, back.confidence) == ("incerto", "low")
    # A purchase (an alignment) is what clears the doubt.
    bought_again = [*events, Event("purchase", day(5), None, "list")]
    after_purchase = estimate(long_life, bought_again, uses, day(5))
    assert after_purchase.confidence == "medium" and Reason.DOUBT_KEPT not in after_purchase.reasons


def test_fresh_past_its_shelf_life_stays_in_doubt_after_becoming_long_life() -> None:
    zucchini = Product("zucchini", "fresh", False, "g", 1.15, 7, None)
    bought = [Event("purchase", MON, 600.0, "list")]
    long_life = replace(zucchini, kind="long_life")
    before, events = change(zucchini, long_life, bought, [], day(8), need=300.0)
    assert before.status == "incerto" and Reason.SHELF_LIFE_PASSED in before.reasons
    state = estimate(long_life, events, [], day(9))
    assert state.confidence == "low" and needs_check(state, 300.0) == "check"
    # "ce l'ho" clears it.
    have = estimate(long_life, [*events, Event("have", day(9), 300.0, "check")], [], day(9))
    assert have.confidence == "medium" and needs_check(have, 300.0) == "none"


def test_long_life_bought_without_quantity_does_not_gain_confidence_as_fresh() -> None:
    """Rule 1: a long-life purchase without a quantity is ``medium`` (and the usual pack),
    a fresh one ``high`` and "in casa": turning it fresh is not an answer."""
    cream = Product("cream", "long_life", False, "ml", 1.15, 30, UsualPackage(200, "ml"))
    bought = [Event("purchase", MON, None, "list")]
    fresh = replace(cream, kind="fresh")
    before, events = change(cream, fresh, bought, [], day(1), need=400.0)
    assert (before.amount, before.confidence) == (200, "medium")
    assert needs_check(before, 400.0) == "check"
    state = estimate(fresh, events, [], day(1))
    assert confidence_rank(state.confidence) <= confidence_rank(before.confidence)
    assert needs_check(state, 400.0) == "check"


def test_removing_the_expiry_of_an_expired_product_keeps_it_to_check() -> None:
    mozzarella = Product("mozzarella", "fresh", False, "g", 1.15, 5, None, day(2))
    bought = [Event("purchase", MON, 250.0, "list")]
    no_expiry = replace(mozzarella, expires_on=None)
    before, events = change(mozzarella, no_expiry, bought, [], day(3), need=125.0)
    assert before.confidence == "low" and Reason.EXPIRED in before.reasons
    state = estimate(no_expiry, events, [], day(3))
    assert (state.status, state.confidence) == ("incerto", "low")


def test_a_stock_with_the_rhythm_due_stays_to_check_when_it_is_no_longer_a_stock() -> None:
    coffee = Product("coffee", "long_life", True, "g", 1.15, 365, UsualPackage(250, "g"))
    bought = [Event("purchase", day(n), 250.0, "list") for n in (0, 7, 14)]
    plain = replace(coffee, is_stock=False)
    before, events = change(coffee, plain, bought, [], day(21), need=10.0)
    assert before.rhythm_due and needs_check(before, 10.0) == "check"
    assert needs_check(estimate(plain, events, [], day(21)), 10.0) == "check"


def test_a_change_without_a_doubt_stores_nothing() -> None:
    """Garlic "in casa" (no card ignored yet) can become long-life with no event: the
    change only lowers the confidence (``high`` → ``medium``) and nothing is in doubt."""
    bought = [Event("purchase", MON, None, "list")]
    _, events = change(GARLIC, replace(GARLIC, kind="long_life"), bought, [], day(1))
    assert events == bought
    rice = Product("rice", "long_life", False, "g", 1.15, 365)
    rice_bought = [Event("purchase", MON, 1000.0, "list")]
    for new in (replace(rice, is_stock=True), replace(rice, expires_on=day(30))):
        _, events = change(rice, new, rice_bought, [Use(day(1), 80.0)], day(2), need=160.0)
        assert events == rice_bought


# --- property: no attribute change raises anything without an answer --------------------


def claims_more(after: PantryState, before: PantryState) -> list[str]:
    problems: list[str] = []
    if confidence_rank(after.confidence) > confidence_rank(before.confidence):
        problems.append("confidence")
    if (
        before.amount is not None
        and after.confidence != "low"
        and (after.amount is None or after.amount > before.amount + EPSILON)
    ):
        problems.append("amount")
    in_doubt_before = before.confidence == "low" or before.status in ("incerto", "basso")
    in_doubt_after = after.confidence == "low" or after.status in ("incerto", "basso")
    if in_doubt_before and not in_doubt_after:
        problems.append("doubt cleared")
    return problems


attributes = st.tuples(
    st.sampled_from(["fresh", "long_life"]),
    st.booleans(),
    st.one_of(st.none(), st.integers(min_value=0, max_value=120)),
)
later_uses = st.lists(st.tuples(st.integers(min_value=0, max_value=10), doses), max_size=6)


@PROPERTY_SETTINGS
@given(
    stories(),
    attributes,
    st.one_of(st.none(), st.just(0.0), st.integers(1, 5000).map(float)),
    st.booleans(),
    later_uses,
)
def test_no_attribute_change_raises_the_estimate_or_clears_a_doubt_without_an_answer(
    story: Story,
    new_attributes: tuple[str, bool, int | None],
    need: float | None,
    card_ignored: bool,
    tail: list[tuple[int, float | None]],
) -> None:
    kind, is_stock, expiry = new_attributes
    new = replace(
        story.product,
        kind=kind,  # type: ignore[arg-type]
        is_stock=is_stock,
        expires_on=None if expiry is None else START + timedelta(days=expiry),
    )
    on = story.last_day
    cards = (Event("fresh_uncertain", on, None, "card"),) if card_ignored else ()
    events, uses = list(story.events), list(story.uses)
    before, stored = change(story.product, new, events, uses, on, need, cards)

    # On the day of the change.
    after = estimate(new, with_cards(new, stored, cards), uses, on)
    assert not claims_more(after, before), (claims_more(after, before), before, after)
    if (need is None or need > 0) and counts_as_to_buy(needs_check(before, need)):
        assert counts_as_to_buy(needs_check(after, need)), (before, after)

    # Later, with more meals and no answer: a doubt of that day is still there.
    later_day = on
    for gap, dose in tail:
        later_day += timedelta(days=gap)
        uses.append(Use(later_day, dose))
    later = estimate(new, with_cards(new, stored, cards), uses, later_day)
    if before.confidence == "low" or before.status == "incerto":
        assert later.confidence == "low" or later.status in ("incerto", "basso"), (
            before,
            later,
        )
