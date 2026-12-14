"""Meal cards (PIANO.md §4.9, §4.8 rule 8, T50): pure rules of ``app.domain.cards``.

Which meals have a card, when it expires (2 days after the meal), the fresh chips, and
the ignored card: its fresh products become "incerto", never "finito", never estimated
higher (P2), and a later alignment wins.
"""

import datetime as dt

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.cards import (
    CARD_DAYS,
    CardMeal,
    card_chip,
    card_ends_on,
    finished_on_card,
    has_card,
    ignored_card_events,
    ignored_on,
    is_open,
    last_finished,
    merge_events,
    rating_counts,
)
from app.domain.pantry import (
    Event,
    EventType,
    Product,
    Use,
    confidence_rank,
    estimate,
)
from app.domain.recipes import MealRecord

MON = dt.date(2027, 11, 1)


def day(n: int) -> dt.date:
    return MON + dt.timedelta(days=n)


def meal(n: int = 0, **extra: object) -> CardMeal:
    fields: dict[str, object] = {
        "slot_id": 1,
        "on": day(n),
        "kind": "recipe",
        "skipped": False,
        "cooked": False,
    }
    fields.update(extra)
    return CardMeal(**fields)  # type: ignore[arg-type]


BASIL = Product("basil", "fresh", False, "g", 1.15, shelf_life_days=5)
RICOTTA = Product("ricotta", "fresh", False, "g", 1.15, shelf_life_days=5)
RICE = Product("rice", "long_life", False, "g", 1.15, shelf_life_days=365)
PRODUCTS = {p.item_key: p for p in (BASIL, RICOTTA, RICE)}


# --- which meals have a card, and for how long ---------------------------------------


def test_a_card_disappears_two_days_after_the_meal() -> None:
    assert CARD_DAYS == 2
    dinner = meal(0)
    assert card_ends_on(dinner) == day(2)
    # Monday's dinner: no card on Monday (not done yet), open on Tuesday, gone on Wednesday.
    assert [is_open(dinner, day(n)) for n in range(4)] == [False, True, False, False]
    # It is still a card (with a verdict it would just be closed): only the window ends.
    assert has_card(dinner, day(3))


def test_a_meal_cooked_today_has_its_card_today_and_tomorrow() -> None:
    cooked = meal(0, cooked=True)
    assert [is_open(cooked, day(n)) for n in range(3)] == [True, True, False]


def test_skipped_leftover_free_out_and_future_meals_have_no_card() -> None:
    for other in (
        meal(0, skipped=True),
        meal(0, kind="leftover"),
        meal(0, kind="free"),
        meal(0, kind="out"),
        meal(0, kind="empty"),
    ):
        assert not has_card(other, day(1))
        assert not is_open(other, day(1))
        assert ignored_on(other, day(5)) is None
    assert not has_card(meal(3), day(1))


def test_a_closed_card_is_not_open_from_the_day_it_was_closed() -> None:
    closed = meal(0, dismissed_on=day(1))
    assert not is_open(closed, day(1))
    # A closing day after "today" (a client clock behind) does not hide it yet.
    assert is_open(meal(0, dismissed_on=day(5)), day(1))


def test_ignored_on_is_the_expiry_day_for_a_card_without_answer() -> None:
    dinner = meal(0)
    assert ignored_on(dinner, day(1)) is None  # still open
    assert ignored_on(dinner, day(2)) == day(2)
    assert ignored_on(dinner, day(30)) == day(2)


def test_a_card_with_a_verdict_is_never_ignored() -> None:
    assert ignored_on(meal(0, answered=True), day(9)) is None
    assert ignored_on(meal(0, answered=True, dismissed_on=day(1)), day(9)) is None


def test_a_card_closed_without_verdict_is_ignored_from_the_closing_day() -> None:
    assert ignored_on(meal(0, dismissed_on=day(1)), day(1)) == day(1)
    # Closed on the day of a cooked meal: counted from the day after (the chips the
    # card showed once the meal was done), never later than the expiry.
    assert ignored_on(meal(0, cooked=True, dismissed_on=day(0)), day(0)) is None
    assert ignored_on(meal(0, cooked=True, dismissed_on=day(0)), day(1)) == day(1)
    assert ignored_on(meal(0, dismissed_on=day(7)), day(9)) == day(2)


