"""``scripts/perf_check.py`` (``make perf``, T60) on a tiny kitchen.

The full measure (500 recipes, a year of events: a few minutes) is ``make perf``; this test
keeps the script working as the API changes: it generates the data through the public API
and measures the two routes.
"""

import json
from pathlib import Path

import perf_check


def test_generates_a_kitchen_and_measures_the_list_and_the_home(tmp_path: Path) -> None:
    out = tmp_path / "perf.json"
    code = perf_check.main(["--recipes", "8", "--weeks", "2", "--runs", "2", "--json", str(out)])
    report = json.loads(out.read_text())
    assert code == 0, report
    assert report["ok"] is True
    assert report["recipes"] == 8 and report["weeks"] == 2
    # Two weeks of history and the measured one: meals planned, the shop wrote events.
    assert report["planned_meals"] > 20
    assert report["pantry_events"] > report["pantry_products"] > 0
    routes = [timing["route"] for timing in report["timings"]]
    assert routes == ["GET /api/shopping", "home: GET /api/home + GET /api/cards"]
    assert all(0 < t["median_ms"] <= t["p95_ms"] < 500 for t in report["timings"])
