"""Startup hook ``catalog.load`` (priority 20, after the migrations, PIANO.md §2).

Loads and validates ``app/seed/ingredients.yaml``: an invalid catalog raises
``CatalogError`` and the application does not start.
"""

from app.lifecycle import startup_hook
from app.services.catalog import reload_catalog

CATALOG_HOOK_PRIORITY = 20


@startup_hook(priority=CATALOG_HOOK_PRIORITY, name="catalog.load")
def load_catalog() -> None:
    reload_catalog()
