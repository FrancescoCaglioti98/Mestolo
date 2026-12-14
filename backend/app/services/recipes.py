"""Recipe book on the database (T10): save, search, statistics, delete, aliases, photo.

Thin layer around the pure rules: the parser (``app.domain.ingredient_parser``), the
scaling (``app.domain.scaling``) and the recipe rules (``app.domain.recipes``). The API
is ``app.api.recipes``; the contract is in ``docs/API.md`` ("Ricette").

- Ingredients and steps are saved from **text** (what the editor pastes): every save
  replaces all the lines of the recipe, parsed with the user's aliases, and writes
  ``catalog_terms`` (the search by ingredient reads them through ``recipe_fts``).
- Every line is saved with ``mapping_source = parser``: a correction is an **alias**
  (``save_alias``) that applies to every line with the same name, in every recipe,
  and survives a later save or re-parse (docs/DECISIONI.md, T10).
- Changing the dose of a recipe (lines, servings, an alias) keeps the old version for
  the meals already cooked (``meal_dose``, D11): the pantry counts them as they were.
- "Done" meals and their statistics are derived from ``meal_slot`` with the client's
  ``today`` (``app.domain.recipes.is_done``); nothing is stored.
- Deleting a recipe hides it (``recipe.deleted_at``) and empties only its upcoming
  plan meals; the past and cooked ones keep it, with its lines and ratings, for the
  statistics and the pantry uses (``delete_recipe``, docs/DECISIONI.md, FIX-8). Every
  reading of the recipe book goes through ``active_recipes``/``load_recipe``.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import text
from sqlmodel import Session, col, select
from sqlmodel.sql.expression import SelectOfScalar

from app.domain.catalog import Catalog
from app.domain.ingredient_parser import (
    catalog_terms,
    parse_ingredients,
    parse_line,
    parse_steps,
)
from app.domain.recipe_import import normalize_source_url
from app.domain.recipes import (
    MealRecord,
    RatingRecord,
    RecipeFacts,
    RecipeFilters,
    clean_tags,
    cooking_history,
    fts_query,
    is_upcoming,
    matches_filters,
    search_prefixes,
    tag_suggestions,
    title_sort_key,
)
from app.domain.types import IngredientId
from app.models.base import utcnow
from app.models.enums import MappingSource, SlotKind
from app.models.plan import MealSlot
from app.models.recipes import IngredientAlias, Recipe, RecipeIngredient, RecipeStep
from app.services import cooking_state
from app.services.card_state import valid_ratings
from app.services.recipe_lines import (
    keep_past_doses,
    load_aliases,
    reanalyze_lines,
    recipe_dose,
)
from app.services.recipe_photos import photo_version, remove_photo_file
from app.services.settings import read_settings

#: Column weights of the search ranking (bm25): title, tags, line text, catalog names.
SEARCH_WEIGHTS = (10.0, 5.0, 1.0, 1.0)


@dataclass(frozen=True, slots=True)
class RecipeInput:
    """The editable fields of a recipe (``POST``/``PUT``), already validated by the API."""

    title: str
    category: str
    servings: int
    tags: Sequence[str] = ()
    prep_min: int | None = None
    cook_min: int | None = None
    difficulty: str | None = None
    notes: str = ""
    source_url: str | None = None
    language: str | None = None  # None = the language of the settings
    ingredients_text: str = ""
    steps_text: str = ""


# --- reading ---------------------------------------------------------------------------


def active_recipes() -> SelectOfScalar[Recipe]:
    """The recipes of the recipe book: the deleted ones (``deleted_at``) are left out."""
    return select(Recipe).where(col(Recipe.deleted_at).is_(None))


def load_recipe(session: Session, recipe_id: int) -> Recipe | None:
    """A recipe of the recipe book; ``None`` if it does not exist or was deleted."""
    recipe = session.get(Recipe, recipe_id)
    if recipe is None or recipe.deleted_at is not None:
        return None
    return recipe


def ingredient_rows(session: Session, recipe_id: int) -> list[RecipeIngredient]:
    statement = (
        select(RecipeIngredient)
        .where(RecipeIngredient.recipe_id == recipe_id)
        .order_by(col(RecipeIngredient.position))
    )
    return list(session.exec(statement).all())


def step_rows(session: Session, recipe_id: int) -> list[RecipeStep]:
    statement = (
        select(RecipeStep)
        .where(RecipeStep.recipe_id == recipe_id)
        .order_by(col(RecipeStep.position))
    )
    return list(session.exec(statement).all())


def _meal_record(slot: MealSlot) -> MealRecord:
    return MealRecord(
        on=slot.date, kind=slot.kind, skipped=slot.skipped, cooked=slot.cooked_at is not None
    )


def meals_by_recipe(session: Session, recipe_id: int | None = None) -> dict[int, list[MealRecord]]:
    """The plan meals with a recipe, grouped by recipe (one recipe if ``recipe_id``),
    plus the cookings outside the plan (T52, always done: they count in the statistics,
    "mai cucinate" and the history of Proponimi like a meal cooked with the cooking mode).
    """
    statement = select(MealSlot).where(col(MealSlot.recipe_id).is_not(None))
    if recipe_id is not None:
        statement = statement.where(MealSlot.recipe_id == recipe_id)
    grouped: dict[int, list[MealRecord]] = defaultdict(list)
    for slot in session.exec(statement):
        assert slot.recipe_id is not None
        grouped[slot.recipe_id].append(_meal_record(slot))
    for cooked_id, records in cooking_state.meal_records(session, recipe_id).items():
        grouped[cooked_id].extend(records)
    return grouped


def rating_records(session: Session, recipe_id: int) -> list[RatingRecord]:
    """The ratings of the recipe that count (T50: not those of a meal skipped afterwards
    or whose recipe changed, ``card_state.valid_ratings``)."""
    return [
        RatingRecord(verdict=r.verdict, stars=r.stars) for r in valid_ratings(session, recipe_id)
    ]


def tags_in_use(session: Session) -> tuple[str, ...]:
    """Every tag of the recipe book, the most used first."""
    return tag_suggestions(recipe.tags for recipe in session.exec(active_recipes()))


# --- search ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Found:
    """A recipe of the list with its cooking history (as of ``today``)."""

    recipe: Recipe
    times_cooked: int
    last_cooked_on: dt.date | None


def _search_ids(session: Session, query: str) -> list[int] | None:
    """Ids matching ``query`` in ``recipe_fts``, best first; ``None`` = no search."""
    prefixes = search_prefixes(query)
    if not prefixes:
        return None
    weights = ", ".join(str(w) for w in SEARCH_WEIGHTS)
    rows = session.connection().execute(
        text(
            "SELECT rowid FROM recipe_fts WHERE recipe_fts MATCH :match "
            f"ORDER BY bm25(recipe_fts, {weights}), rowid"
        ),
        {"match": fts_query(prefixes)},
    )
    return [int(row[0]) for row in rows]


def search_recipes(
    session: Session, *, query: str, filters: RecipeFilters, today: dt.date
) -> list[Found]:
    """The list of PIANO.md §4.1: search by name/ingredient and quick filters."""
    ranked = _search_ids(session, query)
    recipes = {r.id: r for r in session.exec(active_recipes())}
    history = meals_by_recipe(session)
    order = (
        ranked
        if ranked is not None
        else sorted(recipes, key=lambda rid: title_sort_key(recipes[rid].title))
    )
    found: list[Found] = []
    for recipe_id in order:
        recipe = recipes.get(recipe_id)
        if recipe is None or recipe.id is None:
            continue
        times, last = cooking_history(history.get(recipe.id, ()), today)
        facts = RecipeFacts(
            id=recipe.id,
            title=recipe.title,
            category=recipe.category,
            is_favorite=recipe.is_favorite,
            to_try=recipe.to_try,
            prep_min=recipe.prep_min,
            cook_min=recipe.cook_min,
            times_cooked=times,
        )
        if matches_filters(facts, filters):
            found.append(Found(recipe=recipe, times_cooked=times, last_cooked_on=last))
    return found


# --- saving ----------------------------------------------------------------------------


def _write_lines(
    session: Session, catalog: Catalog, recipe_id: int, ingredients_text: str, steps_text: str
) -> None:
    """Replace the ingredient lines and the steps of a recipe with the parsed text."""
    for row in ingredient_rows(session, recipe_id):
        session.delete(row)
    for step_row in step_rows(session, recipe_id):
        session.delete(step_row)
    session.flush()
    aliases = load_aliases(session)
    for position, parse in enumerate(parse_ingredients(ingredients_text, catalog, aliases=aliases)):
        line = parse.line
        session.add(
            RecipeIngredient(
                recipe_id=recipe_id,
                position=position,
                group=line.group,
                raw_text=line.raw_text,
                quantity=line.quantity,
                unit=line.unit,
                ingredient_id=line.ingredient_id,
                mapping_source=MappingSource.PARSER,
                note=line.note,
                optional=line.optional,
                catalog_terms=catalog_terms(catalog, line.ingredient_id),
            )
        )
    for position, step in enumerate(parse_steps(steps_text)):
        session.add(
            RecipeStep(recipe_id=recipe_id, position=position, group=step.group, text=step.text)
        )


def _apply(session: Session, recipe: Recipe, data: RecipeInput) -> None:
    recipe.title = data.title.strip()
    recipe.category = data.category
    recipe.tags = list(clean_tags(data.tags))
    recipe.servings = data.servings
    recipe.prep_min = data.prep_min
    recipe.cook_min = data.cook_min
    recipe.difficulty = data.difficulty
    recipe.notes = data.notes
    recipe.source_url = data.source_url
    # Duplicates of the import from a link (T12) are found on the normalized address.
    recipe.source_url_normalized = (
        None if data.source_url is None else normalize_source_url(data.source_url)
    )
    recipe.language = data.language or read_settings(session).language


def create_recipe(session: Session, catalog: Catalog, data: RecipeInput) -> Recipe:
    recipe = Recipe(title="", category="", servings=1, language="it")
    _apply(session, recipe, data)
    session.add(recipe)
    session.flush()
    assert recipe.id is not None
    _write_lines(session, catalog, recipe.id, data.ingredients_text, data.steps_text)
    session.commit()
    session.refresh(recipe)
    return recipe


def update_recipe(
    session: Session, catalog: Catalog, recipe: Recipe, data: RecipeInput, today: dt.date
) -> Recipe:
    """Save the edited recipe. If its dose (lines or servings) changes, the meals already
    cooked keep the old one (D11, ``keep_past_doses`` with the client's ``today``)."""
    assert recipe.id is not None
    before = recipe_dose(session, recipe.id)
    _apply(session, recipe, data)
    recipe.updated_at = utcnow()
    session.add(recipe)
    _write_lines(session, catalog, recipe.id, data.ingredients_text, data.steps_text)
    session.flush()
    if recipe_dose(session, recipe.id) != before:
        keep_past_doses(session, {recipe.id: before}, today)
    session.commit()
    session.refresh(recipe)
    return recipe


def set_flags(
    session: Session, recipe: Recipe, *, is_favorite: bool | None, to_try: bool | None
) -> Recipe:
    """Quick actions of the recipe page: favorite and "da provare" (with its date)."""
    if is_favorite is not None:
        recipe.is_favorite = is_favorite
    if to_try is not None and to_try != recipe.to_try:
        recipe.to_try = to_try
        recipe.to_try_since = utcnow() if to_try else None
    recipe.updated_at = utcnow()
    session.add(recipe)
    session.commit()
    session.refresh(recipe)
    return recipe


def delete_recipe(session: Session, recipe: Recipe, today: dt.date) -> None:
    """Delete a recipe (PIANO.md §4.1): hidden, its upcoming meals empty, its drafts gone.

    Only the meals announced by the confirmation (``future_meals``: from ``today``,
    the client's, on, not skipped and not cooked, ``is_upcoming``) become empty. The
    other slots keep the recipe: the past and cooked meals (statistics, pantry uses
    of §4.8, which need its lines) and the leftovers, which T20 signals when their
    origin changes (§4.5). So the recipe row, its lines, steps and ratings stay,
    marked with ``deleted_at``; the photo file is removed after the commit.
    """
    recipe_id = recipe.id
    assert recipe_id is not None
    for slot in session.exec(select(MealSlot).where(MealSlot.recipe_id == recipe_id)):
        if not is_upcoming(_meal_record(slot), today):
            continue
        slot.kind = SlotKind.EMPTY
        slot.recipe_id = None
        slot.cooked_at = None
        slot.skipped = False
        session.add(slot)
    for slot in session.exec(select(MealSlot).where(MealSlot.draft_recipe_id == recipe_id)):
        slot.draft_recipe_id = None
        slot.draft_reasons = []
        session.add(slot)
    rejected_by = text(
        "EXISTS (SELECT 1 FROM json_each(meal_slot.draft_rejected) AS r WHERE r.value = :rid)"
    ).bindparams(rid=recipe_id)
    for slot in session.exec(select(MealSlot).where(rejected_by)):
        slot.draft_rejected = [rid for rid in slot.draft_rejected if rid != recipe_id]
        session.add(slot)
    photo = recipe.photo
    recipe.photo = None
    recipe.deleted_at = utcnow()
    session.add(recipe)
    session.commit()
    remove_photo_file(photo)


# --- photo -----------------------------------------------------------------------------


def photo_url(recipe: Recipe) -> str | None:
    """URL of the recipe's photo; it changes with every new photo (``?v=``)."""
    version = photo_version(recipe)
    if version is None or recipe.id is None:
        return None
    return f"/api/recipes/{recipe.id}/photo?v={version}"


def set_photo(session: Session, recipe: Recipe, relative: str | None) -> Recipe:
    """Make ``relative`` (a file written by ``write_photo_file``) the photo; ``None`` removes it.

    The previous file is deleted after the commit. Also used by the import (T12).
    """
    previous = recipe.photo
    recipe.photo = relative
    recipe.updated_at = utcnow()
    session.add(recipe)
    session.commit()
    session.refresh(recipe)
    if previous and previous != relative:
        remove_photo_file(previous)
    return recipe


# --- aliases ---------------------------------------------------------------------------


class LineWithoutNameError(ValueError):
    """The line has no name to correct (e.g. only "q.b.")."""


@dataclass(frozen=True, slots=True)
class AliasSaved:
    name: str
    ingredient_id: IngredientId | None
    lines_updated: int


def save_alias(
    session: Session,
    catalog: Catalog,
    line: str,
    ingredient_id: IngredientId | None,
    today: dt.date,
) -> AliasSaved:
    """Correct the recognition of a line: an alias on its name, then re-parse every line.

    ``ingredient_id`` must be in the catalog (checked by the caller) or ``None``
    ("nessuno"). Every saved line with the same name, in every recipe, follows; the
    meals already cooked keep the old dose (D11, ``today`` = the client's day).
    """
    name = parse_line(line, catalog).name
    if not name:
        raise LineWithoutNameError(line)
    alias = session.get(IngredientAlias, name)
    if alias is None:
        alias = IngredientAlias(text=name, ingredient_id=ingredient_id)
    else:
        alias.ingredient_id = ingredient_id
    session.add(alias)
    session.commit()
    updated = reanalyze_lines(session, catalog, change_day=today)
    return AliasSaved(name=name, ingredient_id=ingredient_id, lines_updated=updated)
