"""Catalog schema and validation (PIANO.md §3, T05): every invalid entry is rejected.

These tests use small synthetic catalogs; the real YAML is tested in
``test_catalog_data.py``.
"""

from typing import Any

import pytest

from app.domain.catalog import (
    ALLERGEN_IMPLIED_FLAGS,
    ALLERGENS,
    DIET_FLAGS,
    CatalogError,
    compute_version,
    implied_flags,
    normalize,
    parse_catalog,
)
from app.domain.diets import DIET_FORBIDDEN_FLAGS, DIETS
from app.services.catalog import load_catalog_text, prudent_comments


def entry(**overrides: Any) -> dict[str, Any]:
    """A minimal valid entry; ``overrides`` replace or add keys (``None`` removes one)."""
    base: dict[str, Any] = {
        "id": "carrot",
        "name_it": "carota",
        "name_en": "carrot",
        "allergens": [],
        "diet_flags": [],
        "aisle": "produce",
        "default_unit": "piece",
        "scale_type": "piece",
        "sources": ["general"],
    }
    for key, value in overrides.items():
        if value is None:
            base.pop(key, None)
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


def test_minimal_entry_is_valid_with_safe_defaults() -> None:
    catalog = parse_catalog(catalog_of(entry()))
    carrot = catalog.get("carrot")
    assert carrot is not None
    assert carrot.allergens == frozenset()
    assert carrot.precautionary == frozenset()
    assert carrot.staple_candidate is False
    assert carrot.naturally_lactose_free is False
    assert carrot.nutrition_source == "none"
    assert carrot.family == ()
    assert carrot.purchase_unit is None


def test_all_optional_fields_are_read() -> None:
    catalog = parse_catalog(
        catalog_of(
            entry(
                id="basil",
                name_it="basilico",
                name_en="basil",
                synonyms_it=["basilico fresco"],
                synonyms_en=["fresh basil"],
                family=["tomato"],
                default_unit="g",
                scale_type="linear",
                density_g_per_ml=0.5,
                piece_weight_g=1,
                shelf_life_days=5,
                purchase_unit="bunch",
                purchase_unit_g=30,
                package_size=1,
                staple_candidate=True,
                nutrition_per_100g={
                    "kcal": 23,
                    "protein_g": 3.2,
                    "carbs_g": 2.7,
                    "fat_g": 0.6,
                    "fiber_g": 1.6,
                    "salt_g": 0,
                },
                nutrition_source="usda",
            )
        )
    )
    basil = catalog.get("basil")
    assert basil is not None
    assert basil.purchase_unit == "bunch" and basil.purchase_unit_g == 30
    assert basil.nutrition_per_100g is not None and basil.nutrition_per_100g.kcal == 23
    assert basil.synonyms_it == ("basilico fresco",)
    assert basil.staple_candidate is True
    assert basil.family == ("tomato",)


def test_fish_allergen_without_fish_flag_gets_the_flag_after_loading() -> None:
    """PIANO §8 T05 CA: a test entry with allergen fish and no fish flag ends up with it."""
    catalog = parse_catalog(
        catalog_of(
            entry(
                id="test_fish",
                name_it="pesce di prova",
                name_en="test fish",
                allergens=["fish"],
                diet_flags=[],
            )
        )
    )
    fish = catalog.get("test_fish")
    assert fish is not None
    assert "fish" in fish.diet_flags


@pytest.mark.parametrize(
    ("allergen", "flag"),
    [
        ("fish", "fish"),
        ("crustaceans", "shellfish"),
        ("molluscs", "shellfish"),
        ("milk", "dairy"),
        ("eggs", "egg"),
        ("gluten", "gluten"),
    ],
)
def test_every_implied_flag_is_added(allergen: str, flag: str) -> None:
    extra = {"naturally_lactose_free": True} if allergen == "milk" else {}
    catalog = parse_catalog(catalog_of(entry(allergens=[allergen], **extra)))
    carrot = catalog.get("carrot")
    assert carrot is not None
    assert flag in carrot.diet_flags


def test_implied_flags_table_covers_plan_section_3() -> None:
    assert dict(ALLERGEN_IMPLIED_FLAGS) == {
        "fish": {"fish"},
        "crustaceans": {"shellfish"},
        "molluscs": {"shellfish"},
        "milk": {"dairy"},
        "eggs": {"egg"},
        "gluten": {"gluten"},
    }
    assert implied_flags(["peanuts", "tree_nuts", "celery"]) == frozenset()
    assert implied_flags(["molluscs", "milk"]) == {"shellfish", "dairy"}


