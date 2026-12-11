"""The real catalog ``app/seed/ingredients.yaml`` (PIANO.md §3 and §8 T06)."""

import pytest
from sqlmodel import Session, select

from app.domain.catalog import AISLES, DEFAULT_UNITS, KINDS, Catalog, Ingredient
from app.models.shopping import DEFAULT_AISLES, Aisle, ShoppingManualItem
from app.services.catalog import CATALOG_PATH, get_catalog

#: The 20+ most common stock products (PIANO.md §3, §4.8): each one needs a usual pack,
#: used when it is ticked as bought without a quantity.
COMMON_STOCK_PRODUCTS = (
    "rice",
    "pasta",
    "spaghetti",
    "flour",
    "sugar",
    "salt",
    "black_pepper",
    "olive_oil",
    "seed_oil",
    "wine_vinegar",
    "milk",  # UHT
    "coffee",
    "tomato_passata",
    "peeled_tomatoes",
    "chickpeas",  # legumes in a can
    "cannellini_beans",
    "lentils",
    "canned_tuna",
    "breadcrumbs",
    "vegetable_stock_cube",
    "butter",
    "parmigiano_reggiano",
    "egg",
)

#: Every field of the v2 catalog about allergens, diets, families and precautions.
V2_SAFETY_FIELDS = (
    "allergens",
    "diet_flags",
    "family",
    "precautionary",
    "naturally_lactose_free",
    "sources",
    "staple_candidate",
    "nutrition_per_100g",
    "nutrition_source",
)


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return get_catalog()


def entry(catalog: Catalog, ingredient_id: str) -> Ingredient:
    found = catalog.get(ingredient_id)
    assert found is not None, ingredient_id
    return found


def test_catalog_loads_with_at_least_the_v2_entries(catalog: Catalog) -> None:
    assert len(catalog) >= 404
    assert len(catalog.terms) >= 2400


def test_every_entry_has_kind_and_shelf_life(catalog: Catalog) -> None:
    for ingredient in catalog:
        assert ingredient.kind in KINDS, ingredient.id
        assert ingredient.shelf_life_days > 0, ingredient.id
        assert ingredient.default_unit in DEFAULT_UNITS, ingredient.id


def test_both_kinds_are_used_sensibly(catalog: Catalog) -> None:
    fresh = {"zucchini", "basil", "chicken", "salmon", "mozzarella", "bread", "fresh_milk"}
    long_life = {"rice", "pasta", "olive_oil", "salt", "canned_tuna", "peas", "milk", "butter"}
    for ingredient_id in fresh:
        assert entry(catalog, ingredient_id).kind == "fresh", ingredient_id
    for ingredient_id in long_life:
        assert entry(catalog, ingredient_id).kind == "long_life", ingredient_id


def test_no_v2_allergen_or_diet_field_in_the_yaml() -> None:
    text = CATALOG_PATH.read_text(encoding="utf-8")
    for field in V2_SAFETY_FIELDS:
        assert f"{field}:" not in text, field
    assert "PRUDENT" not in text


def test_no_v2_allergen_or_diet_field_in_the_entry_type() -> None:
    fields = set(Ingredient.__dataclass_fields__)
    assert fields.isdisjoint(V2_SAFETY_FIELDS)


@pytest.mark.parametrize("ingredient_id", COMMON_STOCK_PRODUCTS)
def test_common_stock_products_have_a_usual_package(catalog: Catalog, ingredient_id: str) -> None:
    ingredient = entry(catalog, ingredient_id)
    assert ingredient.usual_package is not None
    assert ingredient.usual_package.unit == ingredient.default_unit
    assert ingredient.stock_candidate is True


def test_usual_packages_are_realistic(catalog: Catalog) -> None:
    packages = {
        "rice": (1000, "g"),
        "pasta": (500, "g"),
        "milk": (1000, "ml"),
        "olive_oil": (1000, "ml"),
        "salt": (1000, "g"),
        "coffee": (250, "g"),
        "egg": (6, "piece"),
    }
    for ingredient_id, (amount, unit) in packages.items():
        package = entry(catalog, ingredient_id).usual_package
        assert package is not None, ingredient_id
        assert (package.amount, package.unit) == (amount, unit), ingredient_id


