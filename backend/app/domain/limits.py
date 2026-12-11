"""Limits shared by the API and the UI steppers.

``MAX_SERVINGS`` is the largest number of people at a table or servings to cook: the
household size of the settings (T04), the people and servings of a meal (T20) and
``?servings=N`` of a recipe (T10). The frontend steppers use the same value
(``frontend/src/lib/limits.ts``); ``tests/test_limits.py`` keeps the two aligned.
"""

from typing import Final

MAX_SERVINGS: Final = 99
