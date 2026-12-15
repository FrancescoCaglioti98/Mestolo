"""Pantry on the database (T31, PIANO.md §4.8): products, events, the uses of the plan.

Thin layer: it reads ``pantry_product``, ``pantry_event``, the plan slots and the
catalog, builds the inputs of the pure domain (``app.domain.pantry`` for the estimate,
``app.domain.pantry_uses`` for the uses of the done meals and the need until Sunday)
and writes events. **No estimate rule lives here.** The API is ``app.api.pantry``; the
contract is in ``docs/API.md`` ("Dispensa").

- Events are read up to the client's ``today`` (their local day, in the server's time
  zone): the state is the state of ``today``. A new event is dated on the client's
  ``today`` with the server's time of day (``event_time``).
- The uses are derived from the plan at every read: marking a meal "saltato" restores
  the estimate by itself, removing it lowers it again (no event to undo). Past meals of
  a deleted recipe keep counting (FIX-8: ``session.get(Recipe, …)``).
- A done meal counts with its recipe as it was when it was cooked (D11, FIX-12): the
  versions kept in ``meal_dose`` before a change (``recipe_lines.past_doses``) go to
  ``pantry_uses.meal_uses``, which decides which one counts. The need until Sunday
  always uses the current recipe.
- An ignored meal card (T50) makes the fresh products it showed "incerto": synthetic
  ``fresh_uncertain`` events, never stored, merged with the real ones at every read
  (``_ignored_cards``, rule in ``app.domain.cards``).
- Other tasks use ``pantry_states`` (T41, T50, T51), ``record_event``, ``undo_event``
  (every "Annulla" of an event, FIX-14) and ``ensure_product`` (T41, T50, T51),
  ``needs_until_sunday`` (T41, T51), ``planned_meals`` (T41).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, cast

import sqlalchemy as sa
from sqlmodel import Session, col, select

from app.domain import cards as cards_domain
from app.domain import pantry as domain
from app.domain import pantry_uses as uses_domain
from app.domain.catalog import Catalog, Ingredient, normalize
from app.domain.pantry import Event, EventSource, EventType, Kind, PantryState, Unit
from app.domain.pantry_uses import StoredProduct
from app.domain.shopping import NEVER_SHOPPED, PlannedMeal, convert, horizon, item_key
from app.domain.types import ParsedLine
from app.models.cooking import CookingSession
from app.models.enums import SlotKind
from app.models.pantry import PantryEvent, PantryProduct
from app.models.plan import MealSlot
from app.models.recipes import Recipe, RecipeIngredient
from app.models.settings import Setting
from app.services import cooking_state
from app.services.card_state import card_meals
from app.services.catalog import get_catalog
from app.services.recipe_lines import parsed_line, past_doses

#: ``setting`` row that remembers the stock proposal was closed ("Fatto").
PROPOSAL_CLOSED_KEY = "internal.pantry_stock_proposal_closed"
#: Answers that teach the margin (rule 4): the service calibrates before saving them.
CALIBRATING: frozenset[EventType] = frozenset(
    {"have", "enough", "to_buy", "finished", "fresh_finished"}
)
#: Answers that bring the need until Sunday as their amount (rule 5).
NEED_ANSWERS: frozenset[EventType] = frozenset({"have", "enough"})
#: A "finished" answer: the product is gone, its expiry date with it.
FINISHED_ANSWERS: frozenset[EventType] = frozenset({"finished", "fresh_finished"})
#: Units of a quantity typed by the user: the product units plus usual packs.
QuantityUnit = Literal["g", "ml", "piece", "pack"]


class PantryError(Exception):
    """An error of the pantry for the API: HTTP status, code and params."""

    def __init__(self, code: str, params: Mapping[str, object], *, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.params = dict(params)
        self.status = status


def _not_found(key: str) -> PantryError:
    return PantryError("pantry_product_not_found", {"key": key}, status=404)


# --- time ------------------------------------------------------------------------------


def local_day(at: dt.datetime) -> dt.date:
    """The day of a stored datetime in the server's time zone (``TZ`` of the container)."""
    return at.astimezone().date()


