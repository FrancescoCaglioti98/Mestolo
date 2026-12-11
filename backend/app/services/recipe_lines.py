"""Recipe lines and the parser: aliases, ``catalog_terms`` and the re-parse at startup.

The parsing itself is pure (``app.domain.ingredient_parser``); this module reads and
writes the database around it:

- ``load_aliases(session)``: the user's aliases (``ingredient_alias``) in the shape
  the parser wants (normalized name → id, ``None`` = "nessuno");
- ``reanalyze_lines(session, catalog)``: parses again every saved line whose
  ingredient was chosen by the parser (``mapping_source = parser``), applying the
  aliases, and rewrites quantity, unit, ingredient, note, optional flag and
  ``catalog_terms``. Lines chosen by the user (``mapping_source = user``) keep their
  ingredient and quantities: only their ``catalog_terms`` follow the catalog, so the
  search by ingredient still finds them. T10 can call it after saving an alias;
- ``reanalyze_if_needed(session, catalog)``: the startup hook ``recipes.reparse``
  (priority 25): runs ``reanalyze_lines`` only when the catalog version or
  ``PARSER_VERSION`` differ from the ones of the last analysis;
- ``recipe_dose`` / ``keep_past_doses`` (FIX-12, D11): before the lines or the servings
  of a recipe change (an edit, an alias, a re-analysis), the old version is kept in
  ``meal_dose`` for the meals that may already have been cooked with it
  (``pantry_uses.past_dose_certainty``), so the pantry counts them as they were.

The last analysis is remembered in the ``setting`` table under
``ANALYSIS_STATE_KEY``: an internal key, not one of the user settings of
``AppSettings`` (``read_settings`` ignores it, the settings API never shows it).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from sqlmodel import Session, col, select

from app.domain.catalog import Catalog
from app.domain.ingredient_parser import (
    PARSER_VERSION,
    AliasLookup,
    catalog_terms,
    parse_line,
)
from app.domain.pantry_uses import PastDose, past_dose_certainty
from app.domain.types import ParsedLine
from app.models.enums import MappingSource, SlotKind
from app.models.plan import MealDose, MealSlot
from app.models.recipes import IngredientAlias, Recipe, RecipeIngredient
from app.models.settings import Setting

#: Key of the ``setting`` row holding the fingerprint of the last analysis.
ANALYSIS_STATE_KEY = "internal.lines_analyzed_with"


def analysis_fingerprint(catalog: Catalog) -> str:
    """Parser version and catalog version: when it changes, the lines are parsed again."""
    return f"parser={PARSER_VERSION};catalog={catalog.version}"


def load_aliases(session: Session) -> dict[str, str | None]:
    """The user's aliases: normalized line name → catalog id (``None`` = "nessuno")."""
    return {alias.text: alias.ingredient_id for alias in session.exec(select(IngredientAlias))}


def parsed_line(row: RecipeIngredient) -> ParsedLine:
    """A saved line in the shape of the domain (scaling, shopping list, pantry)."""
    return ParsedLine(
        raw_text=row.raw_text,
        quantity=row.quantity,
        unit=row.unit,
        ingredient_id=row.ingredient_id,
        note=row.note,
        optional=row.optional,
        group=row.group,
    )


# --- doses of the done meals (FIX-12, D11) ---------------------------------------------


@dataclass(frozen=True, slots=True)
class RecipeDose:
    """What a meal of the recipe uses: its servings and its lines."""

    servings: int
    lines: tuple[ParsedLine, ...]


def recipe_dose(session: Session, recipe_id: int) -> RecipeDose:
    """The current dose of a recipe, as saved (deleted recipes too)."""
    recipe = session.get(Recipe, recipe_id)
    assert recipe is not None
    statement = (
        select(RecipeIngredient)
        .where(RecipeIngredient.recipe_id == recipe_id)
        .order_by(col(RecipeIngredient.position))
    )
    return RecipeDose(recipe.servings, tuple(parsed_line(r) for r in session.exec(statement)))


