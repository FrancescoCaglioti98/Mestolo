"""Ingredient catalog: types, allowed values, validation and version hash (PIANO.md §3).

The catalog is a versioned YAML file (``app/seed/ingredients.yaml``). The I/O
part (reading the file, YAML parsing) lives in ``app.services.catalog``; this
module only works on already-parsed Python data, so the restrictions engine
(T06) and the parser (T11) can receive a ``Catalog`` as an argument and be
tested without files or a database.

Safety rules enforced by ``parse_catalog`` (the application refuses to start
if any of them fails):

- only known keys, allergens, diet flags, units, aisles, scale types,
  purchase units, families and sources;
- ``allergens`` and ``diet_flags`` must be written explicitly on every entry
  (even when empty): a forgotten list must never mean "safe";
- every entry with the ``milk`` allergen declares either the ``lactose`` flag or
  ``naturally_lactose_free: true``;
- every precautionary item is also declared in ``allergens``/``diet_flags``
  (or, for a ``family:<id>`` item, in ``family``), so it blocks like any other
  (decision D3, representation in every option);
- names and synonyms are unique across the whole catalog after normalization;
- diet flags implied by allergens (fish → ``fish``, …) are **added**, not rejected.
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

#: The 14 allergens of Reg. (EU) 1169/2011, Annex II.
ALLERGENS: frozenset[str] = frozenset(
    {
        "gluten",
        "crustaceans",
        "eggs",
        "fish",
        "peanuts",
        "soy",
        "milk",
        "tree_nuts",
        "celery",
        "mustard",
        "sesame",
        "sulphites",
        "lupin",
        "molluscs",
    }
)

DIET_FLAGS: frozenset[str] = frozenset(
    {
        "meat",
        "fish",
        "shellfish",
        "slaughter_derived",  # gelatin, lard and other slaughter by-products
        "animal_rennet",  # cheeses made with animal rennet (decision D1)
        "dairy",
        "egg",
        "honey",
        "gluten",
        "lactose",
        "animal_derived",
    }
)

#: Diet flags implied by each allergen. The loader adds them; the restrictions
#: engine recomputes them anyway (defence in depth, Lezioni §6.3).
ALLERGEN_IMPLIED_FLAGS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "fish": frozenset({"fish"}),
        "crustaceans": frozenset({"shellfish"}),
        "molluscs": frozenset({"shellfish"}),
        "milk": frozenset({"dairy"}),
        "eggs": frozenset({"egg"}),
        "gluten": frozenset({"gluten"}),
    }
)

UNITS: frozenset[str] = frozenset(
    {"g", "ml", "piece", "tbsp", "tsp", "pinch", "clove", "bunch", "stalk", "head", "pack"}
)

#: Starting aisles. Their order lives only in the ``aisle`` table (T03/T27).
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

#: Families for exclusions (decisions D12, D17): excluding ``family:pork`` excludes
#: every entry whose ``family`` list contains ``pork``. An entry lists **every**
#: family it can contain (salami: pork and beef). Closed list, so a typo is rejected.
#: ``chili`` covers every Capsicum (chili, sweet peppers, paprika).
FAMILIES: frozenset[str] = frozenset(
    {
        "pork",
        "beef",
        "lamb",
        "poultry",
        "rabbit",
        "onion",
        "garlic",
        "cilantro",
        "mushroom",
        "tomato",
        "chili",
        "coconut",
    }
)

#: Prefix of a family in ``precautionary`` (``family:garlic``) and in the exclusions
#: of a person (PIANO §3): a family added out of prudence is listed there too.
FAMILY_PREFIX = "family:"
PRECAUTIONARY_FAMILIES: frozenset[str] = frozenset(FAMILY_PREFIX + f for f in FAMILIES)

NUTRITION_KEYS: tuple[str, ...] = ("kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "salt_g")
NUTRITION_SOURCES: frozenset[str] = frozenset({"none", "label", "usda", "estimate"})

#: Where the allergen and flag data of an entry come from (shown in
#: ``docs/catalogo-revisione.md``).
SOURCES: frozenset[str] = frozenset(
    {
        "general",  # simple ingredient, no EU allergen: general knowledge
        "eu_annex_ii",  # the ingredient is (or is made of) an Annex II allergen
        "typical_label",  # composite product: typical commercial label
        "pdo_spec",  # PDO/PGI specification of the consortium (e.g. rennet)
        "prudent_choice",  # prudent choice of Lezioni §6.3 / decision D3
        "fda_tree_nuts",  # US FDA tree-nut list (coconut, chestnut): wider than the EU one
    }
)

_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]*$")

_REQUIRED_KEYS: frozenset[str] = frozenset(
    {
        "id",
        "name_it",
        "name_en",
        "allergens",
        "diet_flags",
        "aisle",
        "default_unit",
        "scale_type",
        "sources",
    }
)
_OPTIONAL_KEYS: frozenset[str] = frozenset(
    {
        "synonyms_it",
        "synonyms_en",
        "family",
        "precautionary",
        "density_g_per_ml",
        "piece_weight_g",
        "shelf_life_days",
        "purchase_unit",
        "purchase_unit_g",
        "package_size",
        "staple_candidate",
        "naturally_lactose_free",
        "nutrition_per_100g",
        "nutrition_source",
    }
)
ALLOWED_KEYS: frozenset[str] = _REQUIRED_KEYS | _OPTIONAL_KEYS

SCHEMA_VERSION = 1


# --- types ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Nutrition:
    """Nutrition values per 100 g."""

    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    fiber_g: float
    salt_g: float


@dataclass(frozen=True, slots=True)
class Ingredient:
    """One catalog entry, after validation and completion of the implied flags.

    ``diet_flags`` already contains the flags implied by ``allergens``.
    ``precautionary`` lists which allergens/flags/families were added out of
    prudence (decision D3): they are also present in ``allergens``/``diet_flags``,
    families as ``family:<id>`` items that are also in ``family``.
    ``family`` lists every family the product can contain (decisions D12, D17),
    sorted; empty when the entry belongs to no family.
    """

    id: IngredientId
    name_it: str
    name_en: str
    synonyms_it: tuple[str, ...]
    synonyms_en: tuple[str, ...]
    allergens: frozenset[str]
    diet_flags: frozenset[str]
    precautionary: frozenset[str]
    family: tuple[str, ...]
    aisle: str
    default_unit: str
    scale_type: str
    density_g_per_ml: float | None
    piece_weight_g: float | None
    shelf_life_days: int | None
    purchase_unit: str | None
    purchase_unit_g: float | None
    package_size: int | None
    staple_candidate: bool
    naturally_lactose_free: bool
    nutrition_per_100g: Nutrition | None
    nutrition_source: str
    sources: tuple[str, ...]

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

    def families(self) -> dict[str, tuple[IngredientId, ...]]:
        """Each family used by the catalog with the ids of its members (sorted).

        An entry with several families (salami: beef and pork) is a member of each.
        """
        result: dict[str, list[IngredientId]] = {}
        for ingredient in self:
            for family in ingredient.family:
                result.setdefault(family, []).append(ingredient.id)
        return {family: tuple(sorted(ids)) for family, ids in sorted(result.items())}

    def search(self, query: str, limit: int) -> list[Ingredient]:
        """Entries whose names or synonyms contain ``query`` (normalized), best first.

        For the UI search box only: the parser never uses substring matching.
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
    Applied **before** any split into words (T11).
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