def event_time(today: dt.date) -> dt.datetime:
    """When a new event happens: the client's ``today`` at the server's local time of day.

    In normal use it is "now"; with a fake browser clock (E2E) the event falls on the
    client's day, which is the only day the client and the estimate reason about.
    """
    now = dt.datetime.now().astimezone()
    return dt.datetime.combine(today, now.time()).astimezone()


# --- products --------------------------------------------------------------------------


def _ingredient(catalog: Catalog, key: str) -> Ingredient | None:
    return catalog.get(key)


def get_product(session: Session, key: str) -> PantryProduct | None:
    return session.exec(select(PantryProduct).where(PantryProduct.item_key == key)).first()


def ensure_product(
    session: Session, catalog: Catalog, key: str, *, unit: Unit | None = None
) -> PantryProduct:
    """The row of ``key``, created if missing (not committed).

    A catalog id takes kind and unit from the catalog; any other key is a product known
    by its text (``TEXT_PRODUCT_KIND``, unit ``unit`` or ``piece``). ``margin`` starts at
    ``INITIAL_MARGIN``.
    """
    row = get_product(session, key)
    if row is not None:
        return row
    row = _new_product(catalog, key, unit)
    session.add(row)
    session.flush()
    return row


def _new_product(catalog: Catalog, key: str, unit: Unit | None) -> PantryProduct:
    ingredient = _ingredient(catalog, key)
    if ingredient is not None:
        kind, product_unit = ingredient.kind, ingredient.default_unit
    else:
        kind, product_unit = domain.TEXT_PRODUCT_KIND, unit or "piece"
    return PantryProduct(
        item_key=key, kind=kind, unit=product_unit, is_stock=False, margin=domain.INITIAL_MARGIN
    )


def _fields(row: PantryProduct) -> tuple[object, ...]:
    return (row.kind, row.unit, row.is_stock, row.margin, row.expires_on)


def _stored(row: PantryProduct) -> StoredProduct:
    return StoredProduct(
        item_key=row.item_key,
        kind=cast(Kind, row.kind),
        is_stock=row.is_stock,
        unit=cast(Unit, row.unit),
        margin=row.margin,
        expires_on=row.expires_on,
    )


def domain_product(row: PantryProduct, catalog: Catalog) -> domain.Product:
    ingredient = _ingredient(catalog, row.item_key)
    stored = _stored(row)
    if ingredient is None:
        return uses_domain.text_product(stored)
    return uses_domain.catalog_product(stored, ingredient)


# --- events and plan -------------------------------------------------------------------


def _events(
    session: Session, today: dt.date, keys: Iterable[str] | None = None
) -> dict[str, list[Event]]:
    """Events up to ``today`` (local day), by product, in time order."""
    # Plain columns, not ORM objects: a year of use is thousands of events and loading
    # them as objects took about three times as long (T60, ``make perf``).
    statement = sa.select(
        col(PantryEvent.item_key),
        col(PantryEvent.type),
        col(PantryEvent.at),
        col(PantryEvent.amount),
        col(PantryEvent.source),
    ).order_by(col(PantryEvent.at), col(PantryEvent.id))
    if keys is not None:
        statement = statement.where(col(PantryEvent.item_key).in_(list(keys)))
    found: dict[str, list[Event]] = {}
    for key, type_, at, amount, source in session.connection().execute(statement):
        on = local_day(at)
        if on > today:
            continue
        found.setdefault(key, []).append(
            Event(
                type=cast(EventType, type_),
                on=on,
                amount=amount,
                source=cast(EventSource, source),
            )
        )
    return found


def _recipes_with_lines(
    session: Session, ids: set[int]
) -> dict[int, tuple[Recipe, tuple[ParsedLine, ...]]]:
    """The recipes ``ids`` (deleted ones too) with their lines in order: two queries for
    all of them (T60: a year of meals reads hundreds of recipes)."""
    if not ids:
        return {}
    found = {
        recipe.id: recipe
        for recipe in session.exec(select(Recipe).where(col(Recipe.id).in_(ids)))
        if recipe.id is not None
    }
    lines: dict[int, list[ParsedLine]] = {recipe_id: [] for recipe_id in found}
    rows = select(RecipeIngredient).where(col(RecipeIngredient.recipe_id).in_(list(found)))
    ordered = rows.order_by(col(RecipeIngredient.recipe_id), col(RecipeIngredient.position))
    for row in session.exec(ordered):
        lines[row.recipe_id].append(parsed_line(row))
    return {key: (recipe, tuple(lines[key])) for key, recipe in found.items()}


