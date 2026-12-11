"""Wave-5 verifier (CLAUDE.md, "Verifica di fine ondata", point 7): adversarial tests on
FIX-6 and FIX-7 (D10), the pantry seen **through the shopping list** (T40 on top of T30).

PIANO.md §1 and §4.8: "in doubt the estimate is lower, never higher" and nothing becomes
"finished" (nor "to buy" by the pantry's own decision) without an explicit answer. Each
test tries to make the list trust the pantry more than is safe:

1. D10 (``UNRECOGNIZED_RULE = until_used_check``): an unrecognized item bought or
   confirmed and then used by a done meal (on or after that day, a cooked meal of today
   included) is never left out of the list, whatever the order of purchases, answers,
   done, skipped and cooked meals; and it never becomes "to buy" without an answer.
2. FIX-6: a stock product that no meal of the week uses is in the list whenever its
   estimate is at zero, its confidence is low or its state is doubtful.
3. D10 with lunch and dinner of the same day as the purchase, and with the meal moved
   before the purchase: only a meal on or after the alignment day counts.

Week of the tests: Monday 14 to Sunday 20 December 2026; "today" is Wednesday 16.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.catalog import Ingredient
from app.domain.pantry import (
    INITIAL_MARGIN,
    Event,
    EventType,
    Kind,
    PantryState,
    Product,
    Unit,
    Use,
    estimate,
)
from app.domain.shopping import (
    UNRECOGNIZED_RULE,
    ListItem,
    PlannedMeal,
    ShoppingList,
    build_list,
    item_key,
)
from app.domain.types import ParsedLine
from app.models.shopping import DEFAULT_AISLES
from app.services.catalog import get_catalog

CATALOG = get_catalog()

MON = date(2026, 12, 14)
WED = MON + timedelta(days=2)
FRI = MON + timedelta(days=4)

HERBS_TEXT = "erbette di campo"
HERBS_KEY = item_key(None, HERBS_TEXT)
_UNITS: dict[str, Unit] = {"g": "g", "ml": "ml", "piece": "piece"}

_slot_ids = iter(range(1, 1_000_000))


def _meal(
    on: date,
    *,
    when: str = "dinner",
    skipped: bool = False,
    cooked: bool = False,
    line: ParsedLine | None = None,
) -> PlannedMeal:
    herbs = ParsedLine(f"200 g di {HERBS_TEXT}", 200.0, "g", None, "", False)
    return PlannedMeal(
        slot_id=next(_slot_ids),
        on=on,
        meal=when,
        kind="recipe",
        recipe_title="frittata",
        recipe_servings=2,
        servings=2,
        lines=(line or herbs,),
        skipped=skipped,
        cooked=cooked,
    )


def _herbs(events: list[Event], kind: Kind = "fresh", shelf_life: int = 30) -> PantryState:
    """The unrecognized item, known to the pantry only by its text: no use ever (§4.3)."""
    product = Product(HERBS_KEY, kind, False, "g", INITIAL_MARGIN, shelf_life)
    return estimate(product, events, [], WED)


def _build(meals: list[PlannedMeal], states: list[PantryState]) -> ShoppingList:
    return build_list(
        tuple(meals),
        {s.item_key: s for s in states},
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


# --- 1. D10: never "at home" after a done meal used it, never "buy" without an answer ------


@st.composite
def _unrecognized_story(
    draw: st.DrawFn,
) -> tuple[Kind, list[Event], list[PlannedMeal], bool]:
    """Purchases and "ce l'ho" in the last 30 days, then done / skipped / cooked meals in
    the same days (today's meals may be cooked). Returns whether a done meal used the item
    on or after the last alignment (the day of the last purchase or answer)."""
    kind: Kind = draw(st.sampled_from(("fresh", "long_life")))
    days = st.integers(0, 30).map(lambda back: WED - timedelta(days=back))
    events = [Event("purchase", draw(days), None, "list")]
    for _ in range(draw(st.integers(0, 3))):
        event_type: EventType = draw(st.sampled_from(("purchase", "have")))
        events.append(Event(event_type, draw(days), None, "check"))
    events.sort(key=lambda event: event.on)
    meals: list[PlannedMeal] = []
    for _ in range(draw(st.integers(0, 5))):
        on = draw(days)
        meals.append(
            _meal(
                on,
                when=draw(st.sampled_from(("lunch", "dinner"))),
                skipped=draw(st.booleans()),
                cooked=on == WED and draw(st.booleans()),
            )
        )
    aligned = events[-1].on
    used = any(not m.skipped and (m.on < WED or m.cooked) and m.on >= aligned for m in meals)
    return kind, events, meals, used


@settings(max_examples=300, deadline=None)
@given(_unrecognized_story())
def test_property_d10_a_used_unrecognized_item_is_never_trusted_at_home(
    story: tuple[Kind, list[Event], list[PlannedMeal], bool],
) -> None:
    """D10 (c), PIANO.md §0: "conta in casa dopo la spunta (o un ce l'ho) finché un pasto
    fatto che la usa non cade nello stesso giorno o dopo; da lì va in Controlla". Friday's
    dinner needs the item: after such a meal the list must not leave it out; and with no
    "da comprare"/"finito" answer it is never "to buy" (rule 11 of §4.8)."""
    assert UNRECOGNIZED_RULE == "until_used_check"
    kind, events, meals, used = story
    item = _item(_build([*meals, _meal(FRI)], [_herbs(events, kind)]), HERBS_KEY)
    if used:
        assert item is not None, (events, meals)
    assert item is None or item.section == "check", (events, meals, item)


def test_d10_both_meals_of_the_purchase_day_count_and_a_meal_before_it_does_not() -> None:
    """Bought Tuesday: Tuesday's lunch (maybe before the shopping) and dinner both count as
    a consumption (D10: "il pasto dello stesso giorno dell'acquisto conta come consumo");
    Monday's dinner, before the purchase, does not."""
    tue = MON + timedelta(days=1)
    bought = _herbs([Event("purchase", tue, None, "list")])
    for when in ("lunch", "dinner"):
        item = _item(_build([_meal(tue, when=when), _meal(FRI)], [bought]), HERBS_KEY)
        assert item is not None and item.section == "check", when
    assert _item(_build([_meal(MON), _meal(FRI)], [bought]), HERBS_KEY) is None


@pytest.mark.xfail(
    strict=True,
    reason="wave-5 verdict: line_label keeps 'q.b.' in the text of an unrecognized line "
    "('erbette di campo q.b.'), so its item_key differs from the same item written with a "
    "quantity ('erbette di campo'): the done meal is not seen as a use (D10) and the list "
    "shows two items for one product (PIANO.md §4.3: the list text drops what the parser read)",
)
def test_d10_a_used_unrecognized_q_b_line_also_counts_as_a_use() -> None:
    """The done meal wrote the item without a quantity ("erbette di campo q.b."), Friday's
    recipe with one ("200 g di erbette di campo"): it is the same product, bought Monday.
    After Tuesday's meal it is used up (D10), so Friday's need goes to "Controlla"."""
    to_taste = ParsedLine(f"{HERBS_TEXT} q.b.", None, None, None, "q.b.", False)
    bought = _herbs([Event("purchase", MON, None, "list")])
    meals = [_meal(MON + timedelta(days=1), line=to_taste), _meal(FRI)]
    item = _item(_build(meals, [bought]), HERBS_KEY)
    assert item is not None and item.section == "check"


# --- 2. FIX-6: a doubtful stock is in the list even without meals --------------------------


def _ingredient(ingredient_id: str) -> Ingredient:
    found = CATALOG.get(ingredient_id)
    assert found is not None, ingredient_id
    return found


@st.composite
def _stock_story(draw: st.DrawFn) -> tuple[PantryState, list[Event]]:
    """A stock product with purchases (with or without a quantity) and recipe uses of
    known, unknown or "q.b." size in the last 60 days; no meal of this week uses it."""
    key = draw(st.sampled_from(("olive_oil", "salt", "coffee", "rice", "egg", "pasta")))
    item = _ingredient(key)
    product = Product(
        item_key=key,
        kind="fresh" if item.kind == "fresh" else "long_life",
        is_stock=True,
        unit=_UNITS[item.default_unit],
        margin=INITIAL_MARGIN,
        shelf_life_days=item.shelf_life_days,
        usual_package=item.usual_package,
    )
    first = WED - timedelta(days=draw(st.integers(1, 60)))
    span = (WED - first).days

    def day() -> date:
        return first + timedelta(days=draw(st.integers(0, span - 1)))

    amount = st.one_of(st.none(), st.floats(1, 3000, allow_nan=False))
    events = [Event("purchase", first, draw(amount), "list")]
    events += [
        Event("purchase", day(), draw(amount), "list") for _ in range(draw(st.integers(0, 3)))
    ]
    events.sort(key=lambda event: event.on)
    uses = []
    for _ in range(draw(st.integers(0, 10))):
        to_taste = draw(st.booleans())
        size = None if to_taste else draw(amount)
        uses.append(Use(day(), size, to_taste=to_taste))
    return estimate(product, events, uses, WED), events


@settings(max_examples=300, deadline=None)
@given(_stock_story())
def test_property_fix6_a_doubtful_stock_is_in_the_list_without_meals(
    story: tuple[PantryState, list[Event]],
) -> None:
    """§4.7 and rule 10 of §4.8 (FIX-6): a stock whose estimate reached zero, with low
    confidence, or in a doubtful state, enters "Controlla" even if no meal of the week
    needs it; with only purchases (no answer) it is never "to buy" nor "finito"."""
    state, _ = story
    assert state.status != "finito"
    item = _item(_build([], [state]), state.item_key)
    doubtful = (
        state.amount == 0
        or state.confidence == "low"
        or state.status in ("basso", "incerto", "sconosciuto")
        or state.rhythm_due
    )
    if doubtful:
        assert item is not None, state
    assert item is None or item.section == "check", (state, item)
