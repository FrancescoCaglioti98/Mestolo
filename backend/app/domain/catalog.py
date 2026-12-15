"""Ingredient catalog: types, allowed values, validation and version hash (PIANO.md §3).

The catalog is a versioned YAML file (``app/seed/ingredients.yaml``). The I/O part
(reading the file, YAML parsing) lives in ``app.services.catalog``; this module only
works on already-parsed Python data, so the parser (T07), scaling and shopping (T08,
T40) and the pantry estimate (T30) receive a ``Catalog`` as an argument and are tested
without files or a database.

The v3 catalog is tolerant, not prudent (LEZIONI.md §2): there are no allergen, diet,
family or precaution fields. ``parse_catalog`` enforces (the application refuses to
start if any rule fails):

- only known keys and allowed values (aisles, units, scale types, purchase units, kinds);
- ``kind`` and ``shelf_life_days`` on every entry;
- ``purchase_unit_g`` only together with ``purchase_unit``;
- ``usual_package`` as ``{amount, unit}`` with ``unit`` equal to ``default_unit`` (the
  unit of the product in the pantry); every ``stock_candidate`` has one;
- names and synonyms unique across the whole catalog after normalization.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from app.domain.types import IngredientId

# --- allowed values (PIANO.md §3) -------------------------------------------------

#: Units a recipe line or a shopping entry can be expressed in (the parser's
#: vocabulary, T07/T08; ``cup``, ``can`` and ``jar`` since FIX-22). The catalog's
#: ``default_unit`` is restricted to ``DEFAULT_UNITS``.
UNITS: frozenset[str] = frozenset(
    {
        "g",
        "ml",
        "piece",
        "tbsp",
        "tsp",
        "cup",
        "pinch",
        "clove",
        "bunch",
        "stalk",
        "head",
        "pack",
        "can",
        "jar",
    }
)

#: Units of a product (``default_unit``, ``usual_package.unit``, pantry ``unit``).
DEFAULT_UNITS: frozenset[str] = frozenset({"g", "ml", "piece"})

#: Starting aisles. Their order lives only in the ``aisle`` table (T05/T41).
AISLES: frozenset[str] = frozenset(
    {
        "produce",
        "bakery",
        "meat",
        "fish",
        "dairy",
        "deli",
        "frozen",
        "pantry",
        "spices",
        "drinks",
        "household",
        "other",
    }
)

SCALE_TYPES: frozenset[str] = frozenset({"linear", "piece", "to_taste", "sublinear", "fixed"})

PURCHASE_UNITS: frozenset[str] = frozenset({"bunch", "head", "piece", "pack"})

#: ``fresh``: tracked by presence (in casa / incerto / finito) unless a quantity is
#: known; ``long_life``: tracked by an estimated quantity (PIANO.md §4.8).
KINDS: frozenset[str] = frozenset({"fresh", "long_life"})

_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]*$")

_REQUIRED_KEYS: frozenset[str] = frozenset(
    {
        "id",
        "name_it",
        "name_en",
        "aisle",
        "default_unit",
        "scale_type",
        "kind",
        "shelf_life_days",
    }
)
_OPTIONAL_KEYS: frozenset[str] = frozenset(
    {
        "synonyms_it",
        "synonyms_en",
        "density_g_per_ml",
        "piece_weight_g",
        "purchase_unit",
        "purchase_unit_g",
        "package_size",
        "usual_package",
        "stock_candidate",
    }
)
ALLOWED_KEYS: frozenset[str] = _REQUIRED_KEYS | _OPTIONAL_KEYS

SCHEMA_VERSION = 1


# --- types ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UsualPackage:
    """Usual pack of a product (rice 1000 g, milk 1000 ml), in the product's unit."""

    amount: float
    unit: str


@dataclass(frozen=True, slots=True)
class Ingredient:
    """One validated catalog entry (PIANO.md §3)."""

    id: IngredientId
    name_it: str
    name_en: str
    synonyms_it: tuple[str, ...]
    synonyms_en: tuple[str, ...]
    aisle: str
    default_unit: str
    scale_type: str
    kind: str
    shelf_life_days: int
    density_g_per_ml: float | None
    piece_weight_g: float | None
    purchase_unit: str | None
    purchase_unit_g: float | None
    package_size: int | None
    usual_package: UsualPackage | None
    stock_candidate: bool

    def terms(self) -> tuple[str, ...]:
        """Names and synonyms in both languages, as written in the catalog."""
        return (self.name_it, self.name_en, *self.synonyms_it, *self.synonyms_en)


