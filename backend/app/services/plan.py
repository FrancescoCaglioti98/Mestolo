"""Weekly plan on the database (T20, PIANO.md §4.5): slots, leftovers, copy of a week.

Thin layer around the pure rules of ``app.domain.plan``, ``app.domain.leftovers`` and
``app.domain.recipes.is_done``. The API is ``app.api.plan``; the contract is in
``docs/API.md`` ("Piano").

- The 14 rows of a week always exist: every reading creates the missing ones
  (``ensure_slots``, ``INSERT … ON CONFLICT DO NOTHING``, safe with concurrent
  requests), empty, with people = servings = ``household_size``.
- "Done" is derived with the client's ``today``; nothing but ``cooked_at`` (written by
  the cooking mode, T52) is stored.
- A leftover slot stores the recipe of its origin when it is linked: when the origin
  changes, the leftover is flagged (``leftover_issue``), never emptied.
- Recipes are assigned only if they are in the recipe book (``load_recipe``); past
  meals keep showing a deleted recipe (FIX-8, read with ``session.get``).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import func
from sqlalchemy.dialects.sqlite import insert
from sqlmodel import Session, col, select

from app.domain import leftovers as lo
from app.domain import plan as rules
from app.domain.plan import MealKey, PlanSlot
from app.domain.recipes import MealRecord, is_done
from app.models.enums import SlotKind
from app.models.plan import MealSlot
from app.models.recipes import Recipe
from app.services.recipes import load_recipe
from app.services.settings import read_settings


class PlanError(Exception):
    """An error of the plan for the API: HTTP status, code and params."""

    def __init__(
        self, code: str, params: Mapping[str, object] | None = None, *, status: int = 400
    ) -> None:
        super().__init__(code)
        self.code = code
        self.params = dict(params or {})
        self.status = status


def _not_found(slot_id: int) -> PlanError:
    return PlanError("slot_not_found", {"id": slot_id}, status=404)


def _recipe_not_found(recipe_id: int) -> PlanError:
    return PlanError("recipe_not_found", {"id": recipe_id}, status=404)


# --- rows ------------------------------------------------------------------------------


def plan_slot(slot: MealSlot) -> PlanSlot:
    """A row in the shape of the domain."""
    assert slot.id is not None
    return PlanSlot(
        id=slot.id,
        on=slot.date,
        meal=slot.meal,
        kind=slot.kind,
        recipe_id=slot.recipe_id,
        leftover_of=slot.leftover_of_slot_id,
        people=slot.people,
        servings=slot.servings,
        skipped=slot.skipped,
    )


def meal_record(slot: MealSlot) -> MealRecord:
    return MealRecord(
        on=slot.date, kind=slot.kind, skipped=slot.skipped, cooked=slot.cooked_at is not None
    )


def ensure_slots(session: Session, start: dt.date, end: dt.date) -> None:
    """Create the missing lunch and dinner rows from ``start`` to ``end`` (included)."""
    keys = rules.meal_keys(start, end)
    if not keys:
        return
    people = read_settings(session).household_size
    rows = [
        {
            "date": key.on,
            "meal": key.meal,
            "kind": SlotKind.EMPTY.value,
            "people": people,
            "servings": people,
            "skipped": False,
            "guest_names": [],
            "draft_reasons": [],
            "draft_rejected": [],
        }
        for key in keys
    ]
    statement = insert(MealSlot).values(rows).on_conflict_do_nothing()
    session.connection().execute(statement)
    session.commit()


def slots_between(session: Session, start: dt.date, end: dt.date) -> list[MealSlot]:
    """The rows from ``start`` to ``end`` (included), in plan order."""
    statement = select(MealSlot).where(col(MealSlot.date) >= start, col(MealSlot.date) <= end)
    rows = list(session.exec(statement).all())
    return sorted(rows, key=lambda s: MealKey(s.date, s.meal).order())


def read_slots(session: Session, start: dt.date, end: dt.date) -> list[MealSlot]:
    """The 2 rows per day from ``start`` to ``end``, created if missing."""
    ensure_slots(session, start, end)
    return slots_between(session, start, end)


def get_slot(session: Session, slot_id: int) -> MealSlot:
    slot = session.get(MealSlot, slot_id)
    if slot is None:
        raise _not_found(slot_id)
    return slot


def _slot_at(session: Session, key: MealKey) -> MealSlot:
    ensure_slots(session, key.on, key.on)
    statement = select(MealSlot).where(MealSlot.date == key.on, MealSlot.meal == key.meal)
    return session.exec(statement).one()


def _by_ids(session: Session, ids: Iterable[int]) -> list[MealSlot]:
    wanted = set(ids)
    if not wanted:
        return []
    return list(session.exec(select(MealSlot).where(col(MealSlot.id).in_(wanted))).all())


def _linked_to(session: Session, origin_ids: Iterable[int]) -> list[MealSlot]:
    wanted = set(origin_ids)
    if not wanted:
        return []
    statement = select(MealSlot).where(
        MealSlot.kind == SlotKind.LEFTOVER, col(MealSlot.leftover_of_slot_id).in_(wanted)
    )
    return list(session.exec(statement).all())


def _recipes(session: Session, ids: Iterable[int | None]) -> dict[int, Recipe]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = session.exec(select(Recipe).where(col(Recipe.id).in_(wanted))).all()
    return {r.id: r for r in rows if r.id is not None}


# --- reading ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LeftoversView:
    """The "Avanzano N porzioni" part of a recipe meal."""

    spare_servings: int
    until: dt.date
    target: MealKey | None
    slot_ids: list[int]


@dataclass(frozen=True, slots=True)
class SlotView:
    """A slot with everything the plan shows (derived with the client's ``today``)."""

    slot: MealSlot
    recipe: Recipe | None
    done: bool
    can_skip: bool
    leftovers: LeftoversView | None = None
    origin: MealSlot | None = None
    leftover_issue: str | None = None
    #: The recipe of the Proponimi draft to show (T25): only on an empty slot from
    #: ``today`` on whose draft is still in the recipe book (``shows_draft``).
    draft: Recipe | None = None


def shows_draft(slot: MealSlot, today: dt.date) -> bool:
    """A draft is shown (and accepted by "Accetta tutto") only on an empty slot from today
    on: a draft left on a past day counts for nothing (PIANO.md §4.5)."""
    return slot.draft_recipe_id is not None and slot.kind == SlotKind.EMPTY and slot.date >= today


def describe(session: Session, slots: Sequence[MealSlot], today: dt.date) -> list[SlotView]:
    """The views of ``slots`` (same order): recipe, done, "saltato", leftovers."""
    origin_ids = {
        s.leftover_of_slot_id
        for s in slots
        if s.kind == SlotKind.LEFTOVER and s.leftover_of_slot_id is not None
    }
    pool: dict[int, MealSlot] = {s.id: s for s in slots if s.id is not None}
    for row in _by_ids(session, origin_ids - set(pool)):
        assert row.id is not None
        pool[row.id] = row
    recipe_meals = [s for s in slots if s.kind == SlotKind.RECIPE and not s.skipped]
    group = {s.id for s in recipe_meals if s.id is not None} | origin_ids
    for row in _linked_to(session, group):
        assert row.id is not None
        pool.setdefault(row.id, row)
    drafts = [s.draft_recipe_id for s in slots if shows_draft(s, today)]
    recipes = _recipes(session, [*(s.recipe_id for s in pool.values()), *drafts])

    # Slots where the leftovers of the recipe meals can go (maybe in the next week).
    days = {
        s.id: recipes[s.recipe_id].leftover_days if s.recipe_id in recipes else 0
        for s in recipe_meals
    }
    if recipe_meals:
        first = min(s.date for s in recipe_meals)
        last = max(lo.until(s.date, days[s.id]) for s in recipe_meals)
        for row in slots_between(session, first, last):
            assert row.id is not None
            pool.setdefault(row.id, row)
    domain = [plan_slot(s) for s in pool.values()]
    household = read_settings(session).household_size

    views: list[SlotView] = []
    for slot in slots:
        view = plan_slot(slot)
        leftovers: LeftoversView | None = None
        origin: MealSlot | None = None
        issue: str | None = None
        if slot.kind == SlotKind.RECIPE and not slot.skipped:
            leftovers = LeftoversView(
                spare_servings=lo.spare_servings(view, domain),
                until=lo.until(slot.date, days[slot.id]),
                target=lo.first_target(
                    view,
                    leftover_days=days[slot.id],
                    slots=domain,
                    today=today,
                    default_people=household,
                ),
                slot_ids=[s.id for s in lo.linked_leftovers(view, domain)],
            )
        elif slot.kind == SlotKind.LEFTOVER:
            origin = pool.get(slot.leftover_of_slot_id or -1)
            issue = lo.leftover_issue(view, None if origin is None else plan_slot(origin), domain)
        draft = recipes.get(slot.draft_recipe_id or -1) if shows_draft(slot, today) else None
        views.append(
            SlotView(
                slot=slot,
                recipe=recipes.get(slot.recipe_id or -1)
                if slot.kind in (SlotKind.RECIPE, SlotKind.LEFTOVER)
                else None,
                done=is_done(meal_record(slot), today),
                can_skip=rules.can_skip(slot.kind, slot.date, today),
                leftovers=leftovers,
                origin=origin,
                leftover_issue=issue,
                draft=draft if draft is not None and draft.deleted_at is None else None,
            )
        )
    return views


def read_week(session: Session, monday: dt.date, today: dt.date) -> list[SlotView]:
    """The 14 slots of the week starting on ``monday``."""
    return describe(session, read_slots(session, *_week_bounds(monday)), today)


def read_upcoming(session: Session, today: dt.date) -> list[SlotView]:
    """The next 14 meals from today ("Aggiungi al piano")."""
    keys = rules.upcoming_keys(today)
    wanted = set(keys)
    rows = read_slots(session, keys[0].on, keys[-1].on)
    return describe(session, [s for s in rows if MealKey(s.date, s.meal) in wanted], today)


def _week_bounds(monday: dt.date) -> tuple[dt.date, dt.date]:
    return monday, monday + dt.timedelta(days=rules.WEEK_DAYS - 1)


def check_week(monday: dt.date) -> None:
    if not rules.is_week_start(monday):
        raise PlanError("week_not_monday", {"week": monday.isoformat()})


# --- changing a slot -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SlotChanges:
    """The keys of ``PATCH /api/plan/slots/{id}`` (``None`` = not in the body)."""

    kind: str | None = None
    recipe_id: int | None = None
    people: int | None = None
    servings: int | None = None
    guest_names: Sequence[str] | None = None
    skipped: bool | None = None


def _clear_drafts(slot: MealSlot) -> None:
    slot.draft_recipe_id = None
    slot.draft_reasons = []
    slot.draft_rejected = []


def _become(slot: MealSlot, kind: str, recipe_id: int | None) -> None:
    """Turn ``slot`` into another meal: the old "saltato" and cooking no longer apply."""
    if slot.kind == kind and slot.recipe_id == recipe_id and slot.leftover_of_slot_id is None:
        return
    slot.kind = kind
    slot.recipe_id = recipe_id
    slot.leftover_of_slot_id = None
    slot.skipped = False
    slot.cooked_at = None


def _active_recipe_id(session: Session, recipe_id: int) -> int:
    if load_recipe(session, recipe_id) is None:
        raise _recipe_not_found(recipe_id)
    return recipe_id


def update_slot(
    session: Session, slot: MealSlot, changes: SlotChanges, today: dt.date
) -> tuple[MealSlot, list[MealSlot]]:
    """Apply the slot sheet (PIANO.md §4.5); returns the slot and its flagged leftovers."""
    if changes.recipe_id is not None:
        if changes.kind is not None and changes.kind != SlotKind.RECIPE:
            raise PlanError("recipe_needs_recipe_kind")
        _become(slot, SlotKind.RECIPE, _active_recipe_id(session, changes.recipe_id))
    elif changes.kind == SlotKind.RECIPE:
        if slot.recipe_id is None:
            raise PlanError("recipe_required")
        if slot.kind != SlotKind.RECIPE:
            _become(slot, SlotKind.RECIPE, _active_recipe_id(session, slot.recipe_id))
    elif changes.kind is not None:
        _become(slot, changes.kind, None)

    if changes.people is not None:
        if changes.servings is None and slot.servings == slot.people:
            slot.servings = changes.people
        slot.people = changes.people
    if changes.servings is not None:
        slot.servings = changes.servings
    if changes.guest_names is not None:
        slot.guest_names = list(rules.clean_guest_names(changes.guest_names))
    if changes.skipped is True:
        if slot.kind != SlotKind.RECIPE:
            raise PlanError("slot_not_skippable", {"kind": slot.kind})
        if not rules.can_skip(slot.kind, slot.date, today):
            first, last = rules.skip_window(today)
            raise PlanError(
                "skip_out_of_range",
                {"date": slot.date.isoformat(), "from": first.isoformat(), "to": last.isoformat()},
            )
        slot.skipped = True
    elif changes.skipped is False:
        slot.skipped = False
    if slot.kind != SlotKind.EMPTY or changes.kind == SlotKind.EMPTY:
        # Filling the slot, or emptying it on purpose (a dragged draft, T25), drops the draft.
        _clear_drafts(slot)
    session.add(slot)
    session.commit()
    session.refresh(slot)
    return slot, flagged_leftovers(session, slot)


def flagged_leftovers(session: Session, origin: MealSlot) -> list[MealSlot]:
    """The leftover slots linked to ``origin`` that now have a ``leftover_issue``."""
    assert origin.id is not None
    linked = _linked_to(session, [origin.id])
    domain = [plan_slot(s) for s in linked]
    source = plan_slot(origin)
    flagged = [s for s in linked if lo.leftover_issue(plan_slot(s), source, domain) is not None]
    return sorted(flagged, key=lambda s: MealKey(s.date, s.meal).order())


# --- leftovers -------------------------------------------------------------------------


def put_leftovers(
    session: Session, origin: MealSlot, target_id: int | None, today: dt.date
) -> MealSlot:
    """ "Metti negli avanzi": the first suitable empty slot, or ``target_id``."""
    source = plan_slot(origin)
    error = lo.origin_error(source)
    if error is not None:
        raise PlanError(error.code, _params(error.params))
    recipe = session.get(Recipe, origin.recipe_id)
    days = recipe.leftover_days if recipe is not None else 0
    last = lo.until(origin.date, days)
    assert origin.id is not None
    linked = [plan_slot(s) for s in _linked_to(session, [origin.id])]
    if target_id is None:
        nearby = [plan_slot(s) for s in slots_between(session, origin.date, last)]
        key = lo.first_target(
            source,
            leftover_days=days,
            slots={s.id: s for s in [*nearby, *linked]}.values(),
            today=today,
            default_people=read_settings(session).household_size,
        )
        if key is None:
            raise PlanError(lo.NO_SLOT_FOR_LEFTOVERS, {"until": last.isoformat()})
        target = _slot_at(session, key)
    else:
        target = get_slot(session, target_id)
    error = lo.check_target(source, plan_slot(target), leftover_days=days, slots=linked)
    if error is not None:
        raise PlanError(error.code, _params(error.params))
    target.kind = SlotKind.LEFTOVER
    target.recipe_id = origin.recipe_id
    target.leftover_of_slot_id = origin.id
    target.skipped = False
    target.cooked_at = None
    _clear_drafts(target)
    session.add(target)
    session.commit()
    session.refresh(target)
    session.refresh(origin)
    return target


def _params(params: Mapping[str, object]) -> dict[str, object]:
    return {k: v.isoformat() if isinstance(v, dt.date) else v for k, v in params.items()}


# --- guests, household -----------------------------------------------------------------


def guest_names(session: Session) -> tuple[str, ...]:
    """Every guest name used, the most used first (suggestions of the slot sheet)."""
    statement = select(MealSlot).where(func.json_array_length(MealSlot.guest_names) > 0)
    rows = sorted(session.exec(statement).all(), key=lambda s: MealKey(s.date, s.meal).order())
    return rules.guest_name_suggestions(s.guest_names for s in rows)


def follow_household(session: Session, old: int, new: int) -> None:
    """The empty slots that still have the old default of people take the new one."""
    if old == new:
        return
    statement = select(MealSlot).where(
        MealSlot.kind == SlotKind.EMPTY,
        MealSlot.people == old,
        MealSlot.servings == old,
        func.json_array_length(MealSlot.guest_names) == 0,
    )
    for slot in session.exec(statement):
        slot.people = new
        slot.servings = new
        session.add(slot)
    session.commit()


# --- "Ripeti una settimana passata" ----------------------------------------------------


@dataclass(frozen=True, slots=True)
class PastWeek:
    week_start: dt.date
    meals: int
    titles: list[str]


def _copiable(session: Session, rows: Iterable[MealSlot]) -> list[tuple[MealSlot, Recipe]]:
    meals = [s for s in rows if s.kind == SlotKind.RECIPE and s.recipe_id is not None]
    recipes = _recipes(session, [s.recipe_id for s in meals])
    return [
        (s, recipes[s.recipe_id])
        for s in meals
        if s.recipe_id in recipes and recipes[s.recipe_id].deleted_at is None
    ]


def past_weeks(session: Session, today: dt.date) -> list[PastWeek]:
    """The last 8 weeks before the week of ``today`` with at least one meal to copy."""
    mondays = rules.past_weeks(today)
    rows = slots_between(session, mondays[-1], rules.week_start(today) - dt.timedelta(days=1))
    weeks: list[PastWeek] = []
    for monday in mondays:
        _, sunday = _week_bounds(monday)
        meals = _copiable(session, (s for s in rows if monday <= s.date <= sunday))
        if not meals:
            continue
        titles = list(dict.fromkeys(recipe.title for _, recipe in meals))
        weeks.append(PastWeek(week_start=monday, meals=len(meals), titles=titles))
    return weeks


@dataclass(frozen=True, slots=True)
class Repeated:
    copied: int
    leftovers_copied: int


def repeat_week(session: Session, source: dt.date, target: dt.date, today: dt.date) -> Repeated:
    """Copy the meals with a recipe of ``source`` into the empty slots of ``target``."""
    check_week(source)
    check_week(target)
    if source == target:
        raise PlanError("same_week")
    source_rows = slots_between(session, *_week_bounds(source))
    target_rows = read_slots(session, *_week_bounds(target))
    assignable = {recipe.id for _, recipe in _copiable(session, source_rows)}
    copies = rules.repeat_week(
        [plan_slot(s) for s in source_rows],
        [plan_slot(s) for s in target_rows],
        source_week=source,
        target_week=target,
        today=today,
        is_assignable=lambda recipe_id: recipe_id in assignable,
    )
    by_id = {s.id: s for s in target_rows}
    for copy in copies:
        slot = by_id[copy.target_slot_id]
        slot.kind = copy.kind
        slot.recipe_id = copy.recipe_id
        slot.leftover_of_slot_id = copy.leftover_of
        slot.people = copy.people
        slot.servings = copy.servings
        slot.skipped = False
        slot.cooked_at = None
        _clear_drafts(slot)
        session.add(slot)
    session.commit()
    leftovers = sum(1 for c in copies if c.kind == SlotKind.LEFTOVER)
    return Repeated(copied=len(copies) - leftovers, leftovers_copied=leftovers)