def _planned_meals(session: Session, start: dt.date, end: dt.date) -> list[PlannedMeal]:
    """The ``recipe`` slots from ``start`` to ``end`` with their recipe lines.

    A deleted recipe is read anyway (FIX-8): its past meals still used the products.
    """
    statement = select(MealSlot).where(
        col(MealSlot.date) >= start,
        col(MealSlot.date) <= end,
        MealSlot.kind == SlotKind.RECIPE.value,
        col(MealSlot.recipe_id).is_not(None),
    )
    slots = list(session.exec(statement))
    recipes = _recipes_with_lines(session, {slot.recipe_id for slot in slots if slot.recipe_id})
    meals: list[PlannedMeal] = []
    for slot in slots:
        assert slot.id is not None and slot.recipe_id is not None
        found = recipes.get(slot.recipe_id)
        if found is None:
            continue
        recipe, lines = found
        meals.append(
            PlannedMeal(
                slot_id=slot.id,
                on=slot.date,
                meal=slot.meal,
                kind=slot.kind,
                recipe_title=recipe.title,
                recipe_servings=max(1, recipe.servings),
                servings=max(1, slot.servings),
                lines=lines,
                skipped=slot.skipped,
                cooked=slot.cooked_at is not None,
            )
        )
    return meals


def planned_meals(session: Session, start: dt.date, end: dt.date) -> list[PlannedMeal]:
    """The ``recipe`` slots from ``start`` to ``end`` with their **current** recipe lines
    (T41: the slots of ``shopping.plan_window`` for ``build_list``)."""
    return _planned_meals(session, start, end)


def _cooking_meals(
    session: Session, start: dt.date, today: dt.date
) -> list[tuple[CookingSession, PlannedMeal]]:
    """Off-plan cooking ("Cucina ora" on a recipe not in the plan, PIANO.md §4.10, T52).

    The ``cooking_session`` rows from ``start`` to ``today``, each as a done
    ``PlannedMeal`` with the dose it used (servings cooked, the recipe as it was, D11);
    ``pantry_uses`` counts them with ``source="cooking"``. A meal of the plan cooked
    with the cooking mode needs nothing here: its ``cooked_at`` makes it done.
    """
    return [
        (row, cooking_state.planned_meal(session, row))
        for row in cooking_state.sessions(session, start, today)
    ]


def _recipe_of(session: Session, meals: Sequence[PlannedMeal]) -> dict[int, int]:
    """Slot id → its current recipe id, for ``meals`` (to match the kept versions)."""
    ids = [meal.slot_id for meal in meals]
    if not ids:
        return {}
    statement = select(MealSlot.id, MealSlot.recipe_id).where(col(MealSlot.id).in_(ids))
    return {
        slot_id: recipe_id
        for slot_id, recipe_id in session.exec(statement)
        if slot_id is not None and recipe_id is not None
    }


@dataclass(frozen=True, slots=True)
class _Reading:
    """Everything the estimate of some products needs, read once."""

    events: dict[str, list[Event]]
    uses: dict[str, tuple[domain.Use, ...]]
    needs: dict[str, float | None]


def _read(session: Session, today: dt.date, keys: Iterable[str] | None = None) -> _Reading:
    catalog = get_catalog()
    events = _events(session, today, keys)
    first_day = min((e[0].on for e in events.values() if e), default=today)
    sunday = horizon(today)[1]
    meals = _planned_meals(session, min(first_day, today), sunday)
    cooked = _cooking_meals(session, first_day, today)
    recipe_of = _recipe_of(session, meals)
    kept = past_doses(session, recipe_of)
    by_meal = uses_domain.uses_by_meal(meals, today, catalog, past_doses=kept)
    uses = uses_domain.join_meal_uses(by_meal, today, catalog, cooking=[meal for _, meal in cooked])
    ignored = _ignored_cards(session, today, meals, by_meal, recipe_of, events, uses)
    ignored_cooking = _ignored_cooking_cards(session, today, cooked, events, uses)
    return _Reading(
        events=cards_domain.merge_events(events, _joined(ignored, ignored_cooking)),
        uses=uses,
        needs=uses_domain.horizon_needs(meals, today, catalog),
    )