def test_allowed_values_match_plan() -> None:
    assert len(ALLERGENS) == 14
    assert "animal_rennet" in DIET_FLAGS and "slaughter_derived" in DIET_FLAGS


def test_diets_are_the_plan_constants() -> None:
    assert frozenset({"vegetarian", "vegan", "pescatarian", "gluten_free", "lactose_free"}) == DIETS
    vegetarian = DIET_FORBIDDEN_FLAGS["vegetarian"]
    assert vegetarian == {"meat", "fish", "shellfish", "slaughter_derived", "animal_rennet"}
    assert DIET_FORBIDDEN_FLAGS["vegan"] == vegetarian | {"dairy", "egg", "honey", "animal_derived"}
    assert DIET_FORBIDDEN_FLAGS["pescatarian"] == {"meat", "slaughter_derived", "animal_rennet"}
    assert DIET_FORBIDDEN_FLAGS["gluten_free"] == {"gluten"}
    assert DIET_FORBIDDEN_FLAGS["lactose_free"] == {"lactose"}
    for flags in DIET_FORBIDDEN_FLAGS.values():
        assert flags <= DIET_FLAGS


# --- invalid entries: one test per rule -------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"allergens": ["nuts"]}, "'allergens' contains unknown values ['nuts']"),
        ({"allergens": ["milk", "milk"], "diet_flags": ["lactose"]}, "duplicates"),
        ({"diet_flags": ["vegetarian"]}, "'diet_flags' contains unknown values"),
        ({"aisle": "supermarket"}, "'aisle' has unknown value"),
        ({"default_unit": "kg"}, "'default_unit' has unknown value"),
        ({"scale_type": "quadratic"}, "'scale_type' has unknown value"),
        ({"purchase_unit": "crate"}, "'purchase_unit' has unknown value"),
        ({"purchase_unit_g": 30}, "'purchase_unit_g' needs a 'purchase_unit'"),
        ({"family": ["porc"]}, "'family' contains unknown values"),
        ({"family": "pork"}, "'family' must be a list"),  # D17: always a list
        ({"family": ["pork", "pork"]}, "'family' contains duplicates"),
        # a prudent family must be in 'family' too, and must be a known family
        ({"precautionary": ["family:garlic"]}, "must also be in 'allergens', 'diet_flags' or"),
        (
            {"family": ["garlic"], "precautionary": ["family:garlik"]},
            "'precautionary' contains unknown values",
        ),
        ({"family": ["garlic"], "precautionary": ["garlic"]}, "contains unknown values"),
        ({"sources": ["wikipedia"]}, "'sources' contains unknown values"),
        ({"sources": []}, "'sources' must cite at least one source"),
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
        ({"package_size": 0}, "'package_size' must be a positive integer"),
        ({"staple_candidate": "yes"}, "'staple_candidate' must be true or false"),
        ({"naturally_lactose_free": 1}, "'naturally_lactose_free' must be true or false"),
        ({"alergens": ["milk"]}, "unknown keys ['alergens']"),
        ({"allergens": None}, "missing required keys ['allergens']"),
        ({"diet_flags": None}, "missing required keys ['diet_flags']"),
        ({"aisle": None}, "missing required keys ['aisle']"),
        ({"sources": None}, "missing required keys ['sources']"),
        ({"allergens": "milk"}, "'allergens' must be a list"),
        ({"nutrition_source": "usda"}, "'nutrition_per_100g' is missing"),
        (
            {
                "nutrition_per_100g": {
                    "kcal": 1,
                    "protein_g": 1,
                    "carbs_g": 1,
                    "fat_g": 1,
                    "fiber_g": 1,
                    "salt_g": 1,
                }
            },
            "needs a 'nutrition_source' other than 'none'",
        ),
        ({"nutrition_per_100g": {"kcal": 1}, "nutrition_source": "usda"}, "exactly the keys"),
        (
            {
                "nutrition_per_100g": {
                    "kcal": -1,
                    "protein_g": 1,
                    "carbs_g": 1,
                    "fat_g": 1,
                    "fiber_g": 1,
                    "salt_g": 1,
                },
                "nutrition_source": "label",
            },
            "'nutrition_per_100g.kcal' must be a number >= 0",
        ),
        ({"nutrition_source": "guess"}, "'nutrition_source' has unknown value"),
    ],
)
def test_invalid_entry_is_rejected(overrides: dict[str, Any], fragment: str) -> None:
    assert_rejected(catalog_of(entry(**overrides)), fragment)


def test_milk_without_lactose_declaration_is_rejected() -> None:
    """A dairy product without a declaration must never look lactose-free by mistake."""
    assert_rejected(
        catalog_of(entry(allergens=["milk"], diet_flags=["dairy"])),
        "declare 'lactose' or 'naturally_lactose_free: true'",
    )


