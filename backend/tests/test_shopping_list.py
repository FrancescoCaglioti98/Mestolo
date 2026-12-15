"""The shopping list (T40, PIANO.md §4.6, §4.7, §6 "lista"): ``build_list`` and its parts.

The plan is built by hand as the service (T41) will read it (``PlannedMeal`` with the
saved ``ParsedLine`` of each recipe); the pantry states are computed by the real
``pantry.estimate`` (T30) from events, never written by hand, so the list is tested
against the states the pantry really produces. The real v3 catalog is used.

Week of the tests: Monday 14 to Sunday 20 December 2026; "today" is Wednesday 16.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain import shopping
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
    FALLBACK_AISLE,
    NEVER_SHOPPED,
    UNSEEN_RULE,
    AisleGroup,
    ListItem,
    ManualItem,
    PlannedMeal,
    QuantityKind,
    ShoppingList,
    build_list,
    horizon,
    item_key,
    meals_in_horizon,
    plan_need,
    week_bounds,
)
from app.domain.types import ParsedLine
from app.models.shopping import DEFAULT_AISLES
from app.services.catalog import get_catalog

CATALOG = get_catalog()

MON = date(2026, 12, 14)
TUE = MON + timedelta(days=1)
WED = MON + timedelta(days=2)
THU = MON + timedelta(days=3)
FRI = MON + timedelta(days=4)
SUN = MON + timedelta(days=6)
NEXT_MON = MON + timedelta(days=7)
NEXT_SUN = MON + timedelta(days=13)

#: (text, quantity, unit, ingredient id) as the parser would read the line.
Row = tuple[str, float | None, str | None, str | None]


# --- helpers ----------------------------------------------------------------------------


def line(row: Row, optional: bool = False) -> ParsedLine:
    text, quantity, unit, ingredient_id = row
    note = "q.b." if quantity is None else ""
    return ParsedLine(text, quantity, unit, ingredient_id, note, optional)


_slot_ids = iter(range(1, 1_000_000))


def meal(
    on: date,
    title: str,
    *rows: Row,
    when: str = "dinner",
    recipe_servings: int = 2,
    servings: int = 2,
    kind: str = "recipe",
    skipped: bool = False,
    cooked: bool = False,
    optional: Sequence[Row] = (),
    slot_id: int | None = None,
) -> PlannedMeal:
    lines = tuple(line(r) for r in rows) + tuple(line(r, optional=True) for r in optional)
    return PlannedMeal(
        slot_id=next(_slot_ids) if slot_id is None else slot_id,
        on=on,
        meal=when,
        kind=kind,
        recipe_title=title,
        recipe_servings=recipe_servings,
        servings=servings,
        lines=lines,
        skipped=skipped,
        cooked=cooked,
    )


def ingredient(ingredient_id: str) -> Ingredient:
    found = CATALOG.get(ingredient_id)
    assert found is not None, ingredient_id
    return found


def product(key: str, *, kind: Kind | None = None, is_stock: bool = False) -> Product:
    item = ingredient(key)
    units: dict[str, Unit] = {"g": "g", "ml": "ml", "piece": "piece"}
    unit = units[item.default_unit]
    return Product(
        item_key=key,
        kind=kind if kind is not None else ("fresh" if item.kind == "fresh" else "long_life"),
        is_stock=is_stock,
        unit=unit,
        margin=INITIAL_MARGIN,
        shelf_life_days=item.shelf_life_days,
        usual_package=item.usual_package,
    )


def ev(kind: EventType, on: date, amount: float | None = None) -> Event:
    return Event(kind, on, amount, "list")


def state(
    key: str,
    *events: Event,
    uses: Sequence[Use] = (),
    today: date = WED,
    kind: Kind | None = None,
    is_stock: bool = False,
) -> PantryState:
    return estimate(product(key, kind=kind, is_stock=is_stock), events, uses, today)


def build(
    meals: Iterable[PlannedMeal],
    states: Iterable[PantryState] = (),
    manual: Iterable[ManualItem] = (),
    today: date = WED,
    *,
    cart: Iterable[str] = (),
    overrides: dict[str, str] | None = None,
    aisles: Sequence[str] = DEFAULT_AISLES,
) -> ShoppingList:
    return build_list(
        tuple(meals),
        {s.item_key: s for s in states},
        tuple(manual),
        today,
        catalog=CATALOG,
        aisle_order=aisles,
        aisle_overrides=overrides,
        cart=frozenset(cart),
    )


def sections(result: ShoppingList) -> dict[str, str]:
    """``item_key`` → section of every item of the list."""
    found: dict[str, str] = {}
    for item in (*result.check, *result.to_buy, *result.cart):
        assert item.key not in found, f"{item.key} twice"
        found[item.key] = item.section
    return found


def get(result: ShoppingList, key: str) -> ListItem:
    for item in (*result.check, *result.to_buy, *result.cart):
        if item.key == key:
            return item
    raise AssertionError(f"{key} not in the list: {sections(result)}")


def shown(quantities: Sequence[shopping.IndicativeQuantity]) -> list[tuple[str, float, str]]:
    return [(q.kind.value, q.display.amount, q.display.unit) for q in quantities]


ZUCCHINI_400: Row = ("400 g di zucchine", 400, "g", "zucchini")
RICE_300: Row = ("300 g di riso", 300, "g", "rice")


def zucchini_need(*states: PantryState) -> ShoppingList:
    return build([meal(THU, "torta salata", ZUCCHINI_400)], states)


def rice_need(*states: PantryState) -> ShoppingList:
    return build([meal(THU, "risotto", RICE_300)], states)


# --- horizon: today → Sunday, Monday = the new week -------------------------------------


def test_week_bounds_and_horizon() -> None:
    assert week_bounds(WED) == (MON, SUN)
    assert week_bounds(SUN) == (MON, SUN)
    assert week_bounds(NEXT_MON) == (NEXT_MON, NEXT_SUN)
    assert horizon(WED) == (WED, SUN)
    assert horizon(SUN) == (SUN, SUN)
    assert horizon(NEXT_MON) == (NEXT_MON, NEXT_SUN)


def test_horizon_is_from_today_to_sunday() -> None:
    meals = [
        meal(MON, "passato", ("1 limone", 1, "piece", "lemon")),
        meal(WED, "oggi", ("2 carote", 2, "piece", "carrot"), when="lunch"),
        meal(SUN, "domenica", ("1 cipolla", 1, "piece", "onion")),
        meal(NEXT_MON, "prossima settimana", ("300 g pomodori", 300, "g", "tomato")),
    ]
    result = build(meals)
    assert set(sections(result)) == {"carrot", "onion"}
    assert [m.recipe_title for m in meals_in_horizon(meals, WED)] == ["oggi", "domenica"]


def test_on_monday_the_meals_of_the_new_week_enter() -> None:
    meals = [
        meal(SUN, "domenica", ("1 cipolla", 1, "piece", "onion")),
        meal(NEXT_MON, "lunedì", ("2 carote", 2, "piece", "carrot")),
        meal(NEXT_SUN, "domenica dopo", ("300 g pomodori", 300, "g", "tomato")),
    ]
    assert set(sections(build(meals, today=SUN))) == {"onion"}
    assert set(sections(build(meals, today=NEXT_MON))) == {"carrot", "tomato"}


def test_a_meal_of_today_cooked_with_the_cooking_mode_is_done() -> None:
    meals = [
        meal(WED, "pranzo cucinato", ("1 limone", 1, "piece", "lemon"), when="lunch", cooked=True),
        meal(WED, "cena", ("2 carote", 2, "piece", "carrot")),
    ]
    assert set(sections(build(meals))) == {"carrot"}


def test_skipped_meals_leftovers_free_and_out_add_nothing() -> None:
    rows: Row = ("1 limone", 1, "piece", "lemon")
    meals = [
        meal(THU, "saltato", rows, skipped=True),
        meal(FRI, "avanzi", rows, kind="leftover"),
        meal(FRI, "libero", rows, kind="free", when="lunch"),
        meal(SUN, "fuori", rows, kind="out"),
        meal(SUN, "vuoto", rows, kind="empty", when="lunch"),
    ]
    assert sections(build(meals)) == {}


# --- need: aggregation, units, scaling, optional lines ----------------------------------


def test_the_same_ingredient_is_one_item_with_the_total_rounded_up() -> None:
    """Lezioni §6.2: lines summed exactly per ingredient, pieces through the weight of a
    piece, the total (not each line) rounded up: 337 g + 2 zucchine (300 g) → 640 g."""
    result = build(
        [
            meal(WED, "risotto", ("337 g zucchine", 337, "g", "zucchini"), when="lunch"),
            meal(FRI, "torta salata", ("2 zucchine", 2, "piece", "zucchini")),
        ]
    )
    item = get(result, "zucchini")
    assert (item.label, item.aisle, item.section) == ("zucchina", "produce", "buy")
    assert shown(item.quantity) == [("about", 640.0, "g")]
    assert item.prefill is not None and item.prefill.amount == 750.0  # 5 zucchine
    assert shown([item.prefill.shown]) == [("count", 5.0, "piece")]


def test_incompatible_units_stay_separate_amounts_of_the_same_item() -> None:
    result = build(
        [
            meal(WED, "pasta", ("50 g di parmigiano", 50, "g", "parmigiano_reggiano")),
            meal(FRI, "zuppa", ("2 cucchiai di parmigiano", 2, "tbsp", "parmigiano_reggiano")),
        ],
        [state("parmigiano_reggiano", ev("finished", MON))],
    )
    item = get(result, "parmigiano_reggiano")
    assert item.section == "buy"
    assert shown(item.quantity) == [("about", 50.0, "g"), ("about", 2.0, "tbsp")]


def test_quantities_are_scaled_to_the_servings_of_the_meal() -> None:
    result = build([meal(THU, "torta", ZUCCHINI_400, recipe_servings=2, servings=4)])
    assert shown(get(result, "zucchini").quantity) == [("about", 800.0, "g")]


def test_optional_lines_do_not_enter() -> None:
    result = build(
        [meal(THU, "pasta", ZUCCHINI_400, optional=[("basilico (facoltativo)", 5, "g", "basil")])]
    )
    assert set(sections(result)) == {"zucchini"}


def test_purchase_units_herbs_in_bunches_eggs_in_packs_garlic_in_heads() -> None:
    result = build(
        [
            meal(
                WED, "pesto", ("15 g di basilico", 15, "g", "basil"), ("3 uova", 3, "piece", "egg")
            ),
            meal(
                FRI,
                "caprese",
                ("10 g basilico", 10, "g", "basil"),
                ("2 uova", 2, "piece", "egg"),
                ("2 spicchi d'aglio", 2, "piece", "garlic"),
            ),
        ]
    )
    assert shown(get(result, "basil").quantity) == [("count", 1.0, "bunch")]
    eggs = get(result, "egg").quantity
    assert shown(eggs) == [("packages", 1.0, "pack")] and eggs[0].package_size == 6
    assert shown(get(result, "garlic").quantity) == [("count", 1.0, "head")]


def test_a_cosa_serve_lists_each_meal_and_its_amount_by_date() -> None:
    risotto = meal(TUE + timedelta(days=1), "risotto", ZUCCHINI_400, when="dinner")
    torta = meal(THU, "torta salata", ("200 g zucchine", 200, "g", "zucchini"), when="lunch")
    lunch_same_day = meal(WED, "insalata", ("zucchine q.b.", None, None, "zucchini"), when="lunch")
    item = get(build([torta, risotto, lunch_same_day]), "zucchini")
    assert shown(item.quantity) == [("about", 600.0, "g")]
    assert [(u.recipe_title, u.on, u.meal, u.to_taste) for u in item.uses] == [
        ("insalata", WED, "lunch", True),
        ("risotto", WED, "dinner", False),
        ("torta salata", THU, "lunch", False),
    ]
    assert [[(a.amount, a.unit) for a in u.amounts] for u in item.uses] == [
        [],
        [(400.0, "g")],
        [(200.0, "g")],
    ]


# --- §4.6 rules for every pantry state: fresh products ----------------------------------


def test_fresh_in_casa_is_not_in_the_list() -> None:
    assert sections(zucchini_need(state("zucchini", ev("purchase", TUE)))) == {}


def test_fresh_finished_is_to_buy() -> None:
    result = zucchini_need(state("zucchini", ev("purchase", MON), ev("fresh_finished", TUE)))
    item = get(result, "zucchini")
    assert item.section == "buy"
    assert shown(item.quantity) == [("about", 400.0, "g")]


def test_fresh_uncertain_after_its_shelf_life_goes_to_check_with_the_need() -> None:
    old = state("zucchini", ev("purchase", WED - timedelta(days=8)))
    assert old.status == "incerto"
    item = get(zucchini_need(old), "zucchini")
    assert item.section == "check"
    assert shown(item.needed) == [("about", 400.0, "g")]
    assert shown(item.quantity) == [("about", 400.0, "g")]


def test_fresh_uncertain_after_an_ignored_card_goes_to_check() -> None:
    ignored = state("zucchini", ev("purchase", MON), Event("fresh_uncertain", TUE, None, "card"))
    assert sections(zucchini_need(ignored)) == {"zucchini": "check"}


def test_fresh_with_a_quantity_behaves_like_long_life() -> None:
    enough = state("zucchini", ev("purchase", TUE, 1000))
    assert sections(zucchini_need(enough)) == {}
    part = state("zucchini", ev("purchase", TUE, 150))
    item = get(zucchini_need(part), "zucchini")
    assert item.section == "check"
    assert shown(item.needed) == [("about", 400.0, "g")]
    assert shown(item.quantity) == [("about", 250.0, "g")]  # the difference


def test_fresh_answered_to_buy_is_to_buy() -> None:
    answered = state("zucchini", ev("purchase", MON), ev("to_buy", TUE))
    assert sections(zucchini_need(answered)) == {"zucchini": "buy"}


# --- §4.6 rules for every pantry state: long-life products ------------------------------


def test_long_life_enough_with_high_confidence_is_not_in_the_list() -> None:
    high = state("rice", ev("purchase", TUE, 1000))
    assert high.confidence == "high"
    assert sections(rice_need(high)) == {}


def test_long_life_enough_with_medium_confidence_is_not_in_the_list() -> None:
    medium = state("rice", ev("purchase", TUE))  # usual package, not weighed
    assert (medium.confidence, medium.amount) == ("medium", 1000.0)
    assert sections(rice_need(medium)) == {}


def test_long_life_made_insufficient_by_counted_meals_is_to_buy_with_the_difference() -> None:
    uses = [Use(MON, 400.0), Use(TUE, 400.0)]
    short = state("rice", ev("purchase", MON - timedelta(days=1), 1000), uses=uses)
    assert short.amount == pytest.approx(80.0)
    item = get(rice_need(short), "rice")
    assert item.section == "buy"  # D16 (a): the counted meals alone made it short
    assert shown(item.needed) == [("about", 300.0, "g")]
    assert shown(item.quantity) == [("about", 220.0, "g")]
    assert item.need_amount == 300.0  # exact, for the "ce l'ho" event
    assert item.prefill is not None and item.prefill.amount == 1000.0  # one usual package


def test_long_life_with_low_confidence_goes_to_check_with_the_whole_need() -> None:
    stale = state("rice", ev("purchase", WED - timedelta(days=40), 1000))
    assert stale.confidence == "low"
    item = get(rice_need(stale), "rice")
    assert item.section == "check"
    assert shown(item.quantity) == [("about", 300.0, "g")]  # an unsure estimate buys all


def test_long_life_finished_by_the_user_is_to_buy() -> None:
    finished = state("rice", ev("purchase", MON, 1000), ev("finished", TUE))
    assert finished.status == "finito"
    item = get(rice_need(finished), "rice")
    assert item.section == "buy"
    assert shown(item.quantity) == [("about", 300.0, "g")]


def test_long_life_estimated_zero_by_counted_meals_is_to_buy_not_finished() -> None:
    zero = state("rice", ev("purchase", MON, 300), uses=[Use(TUE, 300.0)])
    assert (zero.status, zero.amount) == ("basso", 0.0)
    assert sections(rice_need(zero)) == {"rice": "buy"}  # D16 (a), never "finito"


def test_check_answers_have_removes_the_item_to_buy_moves_it_to_buy() -> None:
    stale = [ev("purchase", WED - timedelta(days=40), 1000)]
    have = state("rice", *stale, ev("have", WED, 300))
    to_buy = state("rice", *stale, ev("to_buy", WED))
    assert sections(rice_need(have)) == {}
    assert sections(rice_need(to_buy)) == {"rice": "buy"}


# --- D3: never seen by the pantry --------------------------------------------------------


def test_d3_never_seen_fresh_is_to_buy_long_life_is_check() -> None:
    assert UNSEEN_RULE == {"fresh": "buy", "long_life": "check"}
    result = build([meal(THU, "risotto alle zucchine", ZUCCHINI_400, RICE_300)])
    assert sections(result) == {"zucchini": "buy", "rice": "check"}


def test_d3_applies_to_a_pantry_product_with_no_alignment_and_uses_its_kind() -> None:
    no_events = state("rice")
    assert no_events.status == "sconosciuto"
    assert sections(rice_need(no_events)) == {"rice": "check"}
    as_fresh = state("rice", kind="fresh")  # the user changed the kind
    assert sections(rice_need(as_fresh)) == {"rice": "buy"}


def test_d3_is_changed_in_one_place(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shopping, "UNSEEN_RULE", {"fresh": "check", "long_life": "buy"})
    result = build([meal(THU, "risotto alle zucchine", ZUCCHINI_400, RICE_300)])
    assert sections(result) == {"zucchini": "check", "rice": "buy"}


# --- unrecognized lines, q.b., water ----------------------------------------------------


def test_an_unrecognized_line_is_to_buy_with_its_original_text() -> None:
    result = build(
        [
            meal(THU, "sugo", ("400 g di pomodorini del Piennolo", 400, "g", None)),
            meal(FRI, "insalata", ("erbette di campo q.b.", None, None, None)),
        ]
    )
    item = get(result, item_key(None, "pomodorini del Piennolo"))
    assert (item.label, item.ingredient_id, item.aisle, item.section) == (
        "pomodorini del Piennolo",
        None,
        FALLBACK_AISLE,
        "buy",
    )
    assert shown(item.quantity) == [("about", 400.0, "g")]
    assert item.prefill is None
    herbs = get(result, item_key(None, "erbette di campo"))  # FIX-11: without "q.b."
    assert (herbs.label, herbs.section, herbs.quantity) == ("erbette di campo", "buy", ())


def test_an_unrecognized_item_known_to_the_pantry_follows_its_state() -> None:
    key = item_key(None, "pomodorini del Piennolo")
    bought = estimate(
        Product(key, "fresh", False, "g", INITIAL_MARGIN, 7), [ev("purchase", TUE)], [], WED
    )
    meals = [meal(THU, "sugo", ("400 g di pomodorini del Piennolo", 400, "g", None))]
    assert sections(build(meals, [bought])) == {}


GREENS: Row = ("500 g di cime di rapa", 500, "g", None)
GREENS_KEY = item_key(None, "cime di rapa")


def greens(*events: Event, kind: Kind = "fresh", shelf_life: int = 7) -> PantryState:
    """An unrecognized item known to the pantry only by its text (never any use, §4.3)."""
    product = Product(GREENS_KEY, kind, False, "g", INITIAL_MARGIN, shelf_life)
    return estimate(product, events, [], WED)


def test_d10_an_unrecognized_item_goes_back_to_check_once_a_done_meal_used_it() -> None:
    """D10 (PIANO.md §0): bought Monday, eaten at Tuesday's dinner, needed again Friday →
    "Controlla" (rule 11: no "buy" without an answer; unanswered it is bought). A done meal
    before the purchase, a skipped meal or a "ce l'ho" after the meal leave it at home."""
    assert shopping.UNRECOGNIZED_RULE == "until_used_check"
    friday = meal(FRI, "orecchiette", GREENS)
    bought_mon = greens(ev("purchase", MON))
    assert bought_mon.status == "in_casa"

    used = build([meal(TUE, "orecchiette", GREENS), friday], [bought_mon])
    assert sections(used) == {GREENS_KEY: "check"}
    assert get(used, GREENS_KEY).label == "cime di rapa"

    same_day = build([meal(MON, "orecchiette", GREENS), friday], [bought_mon])
    assert sections(same_day) == {GREENS_KEY: "check"}  # the meal may follow the purchase

    cooked_today = meal(WED, "orecchiette", GREENS, when="lunch", cooked=True)
    assert sections(build([cooked_today, friday], [bought_mon])) == {GREENS_KEY: "check"}

    before = build([meal(MON, "orecchiette", GREENS), friday], [greens(ev("purchase", TUE))])
    skipped = build([meal(TUE, "orecchiette", GREENS, skipped=True), friday], [bought_mon])
    not_yet = build([meal(WED, "orecchiette", GREENS), friday], [bought_mon])  # not cooked
    answered = greens(ev("purchase", MON), ev("have", WED))
    have = build([meal(TUE, "orecchiette", GREENS), friday], [answered])
    for result in (before, skipped, not_yet, have):
        assert sections(result) == {}


def test_d10_a_q_b_line_is_the_same_item_as_the_line_with_a_quantity() -> None:
    """FIX-11: "cime di rapa (quanto basta)" is the item of "500 g di cime di rapa". One
    item in the list with both meals in "a cosa serve"; bought Monday, a done meal that
    wrote it without a quantity is a use (D10: back to "Controlla"), and a purchase
    checked off from the q.b. line is the pantry state of the line with a quantity."""
    to_taste: Row = ("cime di rapa (quanto basta)", None, None, None)
    both = build([meal(THU, "contorno", to_taste), meal(FRI, "orecchiette", GREENS)])
    item = get(both, GREENS_KEY)
    assert sections(both) == {GREENS_KEY: "buy"}
    assert (item.label, shown(item.quantity), [u.to_taste for u in item.uses]) == (
        "cime di rapa",
        [("about", 500.0, "g")],
        [True, False],
    )

    friday = meal(FRI, "orecchiette", GREENS)
    bought_mon = greens(ev("purchase", MON))
    assert sections(build([meal(TUE, "contorno", to_taste), friday], [bought_mon])) == {
        GREENS_KEY: "check"
    }
    assert sections(build([meal(FRI, "contorno", to_taste)], [bought_mon])) == {}


def test_d10_an_unrecognized_item_aligned_before_the_plan_window_is_checked() -> None:
    """The service reads the plan of ``plan_window`` only: an item bought before it may
    have been used by meals the list never saw, so it is not trusted (in doubt, check)."""
    first, last = shopping.plan_window(WED)
    assert (first, last) == (WED - timedelta(days=shopping.UNRECOGNIZED_LOOKBACK_DAYS), SUN)
    friday = [meal(FRI, "orecchiette", GREENS)]
    inside = greens(ev("purchase", first), shelf_life=365)
    outside = greens(ev("purchase", first - timedelta(days=1)), shelf_life=365)
    assert (inside.status, outside.status) == ("in_casa", "in_casa")
    assert sections(build(friday, [inside])) == {}
    assert sections(build(friday, [outside])) == {GREENS_KEY: "check"}


def test_d10_is_changed_in_one_place(monkeypatch: pytest.MonkeyPatch) -> None:
    bought_tue = greens(ev("purchase", TUE), kind="long_life")
    used = [meal(TUE, "orecchiette", GREENS), meal(FRI, "orecchiette", GREENS)]
    unused = [meal(FRI, "orecchiette", GREENS)]

    monkeypatch.setattr(shopping, "UNRECOGNIZED_RULE", "until_used_buy")
    assert sections(build(used, [bought_tue])) == {GREENS_KEY: "buy"}
    assert sections(build(unused, [bought_tue])) == {}

    monkeypatch.setattr(shopping, "UNRECOGNIZED_RULE", "always_buy")  # PIANO.md §4.6 literally
    assert sections(build(unused, [bought_tue])) == {GREENS_KEY: "buy"}
    assert sections(build(unused, [bought_tue], cart=[GREENS_KEY])) == {GREENS_KEY: "cart"}


def test_to_taste_lines_add_no_quantity_and_follow_the_pantry() -> None:
    salt_qb: Row = ("sale q.b.", None, None, "salt")
    oil_qb: Row = ("olio q.b.", None, None, "olive_oil")
    pinch: Row = ("un pizzico di pepe", 1, "pinch", "black_pepper")
    meals = [meal(THU, "pasta", salt_qb, oil_qb, pinch)]

    in_casa = [
        state("salt", ev("purchase", TUE, 1000)),
        state("olive_oil", ev("purchase", TUE, 1000)),
        state("black_pepper", ev("purchase", TUE, 50)),
    ]
    assert sections(build(meals, in_casa)) == {}

    mixed = [
        state("salt", ev("purchase", MON, 1000), ev("finished", TUE)),
        state("olive_oil", ev("purchase", WED - timedelta(days=40), 1000)),  # low confidence
        state("black_pepper", ev("purchase", TUE, 50)),
    ]
    result = build(meals, mixed)
    assert sections(result) == {"salt": "buy", "olive_oil": "check"}
    assert get(result, "salt").quantity == ()
    assert get(result, "salt").needed == ()
    assert get(result, "salt").need_amount is None


def test_to_taste_lines_never_seen_follow_d3() -> None:
    meals = [
        meal(
            THU,
            "pasta",
            ("sale q.b.", None, None, "salt"),
            ("prezzemolo q.b.", None, None, "parsley"),
        )
    ]
    assert sections(build(meals)) == {"salt": "check", "parsley": "buy"}


def test_water_is_never_in_the_list_from_the_plan() -> None:
    assert {"water"} == NEVER_SHOPPED
    meals = [meal(THU, "brodo", ("1 l di acqua", 1000, "ml", "water"))]
    finished_water = state("water", ev("purchase", MON, 1000), ev("finished", TUE), is_stock=True)
    assert sections(build(meals, [finished_water])) == {}
    manual = ManualItem(1, "acqua frizzante", "water", "drinks")
    assert sections(build(meals, [finished_water], [manual])) == {"water": "buy"}


def test_an_unconvertible_part_of_the_need_makes_enough_uncertain() -> None:
    meals = [
        meal(WED, "pasta", ("50 g di parmigiano", 50, "g", "parmigiano_reggiano")),
        meal(FRI, "zuppa", ("2 cucchiai di parmigiano", 2, "tbsp", "parmigiano_reggiano")),
    ]
    plenty = state("parmigiano_reggiano", ev("purchase", TUE, 300))
    assert sections(build(meals, [plenty])) == {"parmigiano_reggiano": "check"}
    only_grams = [meals[0]]
    assert sections(build(only_grams, [plenty])) == {}


def test_have_on_an_unconvertible_need_removes_the_item_until_a_use() -> None:
    """FIX-17: "ce l'ho" answers for the whole need, also the part in spoons (§4.7: the
    answer takes the item out of "Controlla"); a meal that uses it brings the doubt back."""
    meals = [meal(FRI, "sugo", ("1 cucchiaio di concentrato", 1, "tbsp", "tomato_paste"))]
    bought = [ev("purchase", MON - timedelta(days=1), 200)]
    assert sections(build(meals, [state("tomato_paste", *bought)])) == {"tomato_paste": "check"}
    have = [*bought, Event("have", WED, None, "check")]
    assert sections(build(meals, [state("tomato_paste", *have)])) == {}
    used = state("tomato_paste", *have, uses=[Use(WED, None)], today=THU)
    assert sections(build(meals, [used], today=THU)) == {"tomato_paste": "check"}


# --- stock products (always in the list when running low or finished) -----------------


def test_stock_running_low_or_finished_is_to_buy_even_without_meals() -> None:
    low = state("olive_oil", ev("purchase", MON, 1000), ev("running_low", TUE), is_stock=True)
    finished = state("coffee", ev("purchase", MON, 250), ev("finished", TUE), is_stock=True)
    ok = state("salt", ev("purchase", TUE, 1000), is_stock=True)
    not_stock = state("rice", ev("purchase", MON, 1000), ev("finished", TUE))
    result = build([], [low, finished, ok, not_stock])
    assert sections(result) == {"olive_oil": "buy", "coffee": "buy"}
    oil = get(result, "olive_oil")
    assert (oil.label, oil.aisle, oil.quantity, oil.prefill, oil.uses) == (
        "olio extravergine d'oliva",
        "pantry",
        (),
        None,
        (),
    )


def test_stock_with_its_purchase_rhythm_due_goes_to_check() -> None:
    purchases = [ev("purchase", WED - timedelta(days=d), 1000) for d in (30, 20, 10)]
    due = state("olive_oil", *purchases, is_stock=True)
    assert due.rhythm_due
    assert sections(build([], [due])) == {"olive_oil": "check"}


def test_a_doubtful_stock_goes_to_check_even_without_meals() -> None:
    """FIX-6 (§4.7, §4.8 rules 7 and 10): a stock with low confidence because of time, or
    never aligned, is checked even if no meal of the week uses it; a long-life product
    that is not a stock is not in the list without a meal. A trusted stock stays out."""
    old = [ev("purchase", WED - timedelta(days=40), 1000)]
    stale_stock = state("olive_oil", *old, is_stock=True)
    assert (stale_stock.status, stale_stock.confidence, stale_stock.rhythm_due) == (
        "ok",
        "low",
        False,
    )
    never_aligned = state("coffee", is_stock=True)
    assert never_aligned.status == "sconosciuto"
    stale_not_stock = state("rice", *old)
    recent = state("salt", ev("purchase", WED - timedelta(days=20), 1000), is_stock=True)
    assert recent.confidence == "medium"
    result = build([], [stale_stock, never_aligned, stale_not_stock, recent])
    assert sections(result) == {"olive_oil": "check", "coffee": "check"}


def test_a_stock_product_written_as_text_keeps_its_key() -> None:
    key = item_key(None, "Caffè del bar")
    low = estimate(
        Product(key, "long_life", True, "g", INITIAL_MARGIN, 365),
        [ev("purchase", MON, 500), ev("finished", TUE)],
        [],
        WED,
    )
    item = get(build([], [low]), key)
    assert (item.label, item.ingredient_id, item.aisle, item.section) == (
        key,
        None,
        FALLBACK_AISLE,
        "buy",
    )


def test_a_stock_product_needed_by_a_meal_is_one_item_with_its_uses() -> None:
    low = state("rice", ev("purchase", MON, 1000), ev("running_low", TUE), is_stock=True)
    result = rice_need(low)
    item = get(result, "rice")
    assert item.section == "buy"
    assert [u.recipe_title for u in item.uses] == ["risotto"]


# --- manual items ------------------------------------------------------------------------


def test_manual_items_are_always_to_buy() -> None:
    result = build(
        [],
        manual=[
            ManualItem(7, "Detersivo piatti", None, "household"),
            ManualItem(8, "latte", "milk", "dairy"),
        ],
    )
    assert sections(result) == {"detersivo piatti": "buy", "milk": "buy"}
    detergent = get(result, "detersivo piatti")
    assert (detergent.label, detergent.aisle, detergent.manual_ids) == (
        "Detersivo piatti",
        "household",
        (7,),
    )


def test_a_manual_item_joins_the_item_of_the_plan_with_the_same_key() -> None:
    enough = state("rice", ev("purchase", TUE, 1000))
    manual = [ManualItem(3, "riso", "rice", "pantry"), ManualItem(2, "Riso", "rice", "pantry")]
    result = build([meal(THU, "risotto", RICE_300)], [enough], manual)
    item = get(result, "rice")
    assert (item.section, item.label, item.manual_ids) == ("buy", "riso", (2, 3))
    assert [u.recipe_title for u in item.uses] == ["risotto"]
    assert sections(result) == {"rice": "buy"}


def test_a_manual_item_moves_a_check_item_to_buy() -> None:
    manual = [ManualItem(1, "riso", "rice", "pantry")]
    assert sections(build([meal(THU, "risotto", RICE_300)], manual=manual)) == {"rice": "buy"}


# --- cart and removing a recipe ----------------------------------------------------------


def test_ticked_items_stay_in_the_cart_even_without_a_need() -> None:
    result = build(
        [meal(THU, "torta", ZUCCHINI_400)],
        cart=["zucchini", "mozzarella", "detersivo"],
    )
    assert sections(result) == {"zucchini": "cart", "mozzarella": "cart", "detersivo": "cart"}
    assert [i.key for i in result.cart] == ["detersivo", "mozzarella", "zucchini"]
    assert result.items_to_buy == ()
    assert get(result, "mozzarella").label == "mozzarella"


def test_removing_a_recipe_removes_its_items_except_ticked_manual_or_shared() -> None:
    lasagne = meal(
        THU,
        "lasagne",
        ZUCCHINI_400,
        ("2 mozzarelle", 2, "piece", "mozzarella"),
        ("10 g basilico", 10, "g", "basil"),
        ("300 g pomodori", 300, "g", "tomato"),
    )
    salad = meal(FRI, "insalata", ("200 g pomodori", 200, "g", "tomato"))
    manual = [ManualItem(1, "basilico", "basil", "produce")]
    cart = ["mozzarella"]

    before = build([lasagne, salad], manual=manual, cart=cart)
    assert sections(before) == {
        "zucchini": "buy",
        "mozzarella": "cart",
        "basil": "buy",
        "tomato": "buy",
    }
    assert shown(get(before, "tomato").quantity) == [("about", 500.0, "g")]

    after = build([salad], manual=manual, cart=cart)
    assert sections(after) == {"mozzarella": "cart", "basil": "buy", "tomato": "buy"}
    tomato = get(after, "tomato")
    assert shown(tomato.quantity) == [("about", 200.0, "g")]
    assert [u.recipe_title for u in tomato.uses] == ["insalata"]
    assert get(after, "basil").uses == ()


# --- aisles, "Controlla" on top, items to buy, stable keys -------------------------------


def test_items_are_grouped_by_aisle_in_the_users_order_and_overrides_are_kept() -> None:
    order = ("dairy", "produce", "pantry", "household", "other")
    finished_rice = state("rice", ev("purchase", MON, 1000), ev("finished", TUE))
    result = build(
        [
            meal(
                THU,
                "risotto",
                RICE_300,
                ZUCCHINI_400,
                ("1 mozzarella", 1, "piece", "mozzarella"),
                ("1 limone", 1, "piece", "lemon"),
                ("200 g di pecorino di fossa", 200, "g", None),
            )
        ],
        [finished_rice],
        [ManualItem(1, "spugne", None, "household"), ManualItem(2, "fiori", None, "garden")],
        overrides={"lemon": "pantry"},
        aisles=order,
    )
    assert [(g.aisle, [i.key for i in g.items]) for g in result.aisles] == [
        ("dairy", ["mozzarella"]),
        ("produce", ["zucchini"]),
        ("pantry", ["lemon", "rice"]),
        ("household", ["spugne"]),
        ("other", ["pecorino di fossa"]),
        ("garden", ["fiori"]),  # an aisle not in the order goes last, never lost
    ]
    assert all(isinstance(g, AisleGroup) for g in result.aisles)
    assert get(result, "lemon").aisle == "pantry"


def test_check_is_a_separate_section_and_counts_among_the_items_to_buy() -> None:
    result = build(
        [meal(THU, "risotto", RICE_300, ("1 l latte", 1000, "ml", "milk"), ZUCCHINI_400)],
        aisles=("produce", "dairy", "pantry"),
    )
    assert [i.key for i in result.check] == ["milk", "rice"]  # D3, in aisle order
    assert [i.key for i in result.to_buy] == ["zucchini"]
    assert [i.key for i in result.items_to_buy] == ["milk", "rice", "zucchini"]
    assert all(i.section == "check" for i in result.check)


def test_item_key_is_the_ingredient_id_or_the_normalized_text() -> None:
    assert item_key("rice", "riso") == "rice"
    assert item_key(None, "  Pomodorini   del PIENNOLO ") == "pomodorini del piennolo"
    manual = ManualItem(1, "Pomodorini del Piennolo")
    meals = [meal(THU, "sugo", ("400 g di pomodorini del piennolo", 400, "g", None))]
    result = build(meals, manual=[manual])
    assert sections(result) == {"pomodorini del piennolo": "buy"}
    assert get(result, "pomodorini del piennolo").manual_ids == (1,)


def test_plan_need_sums_every_given_meal() -> None:
    meals = [meal(THU, "a", ZUCCHINI_400), meal(FRI, "b", ZUCCHINI_400)]
    (entry,) = plan_need(meals, CATALOG)
    assert entry.amounts[0].quantity == 800.0


def test_quantity_kinds_are_the_t08_ones() -> None:
    item = get(build([meal(THU, "torta", ZUCCHINI_400)]), "zucchini")
    assert item.quantity[0].kind is QuantityKind.ABOUT


# --- property: in doubt the item goes to "Controlla" or to buy, it never disappears -----

IDS = ("zucchini", "basil", "egg", "rice", "olive_oil", "salt", "mozzarella", "garlic", "water")
UNRECOGNIZED = ("pomodorini del piennolo", "erbette di campo")
UNITS = (None, "g", "ml", "piece", "tbsp", "pinch", "bunch")

rows = st.tuples(
    st.sampled_from(IDS + UNRECOGNIZED),
    st.one_of(st.none(), st.floats(min_value=0.5, max_value=2000, allow_nan=False)),
    st.sampled_from(UNITS),
    st.booleans(),
)
meals_strategy = st.lists(
    st.tuples(
        st.integers(min_value=-3, max_value=10),  # days from WED
        st.sampled_from(("recipe", "recipe", "recipe", "leftover", "free")),
        st.lists(rows, min_size=1, max_size=5),
        st.integers(min_value=1, max_value=6),
        st.integers(min_value=1, max_value=6),
        st.booleans(),
        st.booleans(),
    ),
    max_size=6,
)
states_strategy = st.dictionaries(
    st.sampled_from((*IDS, *UNRECOGNIZED, "coffee")),
    st.tuples(
        st.sampled_from(("fresh", "long_life")),
        st.booleans(),
        st.one_of(st.none(), st.floats(min_value=0, max_value=3000, allow_nan=False)),
        st.sampled_from(("high", "medium", "low")),
        st.sampled_from(("in_casa", "incerto", "finito", "sconosciuto", "ok", "basso")),
        st.sampled_from((None, "to_buy", "finished")),
        st.sampled_from(("ok", "running_low", "finished")),
        st.booleans(),
    ),
    max_size=8,
)


def _planned(
    raw: list[
        tuple[int, str, list[tuple[str, float | None, str | None, bool]], int, int, bool, bool]
    ],
) -> list[PlannedMeal]:
    out: list[PlannedMeal] = []
    for slot_id, (offset, kind, lines, recipe_servings, servings, skipped, cooked) in enumerate(
        raw, start=1
    ):
        parsed = tuple(
            ParsedLine(
                name if name in UNRECOGNIZED else name.replace("_", " "),
                quantity,
                unit if quantity is not None else None,
                None if name in UNRECOGNIZED else name,
                "" if quantity is not None else "q.b.",
                optional,
            )
            for name, quantity, unit, optional in lines
        )
        out.append(
            PlannedMeal(
                slot_id,
                WED + timedelta(days=offset),
                "dinner",
                kind,
                f"r{slot_id}",
                recipe_servings,
                servings,
                parsed,
                skipped,
                cooked,
            )
        )
    return out


def _states(
    raw: dict[str, tuple[str, bool, float | None, str, str, str | None, str, bool]],
) -> dict[str, PantryState]:
    out: dict[str, PantryState] = {}
    for key, (kind, is_stock, amount, confidence, status, answer, stock_state, due) in raw.items():
        out[key] = PantryState(
            item_key=key,
            kind="fresh" if kind == "fresh" else "long_life",
            is_stock=is_stock,
            amount=amount,
            confidence=confidence,  # type: ignore[arg-type]
            status=status,  # type: ignore[arg-type]
            answer=answer,  # type: ignore[arg-type]
            stock_state=stock_state,  # type: ignore[arg-type]
            rhythm_due=due,
        )
    return out


def _unsure(state: PantryState | None) -> bool:
    return (
        state is None
        or state.status not in ("in_casa", "ok")
        or state.confidence == "low"
        or state.answer is not None
    )


@settings(max_examples=300, deadline=None)
@given(
    meals_strategy,
    states_strategy,
    st.lists(st.sampled_from((*IDS, "spugne")), max_size=3),
    st.lists(st.sampled_from(IDS + UNRECOGNIZED), max_size=3),
)
def test_property_in_doubt_an_item_goes_to_check_or_buy_and_never_disappears(
    raw_meals: list[
        tuple[int, str, list[tuple[str, float | None, str | None, bool]], int, int, bool, bool]
    ],
    raw_states: dict[str, tuple[str, bool, float | None, str, str, str | None, str, bool]],
    manual_keys: list[str],
    cart: list[str],
) -> None:
    meals = _planned(raw_meals)
    states = _states(raw_states)
    manual = [
        ManualItem(n, key, key if CATALOG.get(key) else None) for n, key in enumerate(manual_keys)
    ]
    result = build_list(
        meals, states, manual, WED, catalog=CATALOG, aisle_order=DEFAULT_AISLES, cart=set(cart)
    )
    listed = sections(result)  # also: every key at most once

    need = plan_need(meals_in_horizon(meals, WED), CATALOG)
    for entry in need:
        if entry.ingredient_id in NEVER_SHOPPED:
            continue
        if _unsure(states.get(entry.key)):
            assert listed.get(entry.key) in ("check", "buy", "cart"), (entry, states.get(entry.key))

    # Nothing comes from nowhere: every item is needed, a stock product, manual or ticked.
    allowed = (
        {e.key for e in need if e.ingredient_id not in NEVER_SHOPPED}
        | {k for k, s in states.items() if s.is_stock and k not in NEVER_SHOPPED}
        | {m.key for m in manual}
        | set(cart)
    )
    assert set(listed) <= allowed
    for key in {m.key for m in manual} - set(cart):
        assert listed[key] == "buy"
    for key in cart:
        assert listed[key] == "cart"
    assert result.items_to_buy == result.check + result.to_buy
    assert all(i.section == "buy" for i in result.to_buy)


@settings(max_examples=150, deadline=None)
@given(meals_strategy, states_strategy, st.integers(min_value=0, max_value=5))
def test_property_removing_a_meal_never_adds_an_item(
    raw_meals: list[
        tuple[int, str, list[tuple[str, float | None, str | None, bool]], int, int, bool, bool]
    ],
    raw_states: dict[str, tuple[str, bool, float | None, str, str, str | None, str, bool]],
    index: int,
) -> None:
    meals = _planned(raw_meals)
    states = _states(raw_states)
    full = build_list(meals, states, (), WED, catalog=CATALOG, aisle_order=DEFAULT_AISLES)
    fewer = [m for n, m in enumerate(meals) if n != index]
    after = build_list(fewer, states, (), WED, catalog=CATALOG, aisle_order=DEFAULT_AISLES)
    assert set(sections(after)) <= set(sections(full))