def _ignored_cards(
    session: Session,
    today: dt.date,
    meals: Sequence[PlannedMeal],
    by_meal: Mapping[int, Mapping[str, Sequence[domain.Use]]],
    recipe_of: Mapping[int, int],
    events: Mapping[str, Sequence[Event]],
    uses: Mapping[str, Sequence[domain.Use]],
) -> dict[str, tuple[Event, ...]]:
    """Synthetic ``fresh_uncertain`` events of the ignored meal cards (T50, PIANO.md §4.8
    rule 8): never stored, the rule is ``app.domain.cards.ignored_card_events``."""
    done = [m for m in meals if m.slot_id in by_meal]
    if not done:
        return {}
    cards = card_meals(
        session, ((m.slot_id, m.on, m.kind, m.skipped, m.cooked) for m in done), recipe_of
    )
    return _ignored_events(session, today, cards, by_meal, events, uses)


def _ignored_cooking_cards(
    session: Session,
    today: dt.date,
    cooked: Sequence[tuple[CookingSession, PlannedMeal]],
    events: Mapping[str, Sequence[Event]],
    uses: Mapping[str, Sequence[domain.Use]],
) -> dict[str, tuple[Event, ...]]:
    """The same for the final cards of the cookings outside the plan (T52): a final card
    left without a verdict makes the fresh products it showed "incerto" like a meal card
    (the session ids are a separate id space: a call of their own)."""
    if not cooked:
        return {}
    by_meal = uses_domain.uses_by_meal([meal for _, meal in cooked], today, get_catalog())
    cards = [cooking_state.card_meal(row) for row, _ in cooked]
    return _ignored_events(session, today, cards, by_meal, events, uses)


def _ignored_events(
    session: Session,
    today: dt.date,
    cards: Sequence[cards_domain.CardMeal],
    by_meal: Mapping[int, Mapping[str, Sequence[domain.Use]]],
    events: Mapping[str, Sequence[Event]],
    uses: Mapping[str, Sequence[domain.Use]],
) -> dict[str, tuple[Event, ...]]:
    keys = {key for uses_of in by_meal.values() for key in uses_of}
    if not cards or not keys:
        return {}
    rows = session.exec(select(PantryProduct).where(col(PantryProduct.item_key).in_(keys)))
    catalog = get_catalog()
    products = {row.item_key: domain_product(row, catalog) for row in rows}
    return cards_domain.ignored_card_events(
        cards,
        {slot_id: tuple(uses_of) for slot_id, uses_of in by_meal.items()},
        products,
        events,
        uses,
        today,
    )


def _joined(*synthetic: Mapping[str, Sequence[Event]]) -> dict[str, tuple[Event, ...]]:
    """Synthetic events of several kinds of cards, by product, without duplicates."""
    found: dict[str, list[Event]] = {}
    for items in synthetic:
        for key, extra in items.items():
            found.setdefault(key, []).extend(extra)
    return {key: tuple(dict.fromkeys(items)) for key, items in found.items()}


def _estimate(row: PantryProduct, reading: _Reading, today: dt.date) -> PantryState:
    return domain.estimate(
        domain_product(row, get_catalog()),
        reading.events.get(row.item_key, []),
        reading.uses.get(row.item_key, ()),
        today,
    )


# --- reading ---------------------------------------------------------------------------


def all_products(session: Session) -> list[PantryProduct]:
    return list(session.exec(select(PantryProduct)).all())


def pantry_states(session: Session, today: dt.date) -> dict[str, PantryState]:
    """The estimate of **every** product of the pantry on ``today`` (T41, T50, T51)."""
    reading = _read(session, today)
    return {row.item_key: _estimate(row, reading, today) for row in all_products(session)}