# --- chips ---------------------------------------------------------------------------


def test_chips_are_fresh_products_without_quantity_or_near_zero_and_known() -> None:
    bought = [Event("purchase", day(0))]
    assert card_chip(estimate(BASIL, bought, [Use(day(0), None, to_taste=True)], day(1)))
    # 250 g bought, 200 g used: 20 g left ≤ 25 % → chip; 100 g used: 135 g left → no chip.
    grams = [Event("purchase", day(0), 250.0)]
    assert card_chip(estimate(RICOTTA, grams, [Use(day(0), 200.0)], day(1)))
    assert not card_chip(estimate(RICOTTA, grams, [Use(day(0), 100.0)], day(1)))
    # Never seen (no alignment), long-life, or already finished: no chip.
    assert not card_chip(estimate(BASIL, [], [Use(day(0), None)], day(1)))
    assert not card_chip(estimate(RICE, [Event("purchase", day(0), 50.0)], [], day(1)))
    finished = [*bought, Event("fresh_finished", day(1), source="card")]
    assert not card_chip(estimate(BASIL, finished, [], day(1)))


def test_a_chip_is_finished_only_by_a_card_tap_from_the_day_of_the_meal() -> None:
    tap = Event("fresh_finished", day(1), source="card")
    events = [Event("purchase", day(0)), tap]
    state = estimate(BASIL, events, [], day(1))
    assert last_finished(events) == tap
    assert finished_on_card(state, tap, day(0))
    # A tap from an older card (before this meal) or from the pantry page is not this
    # card's: nothing to show as selected or to undo here.
    assert not finished_on_card(state, tap, day(2))
    page = Event("finished", day(1), source="manual")
    assert not finished_on_card(estimate(BASIL, [events[0], page], [], day(1)), page, day(0))
    # Bought again after the tap: not finished any more.
    again = [*events, Event("purchase", day(1))]
    assert not finished_on_card(estimate(BASIL, again, [], day(1)), tap, day(0))
    assert last_finished([Event("purchase", day(0))]) is None


# --- the ignored card ---------------------------------------------------------------


def _scenario(
    cards: list[CardMeal],
    events: dict[str, list[Event]],
    uses: dict[str, list[Use]],
    today: dt.date,
) -> dict[str, tuple[Event, ...]]:
    return ignored_card_events(
        cards, {1: ("basil", "ricotta", "rice")}, PRODUCTS, events, uses, today
    )


BASIL_BOUGHT = {"basil": [Event("purchase", day(0))]}
BASIL_USED = {"basil": [Use(day(0), None, to_taste=True)]}


def test_ignored_card_makes_its_fresh_chips_uncertain_never_finished() -> None:
    synthetic = _scenario([meal(0)], BASIL_BOUGHT, BASIL_USED, day(2))
    assert synthetic == {"basil": (Event("fresh_uncertain", day(2), source="card"),)}
    events = merge_events(BASIL_BOUGHT, synthetic)
    before = estimate(BASIL, BASIL_BOUGHT["basil"], BASIL_USED["basil"], day(2))
    after = estimate(BASIL, events["basil"], BASIL_USED["basil"], day(2))
    assert (before.status, before.confidence) == ("in_casa", "high")
    assert (after.status, after.confidence) == ("incerto", "low")
    assert "card_ignored" in after.reasons and after.answer is None


def test_ignored_card_writes_nothing_while_open_or_answered() -> None:
    assert _scenario([meal(0)], BASIL_BOUGHT, BASIL_USED, day(1)) == {}
    assert _scenario([meal(0, answered=True)], BASIL_BOUGHT, BASIL_USED, day(5)) == {}
    assert _scenario([meal(0, skipped=True)], BASIL_BOUGHT, BASIL_USED, day(5)) == {}


