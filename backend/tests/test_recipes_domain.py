"""Recipe book rules (``app.domain.recipes``, T10): pure functions, no database."""

import datetime as dt

import pytest

from app.domain.recipes import (
    QUICK_MINUTES,
    RECIPE_CATEGORIES,
    MealRecord,
    RatingRecord,
    RecipeFacts,
    RecipeFilters,
    RecipeStats,
    clean_tags,
    fts_query,
    is_done,
    is_quick,
    is_upcoming,
    matches_filters,
    recipe_stats,
    search_prefixes,
    tag_suggestions,
    total_minutes,
)

TODAY = dt.date(2026, 12, 14)


def meal(
    days: int, kind: str = "recipe", *, skipped: bool = False, cooked: bool = False
) -> MealRecord:
    return MealRecord(on=TODAY + dt.timedelta(days=days), kind=kind, skipped=skipped, cooked=cooked)


def test_categories_are_the_seven_of_d5_in_order() -> None:
    assert RECIPE_CATEGORIES == (
        "appetizer",
        "first_course",
        "main_course",
        "single_course",
        "side_dish",
        "dessert",
        "other",
    )


@pytest.mark.parametrize(
    ("prep", "cook", "total", "quick"),
    [
        (10, 20, 30, True),  # exactly QUICK_MINUTES is quick
        (10, 21, 31, False),
        (None, 25, 25, True),  # a missing time counts 0
        (40, None, 40, False),
        (None, None, None, False),  # unknown total: not quick
        (0, 0, 0, True),
    ],
)
def test_total_time_and_quick(
    prep: int | None, cook: int | None, total: int | None, quick: bool
) -> None:
    assert QUICK_MINUTES == 30
    assert total_minutes(prep, cook) == total
    assert is_quick(prep, cook) is quick


def test_tags_are_cleaned_deduplicated_and_keep_their_order() -> None:
    assert clean_tags(["  Pesce ", "al  forno", "pesce", "", "   ", "PESCE", "veloce"]) == (
        "pesce",
        "al forno",
        "veloce",
    )


def test_tag_suggestions_most_used_first_then_alphabetical() -> None:
    tags = [["pesce", "veloce"], ["veloce", "forno"], ["veloce"], ["àrrosto", "pesce", "pesce"]]
    assert tag_suggestions(tags) == ("veloce", "pesce", "àrrosto", "forno")


def test_a_meal_is_done_when_its_date_passed_or_it_was_cooked() -> None:
    assert is_done(meal(-1), TODAY)
    assert not is_done(meal(0), TODAY)  # today's meal: not yet (the client's today)
    assert is_done(meal(0, cooked=True), TODAY)  # cooked with the cooking mode
    assert is_done(meal(3, cooked=True), TODAY)


def test_skipped_and_non_recipe_meals_are_never_done() -> None:
    assert not is_done(meal(-1, skipped=True), TODAY)
    assert not is_done(meal(-1, skipped=True, cooked=True), TODAY)
    for kind in ("empty", "leftover", "free", "out"):
        assert not is_done(meal(-2, kind), TODAY)


def test_upcoming_meals_are_from_today_not_cooked_not_skipped() -> None:
    assert is_upcoming(meal(0), TODAY)
    assert is_upcoming(meal(5), TODAY)
    assert not is_upcoming(meal(-1), TODAY)
    assert not is_upcoming(meal(0, cooked=True), TODAY)
    assert not is_upcoming(meal(0, skipped=True), TODAY)
    assert not is_upcoming(meal(2, "leftover"), TODAY)


def test_stats_count_done_meals_and_ratings() -> None:
    meals = [meal(-10), meal(-3), meal(-2, skipped=True), meal(-1, "leftover"), meal(0), meal(4)]
    ratings = [
        RatingRecord("liked", 5),
        RatingRecord("liked", 4),
        RatingRecord("disliked", None),
        RatingRecord("liked", None),
    ]
    assert recipe_stats(meals, ratings, TODAY) == RecipeStats(
        times_cooked=2,
        last_cooked_on=TODAY - dt.timedelta(days=3),
        liked=3,
        disliked=1,
        stars_avg=4.5,
        stars_count=2,
    )


def test_stats_follow_the_clients_today() -> None:
    meals = [meal(0), meal(1)]
    assert recipe_stats(meals, [], TODAY).times_cooked == 0
    later = recipe_stats(meals, [], TODAY + dt.timedelta(days=2))
    assert (later.times_cooked, later.last_cooked_on) == (2, TODAY + dt.timedelta(days=1))


def test_stats_without_history() -> None:
    assert recipe_stats([], [], TODAY) == RecipeStats()


def test_stars_average_has_one_decimal() -> None:
    ratings = [RatingRecord("liked", 5), RatingRecord("liked", 4), RatingRecord("liked", 4)]
    assert recipe_stats([], ratings, TODAY).stars_avg == 4.3


FACTS = RecipeFacts(
    id=1,
    title="Pasta e zucchine",
    category="first_course",
    is_favorite=True,
    to_try=False,
    prep_min=10,
    cook_min=15,
    times_cooked=2,
)


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        (RecipeFilters(), True),
        (RecipeFilters(favorite=True), True),
        (RecipeFilters(to_try=True), False),
        (RecipeFilters(quick=True), True),
        (RecipeFilters(never_cooked=True), False),
        (RecipeFilters(category="first_course"), True),
        (RecipeFilters(category="dessert"), False),
        (RecipeFilters(favorite=True, quick=True, category="first_course"), True),
        (RecipeFilters(favorite=True, never_cooked=True), False),
    ],
)
def test_quick_filters_combine_with_and(filters: RecipeFilters, expected: bool) -> None:
    assert matches_filters(FACTS, filters) is expected


@pytest.mark.parametrize(
    ("query", "prefixes"),
    [
        ("zucchine", ("zucchin",)),
        ("Zucchina", ("zucchin",)),
        ("ZUCCHINI", ("zucchin",)),
        ("uova", ("uov",)),
        ("eggs", ("egg",)),
        ("tomatoes", ("tomato",)),
        ("caffè", ("caff",)),
        ("riso", ("ris",)),
        ("pan", ("pan",)),  # short words stay as written
        ("re", ("re",)),
        ("pasta, zucchine!", ("past", "zucchin")),
        ("zucchine zucchina", ("zucchin",)),
        ("d'oliva", ("d", "oliv")),
        ("", ()),
        ("  ?!* ", ()),
        ('"zucchine" OR NEAR(', ("zucchin", "or", "near")),
    ],
)
def test_search_prefixes(query: str, prefixes: tuple[str, ...]) -> None:
    assert search_prefixes(query) == prefixes


def test_fts_query_quotes_every_prefix() -> None:
    assert fts_query(("zucchin", "past")) == '"zucchin"* "past"*'