def implied_flags(allergens: Iterable[str]) -> frozenset[str]:
    """Diet flags implied by a set of allergens (e.g. ``fish`` → ``{"fish"}``)."""
    flags: set[str] = set()
    for allergen in allergens:
        flags |= ALLERGEN_IMPLIED_FLAGS.get(allergen, frozenset())
    return frozenset(flags)


def compute_version(ingredients: Iterable[Ingredient]) -> str:
    """SHA-256 (hex) of the canonical JSON of the validated entries, sorted by id.

    Used by T11 to decide whether lines mapped by the parser must be re-parsed
    (PIANO.md §3, "Ciclo di vita della mappatura").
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
    nutrition = ingredient.nutrition_per_100g
    return {
        "id": ingredient.id,
        "name_it": ingredient.name_it,
        "name_en": ingredient.name_en,
        "synonyms_it": list(ingredient.synonyms_it),
        "synonyms_en": list(ingredient.synonyms_en),
        "allergens": sorted(ingredient.allergens),
        "diet_flags": sorted(ingredient.diet_flags),
        "precautionary": sorted(ingredient.precautionary),
        "family": list(ingredient.family),
        "aisle": ingredient.aisle,
        "default_unit": ingredient.default_unit,
        "scale_type": ingredient.scale_type,
        "density_g_per_ml": ingredient.density_g_per_ml,
        "piece_weight_g": ingredient.piece_weight_g,
        "shelf_life_days": ingredient.shelf_life_days,
        "purchase_unit": ingredient.purchase_unit,
        "purchase_unit_g": ingredient.purchase_unit_g,
        "package_size": ingredient.package_size,
        "staple_candidate": ingredient.staple_candidate,
        "naturally_lactose_free": ingredient.naturally_lactose_free,
        "nutrition_per_100g": None
        if nutrition is None
        else {key: getattr(nutrition, key) for key in NUTRITION_KEYS},
        "nutrition_source": ingredient.nutrition_source,
        "sources": list(ingredient.sources),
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

    def text_list(self, key: str, *, required: bool = False) -> tuple[str, ...]:
        if key not in self.raw:
            if required:
                self.error(f"'{key}' is required (write [] if empty)")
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

    def code_set(self, key: str, allowed: frozenset[str], *, required: bool) -> frozenset[str]:
        items = self.text_list(key, required=required)
        if len(set(items)) != len(items):
            self.error(f"'{key}' contains duplicates: {list(items)}")
        unknown = sorted(set(items) - allowed)
        if unknown:
            self.error(f"'{key}' contains unknown values {unknown}")
        return frozenset(items) & allowed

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

    def nutrition(self) -> Nutrition | None:
        value = self.raw.get("nutrition_per_100g")
        if value is None:
            return None
        if not isinstance(value, dict) or set(value) != set(NUTRITION_KEYS):
            self.error(f"'nutrition_per_100g' must have exactly the keys {list(NUTRITION_KEYS)}")
            return None
        numbers: dict[str, float] = {}
        for key in NUTRITION_KEYS:
            number = value[key]
            if isinstance(number, bool) or not isinstance(number, int | float) or number < 0:
                self.error(f"'nutrition_per_100g.{key}' must be a number >= 0, got {number!r}")
                return None
            numbers[key] = float(number)
        return Nutrition(**numbers)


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
    missing = sorted(_REQUIRED_KEYS - set(raw))
    if missing:
        r.error(f"missing required keys {missing}")

    ingredient_id = r.text("id")
    if ingredient_id and not _SLUG_RE.match(ingredient_id):
        r.error("'id' must be an English slug (lowercase letters, digits, '_')")

    allergens = r.code_set("allergens", ALLERGENS, required=True)
    declared_flags = r.code_set("diet_flags", DIET_FLAGS, required=True)
    family = r.code_set("family", FAMILIES, required=False)
    precautionary = r.code_set(
        "precautionary", ALLERGENS | DIET_FLAGS | PRECAUTIONARY_FAMILIES, required=False
    )
    declared = allergens | declared_flags | {FAMILY_PREFIX + f for f in family}
    not_declared = sorted(precautionary - declared)
    if not_declared:
        r.error(
            f"precautionary items {not_declared} must also be in 'allergens', "
            "'diet_flags' or 'family' (a precaution must block like any other value)"
        )

    naturally_lactose_free = r.flag("naturally_lactose_free")
    if "milk" in allergens and "lactose" not in declared_flags and not naturally_lactose_free:
        r.error("has the 'milk' allergen: declare 'lactose' or 'naturally_lactose_free: true'")
    if "lactose" in declared_flags and naturally_lactose_free:
        r.error("declares both 'lactose' and 'naturally_lactose_free: true'")

    purchase_unit = r.choice("purchase_unit", PURCHASE_UNITS, required=False)
    purchase_unit_g = r.positive_number("purchase_unit_g")
    if purchase_unit_g is not None and purchase_unit is None:
        r.error("'purchase_unit_g' needs a 'purchase_unit'")

    nutrition = r.nutrition()
    nutrition_source = r.choice("nutrition_source", NUTRITION_SOURCES, required=False) or "none"
    if nutrition is None and nutrition_source != "none":
        r.error(f"'nutrition_source' is {nutrition_source!r} but 'nutrition_per_100g' is missing")
    if nutrition is not None and nutrition_source == "none":
        r.error("'nutrition_per_100g' needs a 'nutrition_source' other than 'none'")

    sources = r.code_set("sources", SOURCES, required=True)
    if "sources" in raw and not sources:
        r.error("'sources' must cite at least one source")

    ingredient = Ingredient(
        id=ingredient_id,
        name_it=r.text("name_it"),
        name_en=r.text("name_en"),
        synonyms_it=r.text_list("synonyms_it"),
        synonyms_en=r.text_list("synonyms_en"),
        allergens=allergens,
        diet_flags=declared_flags | implied_flags(allergens),
        precautionary=precautionary,
        family=tuple(sorted(family)),
        aisle=r.choice("aisle", AISLES, required=True) or "",
        default_unit=r.choice("default_unit", UNITS, required=True) or "",
        scale_type=r.choice("scale_type", SCALE_TYPES, required=True) or "",
        density_g_per_ml=r.positive_number("density_g_per_ml"),
        piece_weight_g=r.positive_number("piece_weight_g"),
        shelf_life_days=r.positive_int("shelf_life_days"),
        purchase_unit=purchase_unit,
        purchase_unit_g=purchase_unit_g,
        package_size=r.positive_int("package_size"),
        staple_candidate=r.flag("staple_candidate"),
        naturally_lactose_free=naturally_lactose_free,
        nutrition_per_100g=nutrition,
        nutrition_source=nutrition_source,
        sources=tuple(sorted(sources)),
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