class CatalogError(ValueError):
    """The catalog data are invalid. ``errors`` lists every problem found."""

    def __init__(self, errors: Iterable[str]) -> None:
        self.errors: tuple[str, ...] = tuple(errors)
        super().__init__("invalid ingredient catalog:\n- " + "\n- ".join(self.errors))


@dataclass(frozen=True, slots=True)
class Catalog:
    """The validated catalog, in memory and read-only.

    ``terms`` maps every normalized name/synonym to its ingredient id.
    ``version`` is a SHA-256 of the validated content (see ``compute_version``):
    it changes when the data change, not when comments or formatting do.
    """

    ingredients: Mapping[IngredientId, Ingredient]
    terms: Mapping[str, IngredientId]
    version: str

    def __len__(self) -> int:
        return len(self.ingredients)

    def __iter__(self) -> Iterator[Ingredient]:
        return iter(self.ingredients.values())

    def __contains__(self, ingredient_id: object) -> bool:
        return ingredient_id in self.ingredients

    def get(self, ingredient_id: IngredientId) -> Ingredient | None:
        """The entry with this id, or ``None`` (an unknown id means "not mapped")."""
        return self.ingredients.get(ingredient_id)

    def lookup(self, term: str) -> Ingredient | None:
        """The entry whose name or synonym equals ``term`` after normalization."""
        ingredient_id = self.terms.get(normalize(term))
        return None if ingredient_id is None else self.ingredients[ingredient_id]

    def search(self, query: str, limit: int) -> list[Ingredient]:
        """Entries whose names or synonyms contain ``query`` (normalized), best first.

        For search boxes (recipe editor, pantry, wishes): the parser does not use it.
        Ranking: exact term, then a term starting with the query, then a word
        starting with the query, then any substring; ties by Italian name.
        An empty query returns every entry, by Italian name.
        """
        needle = normalize(query)
        ranked: list[tuple[int, str, Ingredient]] = []
        for ingredient in self:
            terms = [normalize(t) for t in ingredient.terms()]
            if not needle or needle in terms:
                rank = 0
            elif any(t.startswith(needle) for t in terms):
                rank = 1
            elif any(word.startswith(needle) for t in terms for word in t.split(" ")):
                rank = 2
            elif any(needle in t for t in terms):
                rank = 3
            else:
                continue
            ranked.append((rank, normalize(ingredient.name_it), ingredient))
        ranked.sort(key=lambda item: (item[0], item[1], item[2].id))
        return [ingredient for _, _, ingredient in ranked[:limit]]


# --- helpers --------------------------------------------------------------------


#: Characters pasted from websites and word processors in place of the ASCII
#: apostrophe (typographic quotes, modifier letters, primes, acute and grave
#: accents used as apostrophes, the full-width apostrophe).
APOSTROPHE_VARIANTS = (
    "\u2019\u2018\u201b\u02bc\u02b9\u02bb\u02bd\u02c8\u2032\u2035\u00b4`\uff07\u055a"
)
_APOSTROPHE_TABLE = {ord(c): "'" for c in APOSTROPHE_VARIANTS}


def unify_apostrophes(text: str) -> str:
    """Every apostrophe variant as ``'`` and every invisible format character removed.

    Format characters (Unicode category ``Cf``: zero-width space and joiners,
    word joiner, BOM, soft hyphen, ...) are dropped, so that "burro d\u200b'arachidi"
    and "burro d\u02bcarachidi" read like "burro d'arachidi". Accents are kept.
    Applied **before** any split into words (T07).
    """
    text = text.translate(_APOSTROPHE_TABLE)
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def normalize(text: str) -> str:
    """Lowercase, without accents, every apostrophe variant as ``'``, single spaces.

    Invisible format characters are removed (see ``unify_apostrophes``).
    """
    decomposed = unicodedata.normalize("NFKD", unify_apostrophes(text).lower())
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(without_accents.split())


