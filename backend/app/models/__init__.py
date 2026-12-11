"""Database tables (SQLModel), one module per area.

Importing this package imports every submodule, so ``SQLModel.metadata`` always
contains every table (Alembic autogenerate and the tests rely on it). A new
table goes in a new or existing module here **together with its Alembic
migration** (see ``docs/STATO.md``, "Note per gli agenti").

Conventions (see ``app.models.base``):
- ``datetime`` fields are stored with ``sqlmodel.UTCDateTime`` (SQLModel's
  default for ``datetime``): naive values are rejected when the statement runs;
  values come back aware, in UTC;
- list fields use ``json_list_column()`` (JSON + ``MutableList``) so in-place
  changes such as ``recipe.tags.append("pesce")`` are saved;
- closed sets of values are stored as plain strings; the allowed values are
  the ``StrEnum`` classes in ``app.models.enums``;
- ingredient ids are strings without a foreign key: slugs of the YAML catalog,
  which is loaded in memory and is not in the DB (PIANO.md §3);
- ``item_key`` (shopping and pantry) is an ingredient id or a normalized label.

The tables follow PIANO.md §3 field by field: a field that no flow of PIANO.md
uses does not belong here (PIANO.md §9, point 8).
"""

import importlib
import pkgutil

from sqlmodel import SQLModel

# Deterministic constraint names: SQLite batch migrations need names to alter
# or drop a constraint. Set before any table is defined.
SQLModel.metadata.naming_convention = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _import_all_models() -> None:
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        importlib.import_module(f"{__name__}.{info.name}")


_import_all_models()
