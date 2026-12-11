"""Catalog schema and validation (PIANO.md §3, T06): every invalid entry is rejected.

These tests use small synthetic catalogs; the real YAML is tested in
``test_catalog_data.py``.
"""

from typing import Any

import pytest

from app.domain.catalog import (
    AISLES,
    DEFAULT_UNITS,
    KINDS,
    CatalogError,
    UsualPackage,
    compute_version,
    normalize,
    parse_catalog,
    unify_apostrophes,
)
from app.services.catalog import load_catalog_text

NULL = object()
"""Override value for an explicit YAML null (``~``): the key stays, with value ``None``."""


def entry(**overrides: Any) -> dict[str, Any]:
    """A minimal valid entry; ``overrides`` replace or add keys (``None`` removes one,
    ``NULL`` keeps it with value ``None``)."""
    base: dict[str, Any] = {
        "id": "carrot",
        "name_it": "carota",
        "name_en": "carrot",
        "aisle": "produce",
        "default_unit": "piece",
        "scale_type": "piece",
        "kind": "fresh",
        "shelf_life_days": 21,
    }
    for key, value in overrides.items():
        if value is None:
            base.pop(key, None)
        elif value is NULL:
            base[key] = None
        else:
            base[key] = value
    return base


def catalog_of(*entries: dict[str, Any]) -> dict[str, Any]:
    return {"schema_version": 1, "ingredients": list(entries)}


def assert_rejected(data: object, fragment: str) -> None:
    with pytest.raises(CatalogError) as info:
        parse_catalog(data)
    assert any(fragment in error for error in info.value.errors), info.value.errors


# --- valid data ------------------------------------------------------------------


def test_minimal_entry_is_valid_with_defaults() -> None:
    catalog = parse_catalog(catalog_of(entry()))
    carrot = catalog.get("carrot")
    assert carrot is not None
    assert carrot.kind == "fresh"
    assert carrot.shelf_life_days == 21
    assert carrot.stock_candidate is False
    assert carrot.usual_package is None
    assert carrot.purchase_unit is None
    assert carrot.synonyms_it == () and carrot.synonyms_en == ()


def test_all_optional_fields_are_read() -> None:
    catalog = parse_catalog(
        catalog_of(
            entry(
                id="basil",
                name_it="basilico",
                name_en="basil",
                synonyms_it=["basilico fresco"],
                synonyms_en=["fresh basil"],
                default_unit="g",
                scale_type="linear",
                density_g_per_ml=0.5,
                piece_weight_g=1,
                shelf_life_days=5,
                purchase_unit="bunch",
                purchase_unit_g=30,
                package_size=1,
            ),
            entry(
                id="rice",
                name_it="riso",
                name_en="rice",
                aisle="pantry",
                default_unit="g",
                scale_type="linear",
                kind="long_life",
                shelf_life_days=730,
                usual_package={"amount": 1000, "unit": "g"},
                stock_candidate=True,
            ),
        )
    )
    basil = catalog.get("basil")
    assert basil is not None
    assert basil.purchase_unit == "bunch" and basil.purchase_unit_g == 30
    assert basil.synonyms_it == ("basilico fresco",)
    assert basil.density_g_per_ml == 0.5 and basil.package_size == 1
    rice = catalog.get("rice")
    assert rice is not None
    assert rice.kind == "long_life"
    assert rice.usual_package == UsualPackage(amount=1000.0, unit="g")
    assert rice.stock_candidate is True


def test_allowed_values_match_plan() -> None:
    """PIANO.md §3: kinds, product units and starting aisles."""
    assert frozenset({"fresh", "long_life"}) == KINDS
    assert frozenset({"g", "ml", "piece"}) == DEFAULT_UNITS
    assert len(AISLES) == 12 and {"produce", "pantry", "spices", "household"} <= AISLES


