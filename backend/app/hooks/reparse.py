"""Startup hook ``recipes.reparse`` (priority 25, after migrations and catalog, PIANO.md §2).

When the ingredient catalog or the parser changed since the last start, the recipe
lines recognized by the parser are parsed again (``app.services.recipe_lines``).
"""

from sqlmodel import Session

from app.db import get_engine
from app.lifecycle import startup_hook
from app.services.catalog import get_catalog
from app.services.recipe_lines import reanalyze_if_needed

REPARSE_HOOK_PRIORITY = 25


@startup_hook(priority=REPARSE_HOOK_PRIORITY, name="recipes.reparse")
def reparse_recipe_lines() -> None:
    with Session(get_engine()) as session:
        reanalyze_if_needed(session, get_catalog())
