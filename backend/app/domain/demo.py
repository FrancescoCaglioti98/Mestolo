"""Demo data (T53, PIANO.md §8): pure rules, no I/O, no clock.

The demo content is ``app/seed/demo.yaml`` (recipes, two weeks of plan, a started pantry,
some ratings). This module validates it (``parse_demo``) and turns its relative days into
dates from the client's ``today``:

- ``planned_meals``: the week before the week of ``today`` is planned as written; the
  week of ``today`` too for the days before ``today``; from ``today`` on only the meals
  of ``FUTURE_MEALS`` (dinners), so the lunches stay empty for "Proponimi" and the
  shopping list has the dinners until Sunday. Leftovers only with their origin.
- ``rated_meals``: the ratings of the planned meals already done (date < ``today``).
- ``dated_purchases`` and ``stocks_day``: the pantry events, on days counted from the
  Monday of the week of ``today``.

The loader that sends all this through the public API is ``app.services.demo``.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from app.domain.limits import MAX_SERVINGS
from app.domain.plan import DINNER, MEALS, week_start
from app.domain.recipes import RECIPE_CATEGORIES

#: From ``today`` on, only these meals of the week are planned: the others stay empty
#: for "Proponimi" (T25: it proposes only empty slots from today on).
FUTURE_MEALS: Final[tuple[str, ...]] = (DINNER,)

WEEKDAYS: Final[tuple[str, ...]] = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
WEEKS: Final[tuple[str, ...]] = ("past_week", "current_week")
DIFFICULTIES: Final[tuple[str, ...]] = ("easy", "medium", "hard")
VERDICTS: Final[tuple[str, ...]] = ("liked", "disliked")
EFFORTS: Final[tuple[str, ...]] = ("easy", "right", "too_complex")
QUANTITY_UNITS: Final[tuple[str, ...]] = ("g", "ml", "piece", "pack")

MealKind = Literal["recipe", "leftover", "out", "free"]


class DemoDataError(ValueError):
    """The demo file is not valid (a bug of ``app/seed/demo.yaml``, caught by the tests)."""


@dataclass(frozen=True)
class DemoRecipe:
    title: str
    category: str
    tags: tuple[str, ...]
    servings: int
    prep_min: int | None
    cook_min: int | None
    difficulty: str | None
    notes: str
    ingredients_text: str
    steps_text: str
    favorite: bool
    to_try: bool

    def body(self) -> dict[str, object]:
        """The ``RecipeIn`` body of ``POST /api/recipes`` (docs/API.md, "Ricette")."""
        return {
            "title": self.title,
            "category": self.category,
            "tags": list(self.tags),
            "servings": self.servings,
            "prep_min": self.prep_min,
            "cook_min": self.cook_min,
            "difficulty": self.difficulty,
            "notes": self.notes,
            "language": "it",
            "ingredients_text": self.ingredients_text,
            "steps_text": self.steps_text,
        }


@dataclass(frozen=True)
class Rating:
    verdict: str
    stars: int | None = None
    effort: str | None = None
    make_again: bool | None = None

    def details(self) -> dict[str, object]:
        """The body of ``PATCH /api/cards/{slot_id}/details`` (only the details given)."""
        values: dict[str, object | None] = {
            "stars": self.stars,
            "effort": self.effort,
            "make_again": self.make_again,
        }
        return {key: value for key, value in values.items() if value is not None}


@dataclass(frozen=True)
class MealEntry:
    weekday: int
    meal: str
    kind: MealKind
    recipe: str | None = None
    guests: tuple[str, ...] = ()
    extra_servings: int = 0
    #: ``(weekday, meal)`` of the origin, for ``kind = leftover``.
    leftovers_of: tuple[int, str] | None = None
    rating: Rating | None = None


@dataclass(frozen=True)
class Quantity:
    amount: float
    unit: str


@dataclass(frozen=True)
class PurchaseEntry:
    day: int
    product: str
    quantity: Quantity | None
    expires_in: int | None
    stock: bool


@dataclass(frozen=True)
class DemoData:
    recipes: tuple[DemoRecipe, ...]
    #: ``WEEKS`` → the meals of that week.
    weeks: Mapping[str, tuple[MealEntry, ...]]
    stocks_day: int
    stocks: tuple[str, ...]
    purchases: tuple[PurchaseEntry, ...]

    def titles(self) -> frozenset[str]:
        return frozenset(recipe.title for recipe in self.recipes)


@dataclass(frozen=True)
class PlannedMeal:
    """A demo meal on a real day."""

    date: dt.date
    meal: str
    entry: MealEntry
    #: The day and meal of the origin, for leftovers.
    origin: tuple[dt.date, str] | None = None

    def people(self, household_size: int) -> int:
        return min(MAX_SERVINGS, household_size + len(self.entry.guests))

    def servings(self, household_size: int) -> int:
        return min(MAX_SERVINGS, self.people(household_size) + self.entry.extra_servings)


@dataclass(frozen=True)
class DatedPurchase:
    day: dt.date
    product: str
    quantity: Quantity | None
    expires_on: dt.date | None
    stock: bool

    def body(self) -> dict[str, object]:
        """The body of ``POST /api/pantry/products`` (docs/API.md, "Dispensa")."""
        body: dict[str, object] = {"ingredient_id": self.product}
        if self.quantity is not None:
            body["quantity"] = {"amount": self.quantity.amount, "unit": self.quantity.unit}
        if self.expires_on is not None:
            body["expires_on"] = self.expires_on.isoformat()
        return body


# --- dates ------------------------------------------------------------------------------


def week_monday(week: str, today: dt.date) -> dt.date:
    """The Monday of a demo week: the week of ``today`` or the one before."""
    monday = week_start(today)
    return monday - dt.timedelta(days=7) if week == "past_week" else monday


def is_planned(day: dt.date, meal: str, today: dt.date) -> bool:
    """A meal of the demo is planned if it is before ``today`` or one of ``FUTURE_MEALS``."""
    return day < today or meal in FUTURE_MEALS


def planned_meals(data: DemoData, today: dt.date) -> list[PlannedMeal]:
    """The demo meals on real days (by date and meal), leftovers only with their origin."""
    planned: list[PlannedMeal] = []
    for week in WEEKS:
        monday = week_monday(week, today)
        for entry in data.weeks[week]:
            day = monday + dt.timedelta(days=entry.weekday)
            if not is_planned(day, entry.meal, today):
                continue
            origin = None
            if entry.leftovers_of is not None:
                origin_day = monday + dt.timedelta(days=entry.leftovers_of[0])
                if not is_planned(origin_day, entry.leftovers_of[1], today):
                    continue
                origin = (origin_day, entry.leftovers_of[1])
            planned.append(PlannedMeal(day, entry.meal, entry, origin))
    return sorted(planned, key=lambda m: (m.date, MEALS.index(m.meal)))


def rated_meals(meals: Sequence[PlannedMeal], today: dt.date) -> list[PlannedMeal]:
    """The planned meals with a rating that are already done (their card opened)."""
    return [m for m in meals if m.entry.rating is not None and m.date < today]


def card_day(meal: PlannedMeal) -> dt.date:
    """A day on which the card of a done meal is open: the day after the meal (T50)."""
    return meal.date + dt.timedelta(days=1)


def stocks_day(data: DemoData, today: dt.date) -> dt.date:
    return week_start(today) + dt.timedelta(days=data.stocks_day)


def dated_purchases(data: DemoData, today: dt.date) -> list[DatedPurchase]:
    """The demo purchases on real days, in day order (never after ``today``)."""
    monday = week_start(today)
    dated = [
        DatedPurchase(
            day=monday + dt.timedelta(days=p.day),
            product=p.product,
            quantity=p.quantity,
            expires_on=None if p.expires_in is None else today + dt.timedelta(days=p.expires_in),
            stock=p.stock,
        )
        for p in data.purchases
    ]
    return sorted((p for p in dated if p.day <= today), key=lambda p: p.day)


# --- parsing ----------------------------------------------------------------------------


def _mapping(value: object, where: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or not all(isinstance(k, str) for k in value):
        raise DemoDataError(f"{where}: expected a mapping")
    return value


def _str(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DemoDataError(f"{where}: expected a non-empty string")
    return value


def _int(value: object, where: str, *, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise DemoDataError(f"{where}: expected an integer in {low}..{high}")
    return value


def _optional_int(value: object, where: str, *, low: int, high: int) -> int | None:
    return None if value is None else _int(value, where, low=low, high=high)


def _bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise DemoDataError(f"{where}: expected true or false")
    return value


def _choice(value: object, choices: Sequence[str], where: str) -> str:
    if value not in choices:
        raise DemoDataError(f"{where}: expected one of {', '.join(choices)}")
    assert isinstance(value, str)
    return value


def _strings(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise DemoDataError(f"{where}: expected a list")
    return tuple(_str(item, f"{where}[{i}]") for i, item in enumerate(value))


def _check_keys(raw: Mapping[str, object], allowed: set[str], where: str) -> None:
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise DemoDataError(f"{where}: unknown keys {', '.join(unknown)}")


_RECIPE_KEYS = {
    "title",
    "category",
    "tags",
    "servings",
    "prep_min",
    "cook_min",
    "difficulty",
    "notes",
    "ingredients",
    "steps",
    "favorite",
    "to_try",
}


def _recipe(raw: object, where: str) -> DemoRecipe:
    data = _mapping(raw, where)
    _check_keys(data, _RECIPE_KEYS, where)
    difficulty = data.get("difficulty")
    return DemoRecipe(
        title=_str(data.get("title"), f"{where}.title").strip(),
        category=_choice(data.get("category"), RECIPE_CATEGORIES, f"{where}.category"),
        tags=_strings(data.get("tags", []), f"{where}.tags"),
        servings=_int(data.get("servings"), f"{where}.servings", low=1, high=MAX_SERVINGS),
        prep_min=_optional_int(data.get("prep_min"), f"{where}.prep_min", low=0, high=1440),
        cook_min=_optional_int(data.get("cook_min"), f"{where}.cook_min", low=0, high=1440),
        difficulty=None
        if difficulty is None
        else _choice(difficulty, DIFFICULTIES, f"{where}.difficulty"),
        notes=str(data.get("notes") or ""),
        ingredients_text=_str(data.get("ingredients"), f"{where}.ingredients"),
        steps_text=_str(data.get("steps"), f"{where}.steps"),
        favorite=_bool(data.get("favorite", False), f"{where}.favorite"),
        to_try=_bool(data.get("to_try", False), f"{where}.to_try"),
    )


def _rating(raw: object, where: str) -> Rating:
    data = _mapping(raw, where)
    _check_keys(data, {"verdict", "stars", "effort", "make_again"}, where)
    effort = data.get("effort")
    make_again = data.get("make_again")
    return Rating(
        verdict=_choice(data.get("verdict"), VERDICTS, f"{where}.verdict"),
        stars=_optional_int(data.get("stars"), f"{where}.stars", low=1, high=5),
        effort=None if effort is None else _choice(effort, EFFORTS, f"{where}.effort"),
        make_again=None if make_again is None else _bool(make_again, f"{where}.make_again"),
    )


def _meal_ref(value: object, where: str) -> tuple[int, str]:
    parts = _str(value, where).split()
    if len(parts) != 2 or parts[0] not in WEEKDAYS or parts[1] not in MEALS:
        raise DemoDataError(f"{where}: expected '<weekday> <meal>'")
    return WEEKDAYS.index(parts[0]), parts[1]


_MEAL_KEYS = {"recipe", "guests", "extra_servings", "rating", "leftovers_of", "kind"}


def _meal(raw: object, weekday: int, meal: str, where: str) -> MealEntry:
    data = _mapping(raw, where)
    _check_keys(data, _MEAL_KEYS, where)
    if "leftovers_of" in data:
        _check_keys(data, {"leftovers_of"}, where)
        origin = _meal_ref(data["leftovers_of"], f"{where}.leftovers_of")
        if (origin[0], MEALS.index(origin[1])) >= (weekday, MEALS.index(meal)):
            raise DemoDataError(f"{where}: leftovers must come after their meal")
        return MealEntry(weekday, meal, "leftover", leftovers_of=origin)
    if "kind" in data:
        _check_keys(data, {"kind"}, where)
        kind = _choice(data["kind"], ("out", "free"), f"{where}.kind")
        return MealEntry(weekday, meal, "out" if kind == "out" else "free")
    rating = data.get("rating")
    return MealEntry(
        weekday,
        meal,
        "recipe",
        recipe=_str(data.get("recipe"), f"{where}.recipe").strip(),
        guests=_strings(data.get("guests", []), f"{where}.guests"),
        extra_servings=_int(
            data.get("extra_servings", 0), f"{where}.extra_servings", low=0, high=MAX_SERVINGS
        ),
        rating=None if rating is None else _rating(rating, f"{where}.rating"),
    )


def _week(raw: object, where: str) -> tuple[MealEntry, ...]:
    data = _mapping(raw, where)
    _check_keys(data, set(WEEKDAYS), where)
    entries: list[MealEntry] = []
    for weekday, name in enumerate(WEEKDAYS):
        if name not in data:
            continue
        day = _mapping(data[name], f"{where}.{name}")
        _check_keys(day, set(MEALS), f"{where}.{name}")
        for meal in MEALS:
            if meal in day:
                entries.append(_meal(day[meal], weekday, meal, f"{where}.{name}.{meal}"))
    by_key = {(e.weekday, e.meal): e for e in entries}
    for entry in entries:
        if entry.leftovers_of is not None:
            origin = by_key.get(entry.leftovers_of)
            if origin is None or origin.kind != "recipe":
                raise DemoDataError(f"{where}: leftovers of a meal without a recipe")
    return tuple(entries)


def _quantity(raw: object, where: str) -> Quantity:
    data = _mapping(raw, where)
    _check_keys(data, {"amount", "unit"}, where)
    amount = data.get("amount")
    if not isinstance(amount, int | float) or isinstance(amount, bool) or amount <= 0:
        raise DemoDataError(f"{where}.amount: expected a positive number")
    return Quantity(float(amount), _choice(data.get("unit"), QUANTITY_UNITS, f"{where}.unit"))


def _purchase(raw: object, where: str) -> PurchaseEntry:
    data = _mapping(raw, where)
    _check_keys(data, {"day", "product", "quantity", "expires_in", "stock"}, where)
    quantity = data.get("quantity")
    return PurchaseEntry(
        day=_int(data.get("day"), f"{where}.day", low=-14, high=-1),
        product=_str(data.get("product"), f"{where}.product"),
        quantity=None if quantity is None else _quantity(quantity, f"{where}.quantity"),
        expires_in=_optional_int(data.get("expires_in"), f"{where}.expires_in", low=0, high=365),
        stock=_bool(data.get("stock", False), f"{where}.stock"),
    )


def parse_demo(raw: object) -> DemoData:
    """Validate the content of ``app/seed/demo.yaml``."""
    data = _mapping(raw, "demo")
    _check_keys(data, {"recipes", "plan", "pantry"}, "demo")
    recipes_raw = data.get("recipes")
    if not isinstance(recipes_raw, list) or not recipes_raw:
        raise DemoDataError("demo.recipes: expected a non-empty list")
    recipes = tuple(_recipe(r, f"demo.recipes[{i}]") for i, r in enumerate(recipes_raw))
    titles = [r.title for r in recipes]
    if len(set(titles)) != len(titles):
        raise DemoDataError("demo.recipes: titles must be unique")

    plan = _mapping(data.get("plan"), "demo.plan")
    _check_keys(plan, set(WEEKS), "demo.plan")
    weeks = {week: _week(plan.get(week, {}), f"demo.plan.{week}") for week in WEEKS}
    for week, entries in weeks.items():
        for entry in entries:
            if entry.recipe is not None and entry.recipe not in titles:
                raise DemoDataError(f"demo.plan.{week}: unknown recipe {entry.recipe!r}")

    pantry = _mapping(data.get("pantry"), "demo.pantry")
    _check_keys(pantry, {"stocks_day", "stocks", "purchases"}, "demo.pantry")
    purchases_raw = pantry.get("purchases", [])
    if not isinstance(purchases_raw, list):
        raise DemoDataError("demo.pantry.purchases: expected a list")
    return DemoData(
        recipes=recipes,
        weeks=weeks,
        stocks_day=_int(pantry.get("stocks_day"), "demo.pantry.stocks_day", low=-14, high=-1),
        stocks=_strings(pantry.get("stocks", []), "demo.pantry.stocks"),
        purchases=tuple(
            _purchase(p, f"demo.pantry.purchases[{i}]") for i, p in enumerate(purchases_raw)
        ),
    )
