"""Wave-4 verifier (CLAUDE.md, "Verifica di fine ondata", point 7): adversarial tests on
the pantry estimate **through the shopping list** (T40 on top of T30), plus one test on
the wishes of Proponimi (T24).

PIANO.md §1 and §4.8: "in doubt the estimate is lower, never higher" and a product never
becomes "finished" (nor "to buy" by the pantry's decision) without an explicit answer.
Each test tries to make the list trust the pantry more than is safe, or to reach "to
buy"/"finished" without an answer. Tests marked ``xfail(strict=True)`` reproduce problems
of the wave-4 verdict: they fail today; once the problem is fixed they pass, ``strict``
turns that into a failure and the marker must be removed by the FIX.

Week of the tests: Monday 14 to Sunday 20 December 2026; "today" is Wednesday 16.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.domain import proposals
from app.domain.catalog import Ingredient
from app.domain.pantry import (
    INITIAL_MARGIN,
    MEDIUM_DAYS,
    Event,
    EventType,
    Kind,
    PantryState,
    Product,
    Unit,
    Use,
    estimate,
)
from app.domain.recipes import search_prefixes
from app.domain.shopping import (
    ListItem,
    PlannedMeal,
    ShoppingList,
    build_list,
    item_key,
    plan_need,
    to_buy_amounts,
)
from app.domain.types import ParsedLine
from app.models.shopping import DEFAULT_AISLES
from app.services.catalog import get_catalog

CATALOG = get_catalog()

MON = date(2026, 12, 14)
WED = MON + timedelta(days=2)
THU = MON + timedelta(days=3)
SAT = MON + timedelta(days=5)

_UNITS: dict[str, Unit] = {"g": "g", "ml": "ml", "piece": "piece"}


def _ingredient(ingredient_id: str) -> Ingredient:
    found = CATALOG.get(ingredient_id)
    assert found is not None, ingredient_id
    return found


def _product(ingredient_id: str, *, is_stock: bool = False) -> Product:
    item = _ingredient(ingredient_id)
    kind: Kind = "fresh" if item.kind == "fresh" else "long_life"
    return Product(
        item_key=ingredient_id,
        kind=kind,
        is_stock=is_stock,
        unit=_UNITS[item.default_unit],
        margin=INITIAL_MARGIN,
        shelf_life_days=item.shelf_life_days,
        usual_package=item.usual_package,
    )


def _meal(
    slot_id: int,
    on: date,
    text: str,
    quantity: float | None,
    unit: str | None,
    ingredient_id: str | None,
) -> PlannedMeal:
    note = "q.b." if quantity is None else ""
    line = ParsedLine(text, quantity, unit, ingredient_id, note, False)
    return PlannedMeal(
        slot_id=slot_id,
        on=on,
        meal="dinner",
        kind="recipe",
        recipe_title=text,
        recipe_servings=2,
        servings=2,
        lines=(line,),
    )


def _build(meals: tuple[PlannedMeal, ...], states: tuple[PantryState, ...]) -> ShoppingList:
    return build_list(
        meals,
        {state.item_key: state for state in states},
        (),
        WED,
        catalog=CATALOG,
        aisle_order=DEFAULT_AISLES,
    )


def _item(result: ShoppingList, key: str) -> ListItem | None:
    for item in (*result.check, *result.to_buy, *result.cart):
        if item.key == key:
            return item
    return None


# --- 1. the list never trusts the estimate beyond what is surely left (P1 via the list) ---

_P1_PRODUCTS = ("rice", "zucchini", "butter")


@st.composite
def _purchase_and_use_story(
    draw: st.DrawFn,
) -> tuple[str, list[Event], list[Use], float]:
    """Purchases with a quantity and exact uses, all after the first purchase, before today.

    Returns the product, the events, the uses and the need of Thursday's dinner.
    """
    key = draw(st.sampled_from(_P1_PRODUCTS))
    first = WED - timedelta(days=draw(st.integers(1, 40)))
    span = (WED - first).days - 1  # last day before today, relative to the first purchase
    events = [Event("purchase", first, float(draw(st.integers(50, 2000))), "list")]
    for _ in range(draw(st.integers(0, 3))):
        day = first + timedelta(days=draw(st.integers(0, span)))
        events.append(Event("purchase", day, float(draw(st.integers(50, 2000))), "list"))
    events.sort(key=lambda event: event.on)
    uses = [
        Use(first + timedelta(days=draw(st.integers(0, span))), float(draw(st.integers(1, 600))))
        for _ in range(draw(st.integers(0, 8)))
    ]
    # Consistent with "nothing before the first purchase": on every day (purchases first,
    # then meals, as the pantry replays them) the doses so far never exceed the purchases.
    bought = used = 0.0
    for day in sorted({e.on for e in events} | {u.on for u in uses}):
        bought += sum(e.amount or 0.0 for e in events if e.on == day)
        used += sum(u.amount or 0.0 for u in uses if u.on == day)
        assume(used <= bought)
    need = float(draw(st.integers(1, 800)))
    return key, events, uses, need


@settings(max_examples=300, deadline=None)
@given(_purchase_and_use_story())
def test_property_the_list_never_counts_on_more_than_what_is_surely_left(
    story: tuple[str, list[Event], list[Use], float],
) -> None:
    """Nothing was at home before the first purchase and every use takes at least its dose
    (the stories never use more than was bought): at most ``purchases - doses`` is left.
    The list may leave an item out only if that is enough for the need, and may buy less
    than the need only by what can be left (PIANO.md §4.6 "la differenza", §4.8 P1, P5)."""
    key, events, uses, need = story
    state = estimate(_product(key), events, uses, WED)
    surely_left = max(0.0, sum(e.amount or 0.0 for e in events) - sum(u.amount or 0 for u in uses))
    unit = _ingredient(key).default_unit
    meals = (_meal(1, THU, f"{need} {unit} {key}", need, unit, key),)

    item = _item(_build(meals, (state,)), key)
    if item is None:
        assert surely_left >= need - 1e-6, (state, surely_left)
        return
    (entry,) = plan_need(meals, CATALOG)
    first = to_buy_amounts(entry, _ingredient(key), state)[0]
    assert first.unit == unit
    assert first.quantity >= need - surely_left - 1e-6, (state, surely_left, first)


_RANK = {None: 0, "check": 1, "buy": 2}


def _decision_and_quantity(key: str, state: PantryState, need: float) -> tuple[int, float]:
    """Where the list puts the item (0 out, 1 "Controlla", 2 to buy) and how much it buys."""
    unit = _ingredient(key).default_unit
    meals = (_meal(1, THU, f"{need} {unit} {key}", need, unit, key),)
    item = _item(_build(meals, (state,)), key)
    if item is None:
        return 0, 0.0
    (entry,) = plan_need(meals, CATALOG)
    return _RANK[item.section], to_buy_amounts(entry, _ingredient(key), state)[0].quantity


@settings(max_examples=300, deadline=None)
@given(
    _purchase_and_use_story(),
    st.sampled_from(("older", "unknown_use", "card_ignored")),
    st.integers(1, 60),
)
def test_property_more_uncertainty_never_makes_the_list_less_prudent(
    story: tuple[str, list[Event], list[Use], float], doubt: str, amount: int
) -> None:
    """§4.8 P2 through the list: time passing (the same story ``amount`` days earlier), a
    use of unknown quantity, or an ignored card never moves an item from "to buy" to
    "Controlla", nor from "Controlla" out of the list, nor makes the list buy less. And the
    doubt is never ignored: after an unknown use (rule 2), an ignored card (rule 8) or more
    than ``MEDIUM_DAYS`` since the last purchase (rule 7) the item is at least in
    "Controlla"."""
    key, events, uses, need = story
    product = _product(key)
    if doubt == "older":
        shift = timedelta(days=amount)
        events2 = [Event(e.type, e.on - shift, e.amount, e.source) for e in events]
        uses2 = [Use(u.on - shift, u.amount) for u in uses]
    elif doubt == "unknown_use":
        events2, uses2 = events, [*uses, Use(WED - timedelta(days=1), None)]
    else:
        assume(product.kind == "fresh")
        events2 = [*events, Event("fresh_uncertain", WED - timedelta(days=1), None, "card")]
        uses2 = uses
    base = _decision_and_quantity(key, estimate(product, events, uses, WED), need)
    doubtful = _decision_and_quantity(key, estimate(product, events2, uses2, WED), need)
    assert doubtful[0] >= base[0], (base, doubtful)
    stale = doubt == "older" and (WED - max(e.on for e in events2)).days > MEDIUM_DAYS
    if doubt != "older" or stale:
        assert doubtful[0] >= 1, (base, doubtful)
    if base[0] and doubtful[0]:
        assert doubtful[1] >= base[1] - 1e-6, (base, doubtful)


# --- 2. no explicit answer → never "to buy" by the pantry, never "finished" ---------------

_ANSWERLESS: tuple[EventType, ...] = ("purchase", "have", "enough", "manual_set")


@st.composite
def _answerless_story(draw: st.DrawFn) -> tuple[Product, list[Event], list[Use], PlannedMeal]:
    """A product seen by the pantry (first event: a purchase), then any events that are not
    an explicit answer (no "to_buy", "finished", "sta finendo"), any uses, any days."""
    key = draw(st.sampled_from(("rice", "zucchini", "olive_oil", "parsley", "egg")))
    product = _product(key, is_stock=draw(st.booleans()))
    first = WED - timedelta(days=draw(st.integers(0, 90)))
    span = (WED - first).days

    def amount() -> float | None:
        return draw(st.one_of(st.none(), st.floats(0, 3000, allow_nan=False)))

    events = [Event("purchase", first, amount(), "list")]
    for _ in range(draw(st.integers(0, 4))):
        day = first + timedelta(days=draw(st.integers(0, span)))
        kinds = (*_ANSWERLESS, "fresh_uncertain") if product.kind == "fresh" else _ANSWERLESS
        events.append(Event(draw(st.sampled_from(kinds)), day, amount(), "check"))
    events.sort(key=lambda event: event.on)
    uses = [
        Use(
            first + timedelta(days=draw(st.integers(0, max(0, span - 1)))),
            draw(st.one_of(st.none(), st.floats(0, 1500, allow_nan=False))),
            to_taste=draw(st.booleans()),
        )
        for _ in range(draw(st.integers(0, 8)))
    ]
    unit = _ingredient(key).default_unit
    quantity = draw(st.one_of(st.none(), st.floats(1, 2000, allow_nan=False)))
    meal = _meal(1, THU, f"{key} for the test", quantity, None if quantity is None else unit, key)
    return product, events, uses, meal


@settings(max_examples=300, deadline=None)
@given(_answerless_story())
def test_property_without_an_explicit_answer_the_list_never_buys_by_itself(
    story: tuple[Product, list[Event], list[Use], PlannedMeal],
) -> None:
    """Rule 10 and 11 (§4.8): "finito" only from an explicit answer; between "check" and
    "buy" the list picks "buy" only with an explicit answer. A product the pantry has seen
    (bought) and that got no "to buy" / "finished" / "sta finendo" can be at most in
    "Controlla", with or without a meal that needs it."""
    product, events, uses, meal = story
    state = estimate(product, events, uses, WED)
    assert state.status != "finito"
    assert state.stock_state == "ok"
    assert state.answer is None
    for meals in ((meal,), ()):
        item = _item(_build(meals, (state,)), product.item_key)
        assert item is None or item.section == "check", (state, item)


# --- 3. rule 10: a stock estimated at zero goes to "Controlla", not out of the list ----------


@pytest.mark.xfail(
    strict=True,
    reason="wave-4 verdict: needs_check(state, 0.0) returns 'none' for a stock product whose "
    "estimate reached zero (status 'basso', confidence 'low') when no meal of the week uses "
    "it, so build_list leaves it out of the list instead of 'Controlla' (rule 10)",
)
def test_a_stock_estimated_at_zero_goes_to_check_even_without_a_meal() -> None:
    """Olive oil is a stock: 1 l bought, then used by recipes until the estimate is zero.
    This week no meal uses oil. Rule 10 (§4.8): "Una stima arrivata a zero rende il prodotto
    basso con fiducia low (→ Controlla prima di uscire), non finito"; §4.7 lists "lunga
    conservazione con stima bassa". Without a "Controlla" the user is never asked and the
    oil is not bought: the list behaves as if the estimate said there is oil."""
    oil = _product("olive_oil", is_stock=True)
    first = MON - timedelta(days=10)
    uses = [Use(first + timedelta(days=d), 150.0) for d in range(1, 8)]  # 7 x 150 x 1.15 > 1 l
    state = estimate(oil, [Event("purchase", first, 1000.0, "list")], uses, WED)
    assert (state.amount, state.status, state.confidence) == (0.0, "basso", "low")
    assert not state.rhythm_due  # one purchase: no rhythm yet

    item = _item(_build((), (state,)), "olive_oil")
    assert item is not None and item.section == "check"


# --- 4. an unrecognized item bought once is not "at home" for weeks -------------------------


@pytest.mark.xfail(
    strict=True,
    reason="wave-4 verdict: an unrecognized line known to the pantry follows the pantry state "
    "(docs/DECISIONI.md, T40), but the pantry does not track unrecognized lines (§4.3): no use "
    "ever lowers it, so after one tick the item stays out of the list while it is consumed",
)
@pytest.mark.parametrize("kind", ["fresh", "long_life"])
def test_an_unrecognized_item_used_up_by_a_done_meal_is_not_trusted_as_at_home(
    kind: Kind,
) -> None:
    """ "Cime di rapa" are not in the catalog. Monday they are bought for Monday's dinner
    (the tick records a purchase without quantity: no prefill without an ingredient) and
    eaten. Thursday's dinner needs them again. §4.3: an unrecognized line "in dispensa non
    si traccia", so no use reaches the estimate; §4.6 puts unrecognized lines "da comprare".
    The list must not leave them out as if Monday's bunch were still at home."""
    key = item_key(None, "cime di rapa")
    product = Product(key, kind, False, "g", INITIAL_MARGIN, shelf_life_days=7)
    bought = estimate(product, [Event("purchase", MON, None, "list")], [], WED)
    meals = (
        _meal(1, MON, "500 g di cime di rapa", 500.0, "g", None),  # done (before today)
        _meal(2, THU, "500 g di cime di rapa", 500.0, "g", None),
    )
    item = _item(_build(meals, (bought,)), key)
    assert item is not None and item.section in ("check", "buy")