# --- invalid entries: one test per rule -------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"kind": None}, "missing required keys ['kind']"),
        ({"shelf_life_days": None}, "missing required keys ['shelf_life_days']"),
        ({"aisle": None}, "missing required keys ['aisle']"),
        ({"default_unit": None}, "missing required keys ['default_unit']"),
        ({"scale_type": None}, "missing required keys ['scale_type']"),
        ({"name_it": None}, "missing required keys ['name_it']"),
        ({"kind": "frozen"}, "'kind' has unknown value 'frozen'"),
        ({"aisle": "supermarket"}, "'aisle' has unknown value"),
        ({"default_unit": "kg"}, "'default_unit' has unknown value"),
        ({"default_unit": "tsp"}, "'default_unit' has unknown value"),
        ({"scale_type": "quadratic"}, "'scale_type' has unknown value"),
        ({"purchase_unit": "crate"}, "'purchase_unit' has unknown value"),
        ({"purchase_unit_g": 30}, "'purchase_unit_g' needs a 'purchase_unit'"),
        ({"id": "Pine Nuts"}, "'id' must be an English slug"),
        ({"id": ""}, "'id' must be a non-empty string"),
        ({"name_it": "  "}, "'name_it' must be a non-empty string"),
        ({"name_en": False}, "'name_en' must be a non-empty string"),
        ({"synonyms_it": "carote"}, "'synonyms_it' must be a list"),
        ({"synonyms_en": ["ok", ""]}, "'synonyms_en' contains an invalid item"),
        ({"synonyms_it": [True]}, "'synonyms_it' contains an invalid item"),
        ({"density_g_per_ml": 0}, "'density_g_per_ml' must be a positive number"),
        ({"piece_weight_g": -5}, "'piece_weight_g' must be a positive number"),
        ({"piece_weight_g": True}, "'piece_weight_g' must be a positive number"),
        ({"shelf_life_days": 2.5}, "'shelf_life_days' must be a positive integer"),
        ({"shelf_life_days": 0}, "'shelf_life_days' must be a positive integer"),
        ({"package_size": 0}, "'package_size' must be a positive integer"),
        ({"stock_candidate": "yes"}, "'stock_candidate' must be true or false"),
        ({"stock_candidate": True}, "a 'stock_candidate' needs a 'usual_package'"),
        (
            {"stock_candidate": True, "usual_package": NULL},
            "a 'stock_candidate' needs a 'usual_package'",
        ),
        ({"usual_package": 500}, "'usual_package' must be a mapping"),
        ({"usual_package": {"amount": 6}}, "exactly 'amount' and 'unit'"),
        ({"usual_package": {"amount": 0, "unit": "piece"}}, "must be a positive number"),
        ({"usual_package": {"amount": 6, "unit": "pack"}}, "'usual_package.unit' has unknown"),
        ({"usual_package": {"amount": 500, "unit": "g"}}, "must be the default unit 'piece'"),
        ({"alergens": ["milk"]}, "unknown keys ['alergens']"),
    ],
)
def test_invalid_entry_is_rejected(overrides: dict[str, Any], fragment: str) -> None:
    assert_rejected(catalog_of(entry(**overrides)), fragment)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("allergens", []),
        ("diet_flags", []),
        ("family", ["onion"]),
        ("precautionary", ["milk"]),
        ("naturally_lactose_free", True),
        ("sources", ["general"]),
        ("staple_candidate", True),
        ("nutrition_per_100g", {"kcal": 1}),
    ],
)
def test_v2_safety_and_diet_fields_are_unknown_keys(key: str, value: object) -> None:
    """The v3 catalog has no allergen/diet fields: a leftover v2 key fails at startup."""
    assert_rejected(catalog_of(entry(**{key: value})), f"unknown keys ['{key}']")


def test_duplicate_ids_are_rejected() -> None:
    assert_rejected(
        catalog_of(entry(), entry(name_it="carota bis", name_en="carrot bis")),
        "carrot: duplicate id",
    )


@pytest.mark.parametrize(
    "clashing_term",
    ["Carota", "CAROTA", "  carota  ", "càrota", "carrot", "car\u200brot"],
)
def test_synonyms_must_be_unique_after_normalization(clashing_term: str) -> None:
    other = entry(id="other", name_it="altro", name_en="other", synonyms_it=[clashing_term])
    assert_rejected(catalog_of(entry(), other), "already belongs to carrot")


def test_same_term_twice_in_one_entry_is_allowed() -> None:
    catalog = parse_catalog(
        catalog_of(entry(id="tahini", name_it="tahina", name_en="tahini", synonyms_it=["tahini"]))
    )
    assert catalog.lookup("Tahini") is not None


def test_every_error_is_reported_at_once() -> None:
    with pytest.raises(CatalogError) as info:
        parse_catalog(
            catalog_of(entry(aisle="x"), entry(id="b", name_it="b", name_en="b", kind="x"))
        )
    assert len(info.value.errors) >= 2


@pytest.mark.parametrize(
    ("data", "fragment"),
    [
        ([], "must be a mapping"),
        ({"schema_version": 1}, "'ingredients' must be a non-empty list"),
        ({"schema_version": 1, "ingredients": []}, "'ingredients' must be a non-empty list"),
        ({"schema_version": 2, "ingredients": [entry()]}, "'schema_version' must be 1"),
        ({"schema_version": 1, "ingredients": [entry()], "extra": 1}, "unknown top-level keys"),
        ({"schema_version": 1, "ingredients": ["carrot"]}, "must be a mapping"),
    ],
)
def test_invalid_top_level_is_rejected(data: object, fragment: str) -> None:
    assert_rejected(data, fragment)


