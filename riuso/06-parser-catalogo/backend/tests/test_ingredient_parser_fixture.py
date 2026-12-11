"""Parser accuracy on the fixture of real-looking lines (T11, PIANO §8 acceptance criteria).

- at least 95% of the lines give exactly the expected result (ingredient,
  quantity, unit, optional flag and, where written, note);
- **zero** lines mapped to a wrong ingredient: a line mapped to an id other than
  the expected one, or mapped at all when it must stay unmapped. An unmapped
  line where a mapping was expected lowers the accuracy but is not "wrong".
"""

from __future__ import annotations

import math
from functools import cache
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.domain.catalog import Catalog
from app.domain.ingredient_parser import parse_ingredients, parse_line
from app.services.catalog import get_catalog

FIXTURE = Path(__file__).parent / "fixtures" / "parser_lines.yaml"
MIN_LINES = 150
MIN_ACCURACY = 0.95


@cache
def _fixture() -> dict[str, Any]:
    data = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _lines() -> list[dict[str, Any]]:
    lines = _fixture()["lines"]
    assert isinstance(lines, list)
    return lines


def _mismatches(case: dict[str, Any], catalog: Catalog) -> list[str]:
    result = parse_line(case["text"], catalog).line
    problems: list[str] = []
    if result.ingredient_id != case["id"]:
        problems.append(f"id {result.ingredient_id!r} != {case['id']!r}")
    expected_q = case.get("q")
    if expected_q is None:
        if result.quantity is not None:
            problems.append(f"quantity {result.quantity!r} != None")
    elif result.quantity is None or not math.isclose(result.quantity, expected_q, rel_tol=1e-6):
        problems.append(f"quantity {result.quantity!r} != {expected_q!r}")
    if result.unit != case.get("unit"):
        problems.append(f"unit {result.unit!r} != {case.get('unit')!r}")
    if result.optional != case.get("opt", False):
        problems.append(f"optional {result.optional!r}")
    if "note" in case and result.note != case["note"]:
        problems.append(f"note {result.note!r} != {case['note']!r}")
    return problems


def test_fixture_is_large_and_varied() -> None:
    lines = _lines()
    assert len(lines) >= MIN_LINES
    texts = [case["text"] for case in lines]
    assert len(set(texts)) == len(texts), "duplicate lines in the fixture"
    catalog = get_catalog()
    for case in lines:
        assert case["id"] is None or case["id"] in catalog, case
    unmapped = sum(1 for case in lines if case["id"] is None)
    assert unmapped >= 40, "the fixture must test many lines that must stay unmapped"
    assert sum(1 for case in lines if "q" in case) >= 80


def test_zero_lines_mapped_to_a_wrong_ingredient() -> None:
    catalog = get_catalog()
    wrong = []
    for case in _lines():
        got = parse_line(case["text"], catalog).line.ingredient_id
        if got is not None and got != case["id"]:
            wrong.append(f"{case['text']!r}: mapped to {got!r}, expected {case['id']!r}")
    assert wrong == [], "\n".join(wrong)


def test_at_least_95_percent_of_lines_have_the_expected_result() -> None:
    catalog = get_catalog()
    failures = []
    for case in _lines():
        problems = _mismatches(case, catalog)
        if problems:
            failures.append(f"{case['text']!r}: {'; '.join(problems)}")
    accuracy = 1 - len(failures) / len(_lines())
    print(f"parser fixture: {len(_lines()) - len(failures)}/{len(_lines())} = {accuracy:.1%}")
    assert accuracy >= MIN_ACCURACY, "\n".join(failures)


@pytest.mark.parametrize("case", _fixture()["sections"], ids=lambda c: c["text"].split("\n")[0])
def test_fixture_sections(case: dict[str, Any]) -> None:
    parsed = parse_ingredients(case["text"], get_catalog())
    assert [p.line.group for p in parsed] == case["groups"]