# --- 5. Proponimi (T24): the wishes use the same search as the recipe book (§4.4) -----------


@pytest.mark.xfail(
    strict=True,
    reason="wave-4 verdict: a word wish is matched as a plain prefix ('zucchine*'), while the "
    "search of §4.1 (T10, search_prefixes) drops the final vowel ('zucchin*'): the wish "
    "'zucchine' does not find 'Frittata di zucchina', the recipe search does",
)
@pytest.mark.parametrize(
    ("wish", "title"),
    [("zucchine", "Frittata di zucchina"), ("polpette", "Polpetta al sugo")],
)
def test_a_word_wish_finds_what_the_recipe_search_finds(wish: str, title: str) -> None:
    """§4.4: the words of "Voglie della settimana" are "cercate in titoli, tag e ingredienti
    (stessa ricerca di §4.1)". The recipe search finds the title (prefix without the final
    vowel); the wish must give its bonus to the same recipe."""
    (prefix,) = search_prefixes(wish)
    assert any(word.startswith(prefix) for word in title.casefold().split())
    candidate = proposals.Candidate(recipe_id=1, title=title, category="main_course")
    slot = proposals.WeekSlot(slot_id=1, on=SAT, meal="dinner", kind="empty")
    score = proposals.score_candidate(candidate, slot, wishes=proposals.Wishes(words=(wish,)))
    assert proposals.Signal.WISH in {part.signal for part in score.parts}
