"""Wishes of the week on the database (T23, PIANO.md §4.4).

Thin layer over ``app.domain.wishes``: it reads and writes the ``week_wishes`` row of a
week and reads the pantry (``services.pantry.read_pantry``) to add the automatic
ingredients to use. **No rule lives here.** The API is ``app.api.wishes``; the contract
is in ``docs/API.md`` ("Voglie").

- ``read_wishes`` / ``save_wishes``: the row of the week plus the automatic
  ingredients of the client's ``today`` (never stored).
- ``proposal_wishes``: the ``Wishes`` input of Proponimi (T25).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlmodel import Session, select

from app.domain import wishes as domain
from app.domain.catalog import Catalog, Ingredient, normalize
from app.domain.proposals import Wishes
from app.domain.recipes import clean_tags
from app.domain.wishes import ChosenIngredient, PantryToUse
from app.models.plan import WeekWishes
from app.services import pantry as pantry_service
from app.services.catalog import get_catalog


class WishesError(Exception):
    """An error of the wishes for the API: HTTP status, code and params."""

    def __init__(self, code: str, params: Mapping[str, object], *, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.params = dict(params)
        self.status = status


@dataclass(frozen=True, slots=True)
class IngredientView:
    """An ingredient to use with the names to show (catalog names, or the text)."""

    key: str
    ingredient_id: str | None
    text: str
    name_it: str
    name_en: str
    reason: domain.ToUseReason | None = None
    until: dt.date | None = None


@dataclass(frozen=True, slots=True)
class WishesView:
    week_start: dt.date
    tags: tuple[str, ...]
    words: tuple[str, ...]
    ingredients: tuple[IngredientView, ...]
    from_pantry: tuple[IngredientView, ...]


@dataclass(frozen=True, slots=True)
class IngredientIn:
    """An ingredient of ``PUT /api/wishes``: exactly one of the two is set."""

    ingredient_id: str | None = None
    text: str | None = None


# --- reading -------------------------------------------------------------------------


def _row(session: Session, week_start: dt.date) -> WeekWishes | None:
    return session.exec(select(WeekWishes).where(WeekWishes.week_start == week_start)).first()


def _chosen(stored: Sequence[Any]) -> tuple[ChosenIngredient, ...]:
    items = [
        ChosenIngredient(ingredient_id=item.get("ingredient_id"), text=item.get("text") or "")
        for item in stored
        if isinstance(item, dict)
    ]
    return domain.unique_ingredients(i for i in items if i.ingredient_id or i.text)


def _automatic(
    session: Session, today: dt.date, week_start: dt.date, chosen: Sequence[ChosenIngredient]
) -> tuple[PantryToUse, ...]:
    if not domain.week_in_reach(week_start, today):
        return ()  # no need to read the pantry
    catalog = get_catalog()
    products = [
        (pantry_service.domain_product(view.row, catalog), view.state)
        for view in pantry_service.read_pantry(session, today)
    ]
    return domain.pantry_to_use(products, today, week_start, chosen={c.key for c in chosen})


def _view(
    catalog: Catalog,
    key: str,
    ingredient_id: str | None,
    text: str,
    item: PantryToUse | None = None,
) -> IngredientView:
    ingredient = catalog.get(ingredient_id) if ingredient_id else None
    name_it = ingredient.name_it if ingredient else text or key
    name_en = ingredient.name_en if ingredient else text or key
    return IngredientView(
        key=key,
        ingredient_id=ingredient.id if ingredient else None,
        text="" if ingredient else text or key,
        name_it=name_it,
        name_en=name_en,
        reason=None if item is None else item.reason,
        until=None if item is None else item.until,
    )


def _pantry_view(catalog: Catalog, item: PantryToUse) -> IngredientView:
    ingredient_id = item.item_key if catalog.get(item.item_key) is not None else None
    return _view(catalog, item.item_key, ingredient_id, "", item)


def read_wishes(session: Session, today: dt.date, week_start: dt.date) -> WishesView:
    """The wishes of the week starting on ``week_start`` (empty if never set)."""
    row = _row(session, week_start)
    catalog = get_catalog()
    chosen = _chosen(row.ingredients_to_use) if row else ()
    automatic = [
        _pantry_view(catalog, item) for item in _automatic(session, today, week_start, chosen)
    ]
    automatic.sort(key=lambda view: (view.until or week_start, normalize(view.name_it)))
    return WishesView(
        week_start=week_start,
        tags=tuple(row.tags) if row else (),
        words=tuple(row.words) if row else (),
        ingredients=tuple(_view(catalog, c.key, c.ingredient_id, c.text) for c in chosen),
        from_pantry=tuple(automatic),
    )


# --- writing -------------------------------------------------------------------------


def _resolve(catalog: Catalog, item: IngredientIn) -> ChosenIngredient:
    if item.ingredient_id is not None:
        ingredient: Ingredient | None = catalog.get(item.ingredient_id)
        if ingredient is None:
            raise WishesError("ingredient_not_found", {"id": item.ingredient_id}, status=404)
        return ChosenIngredient(ingredient_id=ingredient.id)
    text = domain.clean_text(item.text or "")
    found = catalog.lookup(text)
    if found is not None:
        return ChosenIngredient(ingredient_id=found.id)
    return ChosenIngredient(text=text)


def save_wishes(
    session: Session,
    today: dt.date,
    week_start: dt.date,
    *,
    tags: Sequence[str],
    words: Sequence[str],
    ingredients: Sequence[IngredientIn],
) -> WishesView:
    """Replace the wishes of the week (values already cleaned and checked by the API)."""
    catalog = get_catalog()
    chosen = domain.unique_ingredients(_resolve(catalog, item) for item in ingredients)
    row = _row(session, week_start) or WeekWishes(week_start=week_start)
    row.tags = list(clean_tags(tags))
    row.words = list(domain.clean_words(words))
    row.ingredients_to_use = [{"ingredient_id": c.ingredient_id, "text": c.text} for c in chosen]
    session.add(row)
    session.commit()
    return read_wishes(session, today, week_start)


# --- Proponimi (T25) -----------------------------------------------------------------


def proposal_wishes(session: Session, today: dt.date, week_start: dt.date) -> Wishes:
    """The ``wishes`` argument of ``proposals.propose_week`` / ``change_proposal``:
    the wishes chosen by hand plus the automatic ingredients of the pantry."""
    row = _row(session, week_start)
    chosen = _chosen(row.ingredients_to_use) if row else ()
    catalog = get_catalog()
    automatic = [
        (item, item.item_key if catalog.get(item.item_key) is not None else None)
        for item in _automatic(session, today, week_start, chosen)
    ]
    return domain.proposal_wishes(
        row.tags if row else (), row.words if row else (), chosen, automatic
    )
