"""Load the ingredient catalog from YAML (the I/O around ``app.domain.catalog``).

- ``get_catalog()`` returns the validated in-memory catalog (loaded once);
- the startup hook ``catalog.load`` (priority 20, in ``app/hooks/catalog.py``)
  reloads it at every start: if the YAML is invalid the application does not start;
- domain code never calls this module: it receives the ``Catalog`` as an argument.

YAML pitfalls handled here: duplicate keys in a mapping are rejected (PyYAML
would silently keep the last one, e.g. a second ``allergens: []``), and only
safe YAML is accepted. Unquoted ``yes``/``no``/``on``/``off`` become booleans in
YAML 1.1: the domain validation rejects them where a string is expected.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml
from yaml.nodes import MappingNode

from app.domain.catalog import Catalog, CatalogError, parse_catalog

CATALOG_PATH = Path(__file__).resolve().parent.parent / "seed" / "ingredients.yaml"

#: Marker of a doubtful (prudent) choice in the YAML, e.g. ``# PRUDENT: ...``.
PRUDENT_MARKER = "PRUDENT:"
_ENTRY_START_RE = re.compile(r"^\s*-\s*\{?\s*id:\s*([A-Za-z0-9_]+)")
_PRUDENT_RE = re.compile(r"#\s*" + re.escape(PRUDENT_MARKER) + r"\s*(.*)$")


class _StrictSafeLoader(yaml.SafeLoader):
    """Safe loader that refuses duplicate keys in a mapping."""

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[object, object]:
        seen: set[object] = set()
        for key_node, _value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise CatalogError(
                    [f"duplicate key {key!r} at line {key_node.start_mark.line + 1}"]
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def parse_yaml(text: str) -> object:
    """Parse YAML text with the strict safe loader (``CatalogError`` on bad YAML)."""
    try:
        return yaml.load(text, Loader=_StrictSafeLoader)
    except yaml.YAMLError as exc:
        raise CatalogError([f"invalid YAML: {exc}"]) from exc


def load_catalog_text(text: str) -> Catalog:
    """Parse and validate catalog YAML text."""
    return parse_catalog(parse_yaml(text))


def load_catalog_file(path: Path = CATALOG_PATH) -> Catalog:
    """Read, parse and validate a catalog file."""
    return load_catalog_text(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def get_catalog() -> Catalog:
    """The application catalog, loaded from ``CATALOG_PATH`` once."""
    return load_catalog_file(CATALOG_PATH)


def reload_catalog() -> Catalog:
    """Drop the cached catalog and load it again (used by the startup hook)."""
    get_catalog.cache_clear()
    return get_catalog()


def prudent_comments(text: str) -> dict[str, list[str]]:
    """``# PRUDENT: ...`` comments of each entry, keyed by ingredient id.

    An entry spans from its ``- id: ...`` (or ``- {id: ...``) line to the line
    before the next entry; a comment belongs to the entry it is written in.
    """
    comments: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        start = _ENTRY_START_RE.match(line)
        if start:
            current = start.group(1)
            comments.setdefault(current, [])
        match = _PRUDENT_RE.search(line)
        if match and current is not None:
            comments[current].append(match.group(1).strip())
    return comments
