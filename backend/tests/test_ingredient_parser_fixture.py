"""Parser accuracy on the fixture of real-looking lines (T07, PIANO.md §8 acceptance criteria).

At least 90% of the lines give exactly the expected result (ingredient, quantity,
unit, optional flag and, where written, note). The tolerant v3 has no "zero wrong
mappings" rule: a wrong mapping costs at most one shopping item (LEZIONI.md §6.1).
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
MIN_LINES = 300
MIN_ACCURACY = 0.90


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


def test_fixture_is_large_and_its_ids_exist() -> None:
    lines = _lines()
    assert len(lines) >= MIN_LINES
    texts = [case["text"] for case in lines]
    assert len(set(texts)) == len(texts), "duplicate lines in the fixture"
    catalog = get_catalog()
    for case in lines:
        assert case["id"] is None or case["id"] in catalog, case
    assert sum(1 for case in lines if "q" in case) >= 150


def test_at_least_90_percent_of_lines_have_the_expected_result() -> None:
    catalog = get_catalog()
    failures = []
    for case in _lines():
        problems = _mismatches(case, catalog)
        if problems:
            failures.append(f"{case['text']!r}: {'; '.join(problems)}")
    total = len(_lines())
    accuracy = 1 - len(failures) / total
    print(f"parser fixture: {total - len(failures)}/{total} = {accuracy:.1%}")
    assert accuracy >= MIN_ACCURACY, "\n".join(failures)


@pytest.mark.parametrize("case", _fixture()["sections"], ids=lambda c: c["text"].split("\n")[0])
def test_fixture_sections(case: dict[str, Any]) -> None:
    parsed = parse_ingredients(case["text"], get_catalog())
    assert [p.line.group for p in parsed] == case["groups"]