def compute_version(ingredients: Iterable[Ingredient]) -> str:
    """SHA-256 (hex) of the canonical JSON of the validated entries, sorted by id.

    Used by the re-parse hook (T07, priority 25) to decide whether recipe lines
    mapped by the parser must be parsed again.
    """
    payload = {
        "schema_version": SCHEMA_VERSION,
        "ingredients": [
            _canonical(ingredient) for ingredient in sorted(ingredients, key=lambda i: i.id)
        ],
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _canonical(ingredient: Ingredient) -> dict[str, object]:
    package = ingredient.usual_package
    return {
        "id": ingredient.id,
        "name_it": ingredient.name_it,
        "name_en": ingredient.name_en,
        "synonyms_it": list(ingredient.synonyms_it),
        "synonyms_en": list(ingredient.synonyms_en),
        "aisle": ingredient.aisle,
        "default_unit": ingredient.default_unit,
        "scale_type": ingredient.scale_type,
        "kind": ingredient.kind,
        "shelf_life_days": ingredient.shelf_life_days,
        "density_g_per_ml": ingredient.density_g_per_ml,
        "piece_weight_g": ingredient.piece_weight_g,
        "purchase_unit": ingredient.purchase_unit,
        "purchase_unit_g": ingredient.purchase_unit_g,
        "package_size": ingredient.package_size,
        "usual_package": None
        if package is None
        else {"amount": package.amount, "unit": package.unit},
        "stock_candidate": ingredient.stock_candidate,
    }


# --- validation -----------------------------------------------------------------


class _EntryReader:
    """Typed accessors over one raw entry that collect errors instead of raising."""

    def __init__(self, raw: Mapping[str, object], label: str, errors: list[str]) -> None:
        self.raw = raw
        self.label = label
        self.errors = errors

    def error(self, message: str) -> None:
        self.errors.append(f"{self.label}: {message}")

    def text(self, key: str) -> str:
        value = self.raw.get(key)
        if not isinstance(value, str) or not normalize(value):
            self.error(f"'{key}' must be a non-empty string, got {value!r}")
            return ""
        return value.strip()

    def text_list(self, key: str) -> tuple[str, ...]:
        if key not in self.raw:
            return ()
        value = self.raw[key]
        if not isinstance(value, list):
            self.error(f"'{key}' must be a list, got {value!r}")
            return ()
        items: list[str] = []
        for item in value:
            if not isinstance(item, str) or not normalize(item):
                self.error(f"'{key}' contains an invalid item {item!r} (non-empty strings only)")
                continue
            items.append(item.strip())
        return tuple(items)

    def choice(self, key: str, allowed: frozenset[str], *, required: bool) -> str | None:
        if key not in self.raw or self.raw[key] is None:
            if required:
                self.error(f"'{key}' is required")
            return None
        value = self.raw[key]
        if not isinstance(value, str) or value not in allowed:
            self.error(f"'{key}' has unknown value {value!r} (allowed: {sorted(allowed)})")
            return None
        return value

    def positive_number(self, key: str) -> float | None:
        value = self.raw.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int | float) or not value > 0:
            self.error(f"'{key}' must be a positive number, got {value!r}")
            return None
        return float(value)

    def positive_int(self, key: str) -> int | None:
        value = self.raw.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            self.error(f"'{key}' must be a positive integer, got {value!r}")
            return None
        return value

    def flag(self, key: str) -> bool:
        value = self.raw.get(key, False)
        if not isinstance(value, bool):
            self.error(f"'{key}' must be true or false, got {value!r}")
            return False
        return value

    def usual_package(self, default_unit: str | None) -> UsualPackage | None:
        value = self.raw.get("usual_package")
        if value is None:
            return None
        if not isinstance(value, dict) or set(value) != {"amount", "unit"}:
            self.error("'usual_package' must be a mapping with exactly 'amount' and 'unit'")
            return None
        amount = value["amount"]
        unit = value["unit"]
        if isinstance(amount, bool) or not isinstance(amount, int | float) or not amount > 0:
            self.error(f"'usual_package.amount' must be a positive number, got {amount!r}")
            return None
        if not isinstance(unit, str) or unit not in DEFAULT_UNITS:
            self.error(
                f"'usual_package.unit' has unknown value {unit!r} "
                f"(allowed: {sorted(DEFAULT_UNITS)})"
            )
            return None
        if default_unit is not None and unit != default_unit:
            self.error(
                f"'usual_package.unit' must be the default unit {default_unit!r}, got {unit!r}"
            )
            return None
        return UsualPackage(amount=float(amount), unit=unit)