def meal_products(
    session: Session, today: dt.date, start: dt.date, end: dt.date
) -> dict[int, tuple[str, ...]]:
    """Slot id → the products used by each **done** meal from ``start`` to ``end`` (the
    same uses as the estimate, D11 included): the fresh chips of the cards (T50)."""
    meals = _planned_meals(session, start, end)
    kept = past_doses(session, _recipe_of(session, meals))
    by_meal = uses_domain.uses_by_meal(meals, today, get_catalog(), past_doses=kept)
    return {slot_id: tuple(uses) for slot_id, uses in by_meal.items()}


def needs_until_sunday(session: Session, today: dt.date) -> dict[str, float | None]:
    """The need of the meals from ``today`` to Sunday, by product (product unit)."""
    sunday = horizon(today)[1]
    return uses_domain.horizon_needs(_planned_meals(session, today, sunday), today, get_catalog())


@dataclass(frozen=True, slots=True)
class ProductView:
    """A product with its estimate, ready for the API."""

    row: PantryProduct
    ingredient: Ingredient | None
    state: PantryState
    level: float | None
    expiring_soon: bool
    has_events: bool

    @property
    def tab(self) -> str:
        return uses_domain.tab_of(cast(Kind, self.row.kind), self.row.is_stock)


def _view(row: PantryProduct, reading: _Reading, today: dt.date) -> ProductView:
    catalog = get_catalog()
    product = domain_product(row, catalog)
    state = _estimate(row, reading, today)
    package = product.usual_package.amount if product.usual_package is not None else None
    return ProductView(
        row=row,
        ingredient=_ingredient(catalog, row.item_key),
        state=state,
        level=uses_domain.amount_level(state.amount, state.reference_amount, package),
        expiring_soon=domain.is_expiring_soon(product, today),
        has_events=bool(reading.events.get(row.item_key)),
    )


def read_pantry(session: Session, today: dt.date) -> list[ProductView]:
    """The products shown by the page: those with at least one event up to ``today``."""
    reading = _read(session, today)
    views = [_view(row, reading, today) for row in all_products(session)]
    return [view for view in views if view.has_events]


def read_product(session: Session, today: dt.date, key: str) -> ProductView:
    row = get_product(session, key)
    if row is None:
        raise _not_found(key)
    return _view(row, _read(session, today, [key]), today)


# --- quantities ------------------------------------------------------------------------


def product_amount(
    row: PantryProduct, catalog: Catalog, amount: float, unit: QuantityUnit
) -> float:
    """A typed quantity in the product unit (pieces, weight, usual packs), or an error."""
    ingredient = _ingredient(catalog, row.item_key)
    if unit == row.unit:
        return amount
    if ingredient is not None:
        if unit == "pack":
            package = ingredient.usual_package
            if package is not None and package.unit == row.unit and package.amount > 0:
                return amount * package.amount
        else:
            converted = convert(ingredient, amount, unit, row.unit)
            if converted is not None:
                return converted
    raise PantryError("quantity_not_convertible", {"unit": unit, "product_unit": row.unit})


# --- writing ---------------------------------------------------------------------------


def _require_product(session: Session, catalog: Catalog, key: str) -> PantryProduct:
    if get_product(session, key) is None and _ingredient(catalog, key) is None:
        raise _not_found(key)
    return ensure_product(session, catalog, key)


