"""Meal cards and ratings (PIANO.md §4.9, §4.8 rule 8, T50): pure functions, no I/O.

A done meal (``recipes.is_done``: a ``recipe`` slot, not skipped, before the client's
``today`` or cooked) has a card "Com'erano? 👍 👎" with the fresh products it used as
chips. Nothing about a card is mandatory (PIANO.md §1): an ignored card writes nothing.

- ``has_card``, ``card_ends_on``, ``is_open``: which meals have a card and when it is
  shown (the day after the meal; the same day too if it was cooked with the cooking
  mode). A card disappears ``CARD_DAYS`` days after the meal.
- ``ignored_on``: the day a card without a verdict counts as ignored (it expired, or it
  was closed with the ✕).
- ``card_chip``, ``finished_on_card``: the fresh chips of a card.
- ``ignored_card_events``: for every ignored card, a synthetic ``fresh_uncertain`` event
  (never stored) for each fresh product the card showed, on ``ignored_on``; the pantry
  service merges them with ``merge_events`` (before the other events of that day), so
  the product becomes "incerto" until the next alignment: never "finito", never a
  higher estimate (PIANO.md §4.8 P2).
- ``rating_counts``: whether a rating counts in the statistics (not a meal skipped
  afterwards, not a meal whose recipe was changed).
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

from app.domain.pantry import Event, PantryState, Product, Use, estimate, shows_on_card
from app.domain.recipes import RECIPE_KIND, MealRecord, is_done
from app.domain.types import RecipeId, SlotId

#: A card without an answer disappears this many days after the meal (PIANO.md §3, §4.9).
CARD_DAYS: Final = 2

_FINISHED_TYPES: Final = frozenset({"finished", "fresh_finished"})


@dataclass(frozen=True, slots=True)
class CardMeal:
    """What the card rules need of a plan slot and of its card.

    ``answered``: the slot has a rating for its current recipe (the verdict 👍/👎);
    ``dismissed_on``: local day the card was closed with the ✕ (``None`` if never).
    """

    slot_id: SlotId
    on: date
    kind: str
    skipped: bool
    cooked: bool
    answered: bool = False
    dismissed_on: date | None = None

    @property
    def record(self) -> MealRecord:
        return MealRecord(self.on, self.kind, self.skipped, self.cooked)


def has_card(meal: CardMeal, today: date) -> bool:
    """A done meal has a card; skipped, leftover, free, out, empty and future meals don't."""
    return is_done(meal.record, today)


def card_ends_on(meal: CardMeal) -> date:
    """The first day the card is no longer shown: ``CARD_DAYS`` after the meal."""
    return meal.on + timedelta(days=CARD_DAYS)


def is_open(meal: CardMeal, today: date) -> bool:
    """The card is shown and takes answers: done, not expired, not closed by ``today``."""
    if not has_card(meal, today) or today >= card_ends_on(meal):
        return False
    return meal.dismissed_on is None or meal.dismissed_on > today


def ignored_on(meal: CardMeal, today: date) -> date | None:
    """The day a card **without a verdict** counts as ignored, if it is ``today`` or before.

    That is the day it expires, or the day it was closed with the ✕ if earlier — but
    never before the day after the meal (so the chips are those the card showed once
    the meal was done). ``None``: the card has a verdict, the meal has no card, or the
    card is still open.
    """
    if meal.answered or not has_card(meal, today):
        return None
    day = card_ends_on(meal)
    if meal.dismissed_on is not None:
        day = min(day, max(meal.dismissed_on, meal.on + timedelta(days=1)))
    return day if day <= today else None


def card_chip(state: PantryState) -> bool:
    """A fresh product the card shows as a chip to tap when finished (§4.9, rule 9).

    ``pantry.shows_on_card`` (fresh, not finished, without a quantity or near zero),
    known to the pantry: a product never aligned has nothing to finish.
    """
    return state.status != "sconosciuto" and shows_on_card(state)


def last_finished(events: Iterable[Event]) -> Event | None:
    """The last "finished" answer among ``events`` (in time order)."""
    found: Event | None = None
    for event in events:
        if event.type in _FINISHED_TYPES:
            found = event
    return found


def finished_on_card(state: PantryState, last_finish: Event | None, meal_on: date) -> bool:
    """The product is "finito" because of a card tapped from the day of the meal on.

    ``last_finish`` is the product's last "finished" event (``last_finished``); the
    card shows it as a selected chip, and only such a tap can be undone from a card.
    """
    return (
        state.status == "finito"
        and last_finish is not None
        and last_finish.source == "card"
        and last_finish.on >= meal_on
        and state.aligned_on == last_finish.on
    )


def ignored_card_events(
    cards: Iterable[CardMeal],
    meal_products: Mapping[SlotId, Collection[str]],
    products: Mapping[str, Product],
    events: Mapping[str, Sequence[Event]],
    uses: Mapping[str, Sequence[Use]],
    today: date,
) -> dict[str, tuple[Event, ...]]:
    """Synthetic ``fresh_uncertain`` events of the ignored cards, by ``item_key``.

    ``meal_products``: the products each done meal uses (``item_key``); ``products``,
    ``events`` and ``uses``: the pantry's inputs of the estimate (real events only).
    For a card ignored on day ``U`` (``ignored_on``), a fresh product gets an event on
    ``U`` if the card showed it as a chip at the end of the day before (``card_chip`` of
    the estimate from the events and uses before ``U``). A product aligned again on
    ``U`` or later (a purchase, "ce l'ho", "finito") is left alone: the later answer
    wins anyway. The events are not saved and never lower anything but the confidence.
    """
    found: dict[str, list[Event]] = {}
    aligned: dict[str, date | None] = {}
    for card in cards:
        day = ignored_on(card, today)
        if day is None:
            continue
        for key in sorted(meal_products.get(card.slot_id, ())):
            product = products.get(key)
            if product is None or product.kind != "fresh":
                continue
            own_events, own_uses = events.get(key, ()), uses.get(key, ())
            if key not in aligned:
                aligned[key] = estimate(product, own_events, own_uses, today).aligned_on
            last = aligned[key]
            if last is None or last >= day:
                continue
            before = estimate(
                product,
                [e for e in own_events if e.on < day],
                [u for u in own_uses if u.on < day],
                day,
            )
            if card_chip(before):
                found.setdefault(key, []).append(Event("fresh_uncertain", day, source="card"))
    return {key: tuple(dict.fromkeys(items)) for key, items in found.items()}


def merge_events(
    events: Mapping[str, Sequence[Event]], synthetic: Mapping[str, Sequence[Event]]
) -> dict[str, list[Event]]:
    """``events`` with the ``synthetic`` ones, in day order; on the same day the synthetic
    events come first (a purchase or an answer of that day wins over an ignored card)."""
    merged: dict[str, list[Event]] = {key: list(items) for key, items in events.items()}
    for key, extra in synthetic.items():
        ordered = [(e.on, 0, i, e) for i, e in enumerate(extra)]
        ordered += [(e.on, 1, i, e) for i, e in enumerate(merged.get(key, ()))]
        ordered.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
        merged[key] = [entry[3] for entry in ordered]
    return merged


def rating_counts(
    rating_recipe_id: RecipeId, slot: MealRecord | None, slot_recipe_id: RecipeId | None
) -> bool:
    """A rating counts in the statistics (and for Proponimi) unless its meal was marked
    "saltato" afterwards or now has another recipe; a rating without a slot (cooking
    outside the plan, T52) always counts."""
    if slot is None:
        return True
    return slot.kind == RECIPE_KIND and slot_recipe_id == rating_recipe_id and not slot.skipped