def test_milk_with_either_lactose_declaration_is_accepted() -> None:
    parse_catalog(catalog_of(entry(allergens=["milk"], diet_flags=["lactose"])))
    parse_catalog(catalog_of(entry(allergens=["milk"], naturally_lactose_free=True)))


def test_lactose_and_naturally_lactose_free_together_are_rejected() -> None:
    assert_rejected(
        catalog_of(entry(allergens=["milk"], diet_flags=["lactose"], naturally_lactose_free=True)),
        "declares both",
    )


def test_precaution_not_declared_in_allergens_or_flags_is_rejected() -> None:
    """D3: a precautionary item must also block, so it must be in allergens/diet_flags."""
    assert_rejected(
        catalog_of(entry(precautionary=["tree_nuts"])),
        "precautionary items ['tree_nuts'] must also be in",
    )
    assert_rejected(catalog_of(entry(precautionary=["meat"])), "precautionary items ['meat']")
    assert_rejected(catalog_of(entry(precautionary=["sugar"])), "unknown values ['sugar']")


def test_precaution_on_an_implied_flag_must_still_be_declared() -> None:
    # 'egg' is implied by 'eggs' but a precaution on it must be written explicitly.
    assert_rejected(
        catalog_of(entry(allergens=["eggs"], precautionary=["eggs", "egg"])),
        "precautionary items ['egg']",
    )


def test_duplicate_ids_are_rejected() -> None:
    assert_rejected(
        catalog_of(entry(), entry(name_it="carota bis", name_en="carrot bis")),
        "carrot: duplicate id",
    )


@pytest.mark.parametrize(
    "clashing_term",
    ["Carota", "CAROTA", "  carota  ", "càrota", "carrot"],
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
            catalog_of(entry(aisle="x"), entry(id="b", name_it="b", name_en="b", allergens=["x"]))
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
  - {id: carrot, name_it: carota, name_en: carrot, allergens: [], diet_flags: [], aisle: produce, default_unit: piece, scale_type: piece, sources: [general]}
  - {id: pine_nuts, name_it: pinoli, name_en: pine nuts, allergens: [tree_nuts], diet_flags: [], precautionary: [tree_nuts], aisle: pantry, default_unit: g, scale_type: linear, sources: [prudent_choice]}  # PRUDENT: not in the EU list
"""  # noqa: E501


def test_yaml_duplicate_key_is_rejected() -> None:
    """PyYAML would keep the last value: a second ``allergens: []`` would erase the first."""
    text = VALID_YAML.replace("allergens: [tree_nuts],", "allergens: [tree_nuts], allergens: [],")
    with pytest.raises(CatalogError, match="duplicate key 'allergens'"):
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


def test_prudent_comments_are_collected_per_entry() -> None:
    assert prudent_comments(VALID_YAML) == {"carrot": [], "pine_nuts": ["not in the EU list"]}


# --- normalization, version hash, lookup, search ------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Burro  d\u2019Arachidi", "burro d'arachidi"),
        ("  Caffè\tEspresso ", "caffe espresso"),
        ("BACCALÀ", "baccala"),
        ("Pâte Brisée", "pate brisee"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


def test_version_ignores_comments_and_formatting_but_not_data() -> None:
    base = load_catalog_text(VALID_YAML)
    reformatted = load_catalog_text("# a new comment\n" + VALID_YAML.replace("[]", "[ ]"))
    assert base.version == reformatted.version
    changed = load_catalog_text(VALID_YAML.replace("aisle: produce", "aisle: other"))
    assert changed.version != base.version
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


def test_families_groups_members() -> None:
    catalog = parse_catalog(
        catalog_of(
            entry(id="guanciale", name_it="guanciale", name_en="cheek", family=["pork"]),
            entry(id="lard", name_it="strutto", name_en="lard", family=["pork"]),
            entry(id="salami", name_it="salame", name_en="salami", family=["pork", "beef"]),
            entry(),
        )
    )
    # An entry with several families is a member of each (D17).
    assert catalog.families() == {"beef": ("salami",), "pork": ("guanciale", "lard", "salami")}
    salami = catalog.get("salami")
    assert salami is not None and salami.family == ("beef", "pork")


def test_prudent_family_is_accepted_when_declared() -> None:
    catalog = parse_catalog(
        catalog_of(entry(family=["garlic", "onion"], precautionary=["family:garlic"]))
    )
    carrot = catalog.get("carrot")
    assert carrot is not None
    assert carrot.family == ("garlic", "onion")
    assert carrot.precautionary == frozenset({"family:garlic"})