def keep_past_doses(
    session: Session, before: Mapping[int, RecipeDose], change_day: dt.date | None
) -> None:
    """Keep ``before`` (recipe id → its dose before a change) for the meals that may have
    used it (``past_dose_certainty`` with the client's ``change_day``; ``None`` =
    unknown); a meal that already has a certain version keeps that one. Not committed.
    """
    for recipe_id, dose in before.items():
        slots = session.exec(
            select(MealSlot).where(
                MealSlot.recipe_id == recipe_id, MealSlot.kind == SlotKind.RECIPE.value
            )
        ).all()
        settled = set(
            session.exec(
                select(MealDose.slot_id).where(
                    MealDose.recipe_id == recipe_id, col(MealDose.certain).is_(True)
                )
            ).all()
        )
        lines = [asdict(line) for line in dose.lines]
        for slot in slots:
            assert slot.id is not None
            certain = past_dose_certainty(slot.date, slot.cooked_at is not None, change_day)
            if certain is None or slot.id in settled:
                continue
            session.add(
                MealDose(
                    slot_id=slot.id,
                    recipe_id=recipe_id,
                    recipe_servings=dose.servings,
                    lines=list(lines),
                    certain=certain,
                )
            )


def past_doses(session: Session, slots: Mapping[int, int]) -> dict[int, tuple[PastDose, ...]]:
    """The versions kept for the meals ``slots`` (slot id → its current recipe id), in the
    order they were kept; a version of another recipe (the meal changed recipe) is left out.
    """
    found: dict[int, list[PastDose]] = {}
    if not slots:
        return {}
    statement = (
        select(MealDose).where(col(MealDose.slot_id).in_(list(slots))).order_by(col(MealDose.id))
    )
    for row in session.exec(statement):
        if slots.get(row.slot_id) != row.recipe_id:
            continue
        found.setdefault(row.slot_id, []).append(
            PastDose(
                recipe_servings=row.recipe_servings,
                lines=tuple(_line_of(item) for item in row.lines),
                certain=row.certain,
            )
        )
    return {slot_id: tuple(doses) for slot_id, doses in found.items()}


def _line_of(item: Any) -> ParsedLine:
    return ParsedLine(**item)


# --- re-analysis -----------------------------------------------------------------------


def reanalyze_lines(
    session: Session,
    catalog: Catalog,
    *,
    aliases: AliasLookup | None = None,
    change_day: dt.date | None = None,
) -> int:
    """Parse the saved lines again (see the module docstring); commit; return how many changed.

    Before a line changes, its recipe's dose is kept for the meals that may have used it
    (``keep_past_doses``); ``change_day`` is the client's day of an alias, ``None`` at
    startup (the day is unknown: in doubt every meal keeps the old version).
    """
    if aliases is None:
        aliases = load_aliases(session)
    rows = session.exec(select(RecipeIngredient).order_by(col(RecipeIngredient.id))).all()
    updates: list[tuple[RecipeIngredient, dict[str, object]]] = []
    for row in rows:
        if row.mapping_source == MappingSource.PARSER:
            parsed = parse_line(row.raw_text, catalog, aliases=aliases, group=row.group).line
            values: dict[str, object] = {
                "quantity": parsed.quantity,
                "unit": parsed.unit,
                "ingredient_id": parsed.ingredient_id,
                "note": parsed.note,
                "optional": parsed.optional,
                "catalog_terms": catalog_terms(catalog, parsed.ingredient_id),
            }
        else:
            values = {"catalog_terms": catalog_terms(catalog, row.ingredient_id)}
        if any(getattr(row, key) != value for key, value in values.items()):
            updates.append((row, values))
    dose_changed = {
        row.recipe_id
        for row, values in updates
        if any(getattr(row, k) != v for k, v in values.items() if k != "catalog_terms")
    }
    before = {recipe_id: recipe_dose(session, recipe_id) for recipe_id in sorted(dose_changed)}
    for row, values in updates:
        for key, value in values.items():
            setattr(row, key, value)
        session.add(row)
    keep_past_doses(session, before, change_day)
    session.commit()
    return len(updates)


def reanalyze_if_needed(session: Session, catalog: Catalog) -> bool:
    """Re-parse the lines if the catalog or the parser changed since the last time.

    Returns ``True`` if the lines were analyzed again.
    """
    fingerprint = analysis_fingerprint(catalog)
    state = session.get(Setting, ANALYSIS_STATE_KEY)
    if state is not None and state.value == fingerprint:
        return False
    reanalyze_lines(session, catalog)
    if state is None:
        state = Setting(key=ANALYSIS_STATE_KEY, value=fingerprint)
    else:
        state.value = fingerprint
    session.add(state)
    session.commit()
    return True