def test_stock_candidates_cover_the_typical_stocks(catalog: Catalog) -> None:
    stocks = {i.id for i in catalog if i.stock_candidate}
    assert {"salt", "olive_oil", "pasta", "rice", "coffee", "sugar", "flour"} <= stocks
    # the v2 staple candidates are kept (except tap water, which is never bought)
    v2_staples = {
        "flour",
        "sugar",
        "olive_oil",
        "seed_oil",
        "wine_vinegar",
        "balsamic_vinegar",
        "salt",
        "black_pepper",
        "nutmeg",
        "cinnamon",
        "chili_powder",
        "oregano",
        "bay_leaf",
    }
    assert v2_staples <= stocks
    assert "water" not in stocks
    # short enough to be confirmed one tap each at first use (PIANO.md §4.8)
    assert len(stocks) <= 30


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        # generic terms removed in v2 out of prudence, back in v3 (PIANO.md §8 T06)
        ("olio", "olive_oil"),
        ("brodo", "vegetable_broth"),
        ("brodo di carne", "meat_broth"),
        ("brodo di pollo", "meat_broth"),
        ("dado", "vegetable_stock_cube"),
        ("dado di carne", "meat_stock_cube"),
        ("prosciutto", "prosciutto_crudo"),
        ("pesce", "white_fish"),
        ("curry", "curry_powder"),
        ("panna da cucina", "cooking_cream"),
        ("salsa", "tomato_passata"),
        ("formaggio", "cheese"),
        ("lievito", "baking_powder"),
        ("vino", "white_wine"),
        ("macinato", "mixed_ground_meat"),
        ("tartufo", "truffle"),
        ("sottaceti", "pickled_vegetables"),
        ("frutta secca", "mixed_nuts"),
        ("affettati", "cold_cuts"),
        ("wurstel", "frankfurters"),
        ("oil", "olive_oil"),
        ("wine", "white_wine"),
    ],
)
def test_generic_terms_are_recognized(catalog: Catalog, term: str, expected: str) -> None:
    found = catalog.lookup(term)
    assert found is not None and found.id == expected


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        # Lezioni §6.1: products that differ for the pantry stay distinct
        ("burro di arachidi", "peanut_butter"),
        ("burro", "butter"),
        ("latte di mandorla", "almond_milk"),
        ("latte", "milk"),
        ("latte fresco", "fresh_milk"),
        ("brodo vegetale", "vegetable_broth"),
        ("dado vegetale", "vegetable_stock_cube"),
        ("pesca", "peach"),
        ("noce moscata", "nutmeg"),
        ("noci", "walnuts"),
        ("lievito di birra", "yeast"),
        ("panna", "cream"),
        ("formaggio grattugiato", "grated_cheese"),
        ("prosciutto cotto", "prosciutto_cotto"),
    ],
)
def test_products_that_differ_stay_distinct(catalog: Catalog, term: str, expected: str) -> None:
    found = catalog.lookup(term)
    assert found is not None and found.id == expected


def test_broth_is_liquid_and_the_cube_is_counted_in_pieces(catalog: Catalog) -> None:
    """Lezioni §6.1: "350 g di brodo" must never become "350 g di dado"."""
    assert entry(catalog, "vegetable_broth").default_unit == "ml"
    assert entry(catalog, "meat_broth").default_unit == "ml"
    assert entry(catalog, "vegetable_stock_cube").default_unit == "piece"
    assert entry(catalog, "meat_stock_cube").default_unit == "piece"


def test_catalog_aisles_exist_in_the_database(session: Session) -> None:
    """Catalog aisles (T06) = starting aisles of the database (T05).

    ``shopping_manual_item.aisle`` and ``aisle_override.aisle`` have a foreign key on
    ``aisle.key``: an item that takes the aisle of its catalog entry must find it there.
    """
    assert frozenset(DEFAULT_AISLES) == AISLES
    stored = set(session.exec(select(Aisle.key)).all())
    catalog_aisles = {ingredient.aisle for ingredient in get_catalog()}
    assert catalog_aisles <= stored
    for aisle in sorted(catalog_aisles):
        session.add(ShoppingManualItem(label=f"verify {aisle}", aisle=aisle))
    session.commit()  # the foreign key on aisle.key accepts every catalog aisle