def test_ignored_card_leaves_products_it_did_not_show() -> None:
    events = {
        "ricotta": [Event("purchase", day(0), 500.0)],
        "rice": [Event("purchase", day(0), 1000.0)],
    }
    # 100 g of 500 g used: not near zero, no chip; rice is long-life; basil never seen.
    uses = {"ricotta": [Use(day(0), 100.0)], "rice": [Use(day(0), 200.0)], **BASIL_USED}
    assert _scenario([meal(0)], events, uses, day(4)) == {}


def test_a_purchase_after_the_card_wins_over_the_ignored_card() -> None:
    events = {"basil": [Event("purchase", day(0)), Event("purchase", day(2))]}
    # Bought again on the day the card expires (or later): the card changes nothing.
    assert _scenario([meal(0)], events, BASIL_USED, day(3)) == {}
    # Bought the day before it expires: the card still makes it uncertain.
    events = {"basil": [Event("purchase", day(0)), Event("purchase", day(1))]}
    assert _scenario([meal(0)], events, BASIL_USED, day(3))["basil"][0].on == day(2)


def test_merge_puts_the_ignored_card_before_the_events_of_the_same_day() -> None:
    real = {"basil": [Event("purchase", day(0)), Event("purchase", day(2))]}
    synthetic = {"basil": (Event("fresh_uncertain", day(2), source="card"),)}
    merged = merge_events(real, synthetic)["basil"]
    assert [e.type for e in merged] == ["purchase", "fresh_uncertain", "purchase"]
    assert estimate(BASIL, merged, [], day(3)).status == "in_casa"
    assert merge_events(real, {}) == real


# Random timelines of one fresh product: purchases (with or without quantity), answers
# and uses, and one card of a meal on a random day, ignored or closed at any time.
_EVENT_TYPES: st.SearchStrategy[EventType] = st.sampled_from(
    ["purchase", "have", "manual_set", "running_low", "to_buy"]
)


@st.composite
def _timelines(draw: st.DrawFn) -> tuple[list[Event], list[Use], CardMeal, dt.date]:
    events = sorted(
        (
            Event(
                draw(_EVENT_TYPES),
                day(draw(st.integers(0, 12))),
                draw(st.one_of(st.none(), st.floats(1, 1000))),
            )
            for _ in range(draw(st.integers(0, 4)))
        ),
        key=lambda e: e.on,
    )
    uses = [
        Use(day(draw(st.integers(0, 12))), draw(st.one_of(st.none(), st.floats(0, 500))))
        for _ in range(draw(st.integers(0, 4)))
    ]
    card = meal(
        draw(st.integers(0, 10)),
        cooked=draw(st.booleans()),
        dismissed_on=draw(st.one_of(st.none(), st.builds(day, st.integers(0, 12)))),
    )
    return events, uses, card, day(draw(st.integers(0, 14)))


@settings(max_examples=300, deadline=None)
@given(_timelines())
def test_property_an_ignored_card_never_raises_the_estimate_nor_finishes(
    timeline: tuple[list[Event], list[Use], CardMeal, dt.date],
) -> None:
    events, uses, card, today = timeline
    product = Product("ricotta", "fresh", False, "g", 1.15, shelf_life_days=5)
    synthetic = ignored_card_events(
        [card],
        {1: ("ricotta",)},
        {"ricotta": product},
        {"ricotta": events},
        {"ricotta": uses},
        today,
    )
    merged = merge_events({"ricotta": events}, synthetic)["ricotta"]
    before = estimate(product, events, uses, today)
    after = estimate(product, merged, uses, today)
    assert after.amount == before.amount
    assert confidence_rank(after.confidence) <= confidence_rank(before.confidence)
    assert after.status != "finito" or before.status == "finito"
    assert all(e.type == "fresh_uncertain" and e.on <= today for e in synthetic.get("ricotta", ()))


# --- ratings in the statistics ---------------------------------------------------------


def test_a_rating_counts_unless_its_meal_was_skipped_or_changed_recipe() -> None:
    done = MealRecord(MON, "recipe", False, False)
    assert rating_counts(7, None, None)  # cooking outside the plan (no slot)
    assert rating_counts(7, done, 7)
    assert not rating_counts(7, MealRecord(MON, "recipe", True, False), 7)
    assert not rating_counts(7, done, 8)
    assert not rating_counts(7, MealRecord(MON, "empty", False, False), None)