def record_event(
    session: Session,
    today: dt.date,
    key: str,
    type_: EventType,
    *,
    amount: float | None = None,
    source: EventSource = "manual",
) -> PantryProduct:
    """Write one event on ``today`` (commits) and return the product.

    ``have``/``enough`` carry the need until Sunday; the answers of ``CALIBRATING``
    calibrate the margin against the estimate before the answer (rule 4); a "finished"
    answer removes the expiry date. An event that changes the margin or the expiry date
    keeps their old values (``margin_before``, ``expires_on_before``) for ``undo_event``
    (FIX-14). A catalog id unknown to the pantry is created;
    any other unknown key raises ``PantryError`` (404).
    """
    catalog = get_catalog()
    row = _require_product(session, catalog, key)
    changes_row = type_ in CALIBRATING or type_ in FINISHED_ANSWERS
    margin_before, expires_on_before = row.margin, row.expires_on
    if type_ in NEED_ANSWERS or type_ in CALIBRATING:
        reading = _read(session, today, [key])
        need = reading.needs.get(key)
        if type_ in NEED_ANSWERS:
            amount = need
        if type_ in CALIBRATING:
            before = _estimate(row, reading, today)
            row.margin = domain.calibrate(row.margin, before.amount, type_, need)
    if type_ in FINISHED_ANSWERS:
        row.expires_on = None
    session.add(row)
    session.add(
        PantryEvent(
            item_key=key,
            type=type_,
            amount=None if amount is None else max(0.0, amount),
            at=event_time(today),
            source=source,
            margin_before=margin_before if changes_row else None,
            expires_on_before=expires_on_before if changes_row else None,
        )
    )
    session.commit()
    session.refresh(row)
    return row


def undo_event(session: Session, event: PantryEvent) -> None:
    """Remove ``event`` (not committed) and put back what it changed on the product.

    The "Annulla" of a card's "finito" (T50) and of a tick in the shopping list (T41):
    afterwards the pantry is as it was before the event (FIX-14). The expiry date comes
    back unless a new one was written since (the user's later date wins); the margin
    comes back only if no later event of the product followed (a later answer
    calibrated from it; a "finished" only raises the margin, so keeping it estimates
    less). A product left without events and with the fields of a new one (created by
    the event, as a tick creates a product the pantry never saw) is removed: the pantry
    does not know it again, as before.
    """
    row = get_product(session, event.item_key)
    if row is not None:
        if row.expires_on is None and event.expires_on_before is not None:
            row.expires_on = event.expires_on_before
        if event.margin_before is not None and not _other_events(session, event, later=True):
            row.margin = event.margin_before
        session.add(row)
        blank = _fields(row) == _fields(_new_product(get_catalog(), row.item_key, None))
        if blank and not _other_events(session, event, later=False):
            session.delete(row)
    session.delete(event)


def _other_events(session: Session, event: PantryEvent, *, later: bool) -> bool:
    """Another event of the product (``later``: one after ``event``)."""
    statement = select(PantryEvent.id).where(
        PantryEvent.item_key == event.item_key, PantryEvent.id != event.id
    )
    if later:
        statement = statement.where(
            (col(PantryEvent.at) > event.at)
            | ((col(PantryEvent.at) == event.at) & (col(PantryEvent.id) > cast(int, event.id)))
        )
    return session.exec(statement.limit(1)).first() is not None


@dataclass(frozen=True, slots=True)
class Quantity:
    amount: float
    unit: QuantityUnit


def resolve_new_product(
    catalog: Catalog, ingredient_id: str | None, label: str | None
) -> tuple[str, Ingredient | None]:
    """The key of an "Aggiungi": a catalog id, or the text (a catalog term if it is one)."""
    if ingredient_id is not None:
        ingredient = catalog.get(ingredient_id)
        if ingredient is None:
            raise PantryError("ingredient_not_found", {"id": ingredient_id}, status=404)
        return ingredient.id, ingredient
    assert label is not None
    found = catalog.lookup(label)
    if found is not None:
        return found.id, found
    return item_key(None, label), None


def add_product(
    session: Session,
    today: dt.date,
    *,
    ingredient_id: str | None,
    label: str | None,
    quantity: Quantity | None,
    expires_on: dt.date | None,
    source: EventSource,
) -> PantryProduct:
    """ "Aggiungi": the product (created if missing) gets a purchase event."""
    catalog = get_catalog()
    key, ingredient = resolve_new_product(catalog, ingredient_id, label)
    unit: Unit | None = None
    if ingredient is None and quantity is not None and quantity.unit != "pack":
        unit = quantity.unit
    row = ensure_product(session, catalog, key, unit=unit)
    amount = None
    if quantity is not None:
        try:
            amount = product_amount(row, catalog, quantity.amount, quantity.unit)
        except PantryError:
            session.rollback()
            raise
    if expires_on is not None:
        row.expires_on = expires_on
    session.add(row)
    session.commit()
    return record_event(session, today, key, "purchase", amount=amount, source=source)