# --- YAML loading ------------------------------------------------------------------

VALID_YAML = """
schema_version: 1
ingredients:
  - {id: carrot, name_it: carota, name_en: carrot, aisle: produce, default_unit: piece, scale_type: piece, kind: fresh, shelf_life_days: 21}
  - {id: pine_nuts, name_it: pinoli, name_en: pine nuts, aisle: pantry, default_unit: g, scale_type: linear, kind: long_life, shelf_life_days: 180, usual_package: {amount: 100, unit: g}}
"""  # noqa: E501


def test_yaml_duplicate_key_is_rejected() -> None:
    """PyYAML would keep the last value: a second ``kind`` would silently win."""
    text = VALID_YAML.replace("kind: long_life,", "kind: long_life, kind: fresh,")
    with pytest.raises(CatalogError, match="duplicate key 'kind'"):
        load_catalog_text(text)


def test_yaml_syntax_error_is_a_catalog_error() -> None:
    with pytest.raises(CatalogError, match="invalid YAML"):
        load_catalog_text("schema_version: 1\ningredients: [ {id: x\n")


def test_yaml_unsafe_tags_are_refused() -> None:
    with pytest.raises(CatalogError, match="invalid YAML"):
        load_catalog_text("schema_version: !!python/object/apply:os.getcwd []\n")


def test_yaml_unquoted_boolean_word_is_rejected_as_a_name() -> None:
    """YAML 1.1 reads ``no`` as false: it must not become an ingredient name."""
    text = VALID_YAML.replace("name_it: carota", "name_it: no")
    with pytest.raises(CatalogError, match="'name_it' must be a non-empty string"):
        load_catalog_text(text)


# --- normalization, version hash, lookup, search ------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Burro  d\u2019Arachidi", "burro d'arachidi"),
        ("burro d\u200b\u02bcarachidi", "burro d'arachidi"),
        ("  Caffè\tEspresso ", "caffe espresso"),
        ("BACCALÀ", "baccala"),
        ("Pâte Brisée", "pate brisee"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


def test_unify_apostrophes_keeps_accents() -> None:
    assert unify_apostrophes("Caffè d\u2019orzo\u00ad") == "Caffè d'orzo"


def test_version_ignores_comments_and_formatting_but_not_data() -> None:
    base = load_catalog_text(VALID_YAML)
    reformatted = load_catalog_text("# a new comment\n" + VALID_YAML.replace(", ", ",  "))
    assert base.version == reformatted.version
    for change in (
        ("aisle: produce", "aisle: other"),
        ("kind: fresh", "kind: long_life"),
        ("amount: 100", "amount: 200"),
    ):
        changed = load_catalog_text(VALID_YAML.replace(*change))
        assert changed.version != base.version, change
    assert len(base.version) == 64
    assert compute_version(base) == base.version


def test_version_does_not_depend_on_entry_order() -> None:
    a = parse_catalog(catalog_of(entry(), entry(id="b", name_it="b", name_en="bb")))
    b = parse_catalog(catalog_of(entry(id="b", name_it="b", name_en="bb"), entry()))
    assert a.version == b.version


def test_lookup_and_get() -> None:
    catalog = load_catalog_text(VALID_YAML)
    assert catalog.get("missing") is None
    assert "carrot" in catalog and "missing" not in catalog
    found = catalog.lookup("  PINOLI ")
    assert found is not None and found.id == "pine_nuts"
    assert catalog.lookup("pino") is None  # lookup is exact, never a substring
    assert len(catalog) == 2 and {i.id for i in catalog} == {"carrot", "pine_nuts"}


def test_search_ranks_exact_then_prefix_then_word_then_substring() -> None:
    catalog = parse_catalog(
        catalog_of(
            entry(id="a", name_it="olio di semi", name_en="seed oil"),
            entry(id="b", name_it="olio", name_en="oil"),
            entry(id="c", name_it="crema olio", name_en="oil cream"),
            entry(id="d", name_it="petrolio", name_en="kerosene"),
            entry(id="e", name_it="riso", name_en="rice"),
        )
    )
    assert [i.id for i in catalog.search("OLIO", limit=10)] == ["b", "a", "c", "d"]
    assert [i.id for i in catalog.search("olio", limit=2)] == ["b", "a"]
    assert len(catalog.search("", limit=10)) == 5
    assert catalog.search("zzz", limit=10) == []
