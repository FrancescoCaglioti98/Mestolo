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
  ``PARSER_VERSION`` differ from the ones of the last analysis.

The last analysis is remembered in the ``setting`` table under
``ANALYSIS_STATE_KEY``: an internal key, not one of the user settings of
``AppSettings`` (``read_settings`` ignores it, the settings API never shows it).
"""

from __future__ import annotations

from sqlmodel import Session, col, select

from app.domain.catalog import Catalog
from app.domain.ingredient_parser import (
    PARSER_VERSION,
    AliasLookup,
    catalog_terms,
    parse_line,
)
from app.models.enums import MappingSource
from app.models.recipes import IngredientAlias, RecipeIngredient
from app.models.settings import Setting

#: Key of the ``setting`` row holding the fingerprint of the last analysis.
ANALYSIS_STATE_KEY = "internal.lines_analyzed_with"


def analysis_fingerprint(catalog: Catalog) -> str:
    """Parser version and catalog version: when it changes, the lines are parsed again."""
    return f"parser={PARSER_VERSION};catalog={catalog.version}"


def load_aliases(session: Session) -> dict[str, str | None]:
    """The user's aliases: normalized line name → catalog id (``None`` = "nessuno")."""
    return {alias.text: alias.ingredient_id for alias in session.exec(select(IngredientAlias))}


def reanalyze_lines(
    session: Session, catalog: Catalog, *, aliases: AliasLookup | None = None
) -> int:
    """Parse the saved lines again (see the module docstring); commit; return how many changed."""
    if aliases is None:
        aliases = load_aliases(session)
    changed = 0
    rows = session.exec(select(RecipeIngredient).order_by(col(RecipeIngredient.id))).all()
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
            for key, value in values.items():
                setattr(row, key, value)
            session.add(row)
            changed += 1
    session.commit()
    return changed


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