def event_amount(session: Session, key: str, quantity: Quantity | None) -> float | None:
    """The amount of an event with a typed quantity (product created if a catalog id)."""
    if quantity is None:
        return None
    catalog = get_catalog()
    row = _require_product(session, catalog, key)
    try:
        return product_amount(row, catalog, quantity.amount, quantity.unit)
    except PantryError:
        session.rollback()
        raise


@dataclass(frozen=True, slots=True)
class ProductChanges:
    is_stock: bool | None = None
    kind: Kind | None = None
    expires_on: dt.date | None = None
    set_expiry: bool = False


def update_product(
    session: Session, today: dt.date, key: str, changes: ProductChanges
) -> PantryProduct:
    """The sheet's settings (kind, stock flag, expiry date): not an answer, so a doubt the
    product had keeps going until the next alignment (FIX-25): the rule is
    ``domain.attribute_change_doubt``, here only the estimates before and after it."""
    row = get_product(session, key)
    if row is None:
        raise _not_found(key)
    reading = _read(session, today, [key])
    before = _estimate(row, reading, today)
    if changes.is_stock is not None:
        row.is_stock = changes.is_stock
    if changes.kind is not None:
        row.kind = changes.kind
    if changes.set_expiry:
        row.expires_on = changes.expires_on
    session.add(row)
    # Read again: the ignored cards' events depend on the kind (``_ignored_events``).
    after = _estimate(row, _read(session, today, [key]), today)
    need = reading.needs.get(key, 0.0)  # 0: no meal needs it
    kept = domain.attribute_change_doubt(before, after, need, today)
    if kept is not None:
        session.add(
            PantryEvent(
                item_key=key,
                type=kept.type,
                amount=kept.amount,
                at=event_time(today),
                source=kept.source,
            )
        )
    session.commit()
    session.refresh(row)
    return row


# --- stock proposal --------------------------------------------------------------------


def proposal_closed(session: Session) -> bool:
    row = session.get(Setting, PROPOSAL_CLOSED_KEY)
    return row is not None and row.value is True


def close_proposal(session: Session) -> None:
    row = session.get(Setting, PROPOSAL_CLOSED_KEY)
    if row is None:
        session.add(Setting(key=PROPOSAL_CLOSED_KEY, value=True))
    else:
        row.value = True
        session.add(row)
    session.commit()


def proposal_items(session: Session, catalog: Catalog) -> list[Ingredient]:
    """The catalog's typical stock products that are not stock products yet, by name."""
    stock = {row.item_key for row in all_products(session) if row.is_stock}
    items = [
        ingredient
        for ingredient in catalog
        if ingredient.stock_candidate
        and ingredient.id not in stock
        and ingredient.id not in NEVER_SHOPPED
    ]
    return sorted(items, key=lambda i: (normalize(i.name_it), i.id))


def confirm_stock(session: Session, today: dt.date, ingredient_id: str) -> PantryProduct:
    """A typical stock product confirmed with one tap: stock + a "ce l'ho" (FIX-6)."""
    catalog = get_catalog()
    ingredient = catalog.get(ingredient_id)
    if ingredient is None:
        raise PantryError("ingredient_not_found", {"id": ingredient_id}, status=404)
    if not ingredient.stock_candidate:
        raise PantryError("not_a_stock_candidate", {"id": ingredient_id})
    row = ensure_product(session, catalog, ingredient.id)
    row.is_stock = True
    session.add(row)
    session.commit()
    return record_event(session, today, ingredient.id, "have")


def sort_views(views: Sequence[ProductView]) -> list[ProductView]:
    """Not finished first, then finished; by Italian name (accents and case ignored)."""

    def name(view: ProductView) -> str:
        return normalize(view.ingredient.name_it if view.ingredient else view.row.item_key)

    return sorted(views, key=lambda v: (v.state.status == "finito", name(v), v.row.item_key))