def _parse_entry(raw: object, index: int, errors: list[str]) -> Ingredient | None:
    if not isinstance(raw, dict):
        errors.append(f"entry #{index}: must be a mapping, got {raw!r}")
        return None
    raw_id = raw.get("id")
    label = f"entry #{index} ({raw_id!r})" if not isinstance(raw_id, str) else raw_id
    start = len(errors)
    r = _EntryReader(raw, label, errors)

    unknown_keys = sorted(str(k) for k in set(raw) - ALLOWED_KEYS)
    if unknown_keys:
        r.error(f"unknown keys {unknown_keys} (allowed: {sorted(ALLOWED_KEYS)})")
    missing = sorted(_REQUIRED_KEYS - {k for k, v in raw.items() if v is not None})
    if missing:
        r.error(f"missing required keys {missing}")

    ingredient_id = r.text("id")
    if ingredient_id and not _SLUG_RE.match(ingredient_id):
        r.error("'id' must be an English slug (lowercase letters, digits, '_')")

    purchase_unit = r.choice("purchase_unit", PURCHASE_UNITS, required=False)
    purchase_unit_g = r.positive_number("purchase_unit_g")
    if purchase_unit_g is not None and purchase_unit is None:
        r.error("'purchase_unit_g' needs a 'purchase_unit'")

    default_unit = r.choice("default_unit", DEFAULT_UNITS, required=False)
    usual_package = r.usual_package(default_unit)
    stock_candidate = r.flag("stock_candidate")
    # The value must be there, not just the key: ``usual_package: ~`` is missing too.
    if stock_candidate and raw.get("usual_package") is None:
        r.error("a 'stock_candidate' needs a 'usual_package'")

    ingredient = Ingredient(
        id=ingredient_id,
        name_it=r.text("name_it"),
        name_en=r.text("name_en"),
        synonyms_it=r.text_list("synonyms_it"),
        synonyms_en=r.text_list("synonyms_en"),
        aisle=r.choice("aisle", AISLES, required=False) or "",
        default_unit=default_unit or "",
        scale_type=r.choice("scale_type", SCALE_TYPES, required=False) or "",
        kind=r.choice("kind", KINDS, required=False) or "",
        shelf_life_days=r.positive_int("shelf_life_days") or 0,
        density_g_per_ml=r.positive_number("density_g_per_ml"),
        piece_weight_g=r.positive_number("piece_weight_g"),
        purchase_unit=purchase_unit,
        purchase_unit_g=purchase_unit_g,
        package_size=r.positive_int("package_size"),
        usual_package=usual_package,
        stock_candidate=stock_candidate,
    )
    return ingredient if len(errors) == start else None


def parse_catalog(data: object) -> Catalog:
    """Validate parsed YAML data and build the in-memory catalog.

    ``data`` must be ``{"schema_version": 1, "ingredients": [ {...}, ... ]}``.
    Raises ``CatalogError`` listing **every** problem found.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        raise CatalogError(
            ["the catalog must be a mapping with 'schema_version' and 'ingredients'"]
        )
    extra = sorted(str(k) for k in set(data) - {"schema_version", "ingredients"})
    if extra:
        errors.append(f"unknown top-level keys {extra}")
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"'schema_version' must be {SCHEMA_VERSION}, got {data.get('schema_version')!r}"
        )
    raw_entries = data.get("ingredients")
    if not isinstance(raw_entries, list) or not raw_entries:
        errors.append("'ingredients' must be a non-empty list")
        raise CatalogError(errors)

    ingredients: dict[IngredientId, Ingredient] = {}
    terms: dict[str, IngredientId] = {}
    for index, raw in enumerate(raw_entries, start=1):
        ingredient = _parse_entry(raw, index, errors)
        if ingredient is None:
            continue
        if ingredient.id in ingredients:
            errors.append(f"{ingredient.id}: duplicate id")
            continue
        ingredients[ingredient.id] = ingredient
        for term in ingredient.terms():
            key = normalize(term)
            owner = terms.setdefault(key, ingredient.id)
            if owner != ingredient.id:
                errors.append(
                    f"{ingredient.id}: name/synonym {term!r} (normalized {key!r}) "
                    f"already belongs to {owner}"
                )

    if errors:
        raise CatalogError(errors)
    ordered = dict(sorted(ingredients.items()))
    return Catalog(
        ingredients=MappingProxyType(ordered),
        terms=MappingProxyType(dict(sorted(terms.items()))),
        version=compute_version(ordered.values()),
    )
