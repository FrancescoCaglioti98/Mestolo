#!/usr/bin/env python3
"""``make perf`` (T60, PIANO.md §8): server time of the shopping list and of the home with a
large kitchen — 500 recipes and a year of plan and pantry events.

Runs from ``backend/`` with its virtual environment (``uv run``). Everything happens **in
process** on a temporary data folder (nothing listens on a port, nothing leaves the
machine): the real application (startup hooks and migrations included) behind FastAPI's
``TestClient``, so the time measured is the server's (routing, database, domain, JSON),
without network. The data are written through the **public API**, as the app would:

1. ``--recipes`` recipes (default 500) with 6 to 12 lines each, picked with a fixed seed from
   the ingredient catalog (quantities, "q.b.", sections, a few unrecognized lines);
2. ``--weeks`` weeks of plan before the measured week (default 52): lunch and dinner with a
   recipe, a few meals out, free or "saltato", a few leftovers;
3. the pantry of a year: every Monday "Controlla prima di uscire" answered (one in three
   "da comprare", the rest "ce l'ho") and "Ho fatto la spesa" for everything to buy; a 👍 on
   one meal card in three; one stock marked "sta finendo" every fortnight;
4. the measured week: every meal planned, "today" is its Wednesday.

Then ``GET /api/shopping`` and the home (``GET /api/home`` + ``GET /api/cards``, what the
page asks) ``--runs`` times each (after one warm-up): median and p95 in milliseconds. Exit
code 1 if a median or a p95 is at or above ``--budget-ms`` (default 500). ``--json FILE``
writes the numbers and the size of the data.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import statistics
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parent.parent / "backend"
SEED = 60
#: The Monday of the measured week (far from any real data: the folder is temporary anyway).
MEASURED_MONDAY = dt.date(2031, 3, 3)
CATEGORIES = ("first_course", "main_course", "single_course", "other", "side_dish", "dessert")
#: Environment variables changed while the temporary app runs (put back at the end).
ENVIRONMENT = ("MESTOLO_DATA_DIR", "BRING_EMAIL", "BRING_PASSWORD")
#: In ``--data-dir``: the size of the data generated there (and their "today").
DATA_META = "perf-data.json"
SECTIONS = ("Per il sugo", "Per la base", "Per il ripieno", "Per guarnire")


@dataclass
class Timing:
    route: str
    runs: int
    median_ms: float
    p95_ms: float
    max_ms: float


@dataclass
class Report:
    recipes: int
    weeks: int
    planned_meals: int
    pantry_events: int
    pantry_products: int
    today: str
    generation_s: float
    budget_ms: float
    timings: list[Timing] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(t.median_ms < self.budget_ms and t.p95_ms < self.budget_ms for t in self.timings)


@contextmanager
def _folder(data_dir: Path | None) -> Iterator[str]:
    if data_dir is not None:
        data_dir.mkdir(parents=True, exist_ok=True)
        yield str(data_dir)
        return
    with tempfile.TemporaryDirectory(prefix="mestolo-perf-") as folder:
        yield folder


@contextmanager
def temporary_app(data_dir: Path | None = None) -> Iterator[TestClient]:
    """The real application on a temporary data folder (or ``data_dir``, kept), started
    (hooks and migrations)."""
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    saved = {name: os.environ.get(name) for name in ENVIRONMENT}
    with _folder(data_dir) as folder:
        os.environ["MESTOLO_DATA_DIR"] = folder
        for name in ("BRING_EMAIL", "BRING_PASSWORD"):  # no Bring! (and no secret) here
            os.environ.pop(name, None)
        from fastapi.testclient import TestClient

        from app.config import get_settings
        from app.db import reset_engine
        from app.main import create_app

        get_settings.cache_clear()
        reset_engine()
        try:
            with TestClient(create_app()) as client:
                yield client
        finally:
            reset_engine()
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value
            get_settings.cache_clear()


def _ok(response: Any, status: int, what: str) -> Any:
    if response.status_code != status:
        raise RuntimeError(f"{what}: HTTP {response.status_code}: {response.text[:300]}")
    return response.json() if response.content else None


def _recipe_text(rng: random.Random, catalog: list[tuple[str, str]]) -> str:
    """6 to 12 ingredient lines, sometimes in two sections, with a few "q.b." and unrecognized."""
    picked = rng.sample(catalog, rng.randint(6, 12))
    lines: list[str] = []
    for name, unit in picked:
        roll = rng.random()
        if roll < 0.15:
            lines.append(f"{name} q.b.")
        elif unit == "piece":
            lines.append(f"{rng.randint(1, 4)} {name}")
        else:
            lines.append(f"{rng.choice((50, 100, 150, 200, 250, 300, 400))} {unit} di {name}")
    if rng.random() < 0.2:
        lines.append(f"{rng.randint(1, 3)} cucchiai di salsa della casa {rng.randint(1, 40)}")
    if rng.random() < 0.3:
        half = len(lines) // 2
        first, second = rng.sample(SECTIONS, 2)
        lines = [f"## {first}", *lines[:half], f"## {second}", *lines[half:]]
    return "\n".join(lines)


def make_recipes(client: TestClient, rng: random.Random, count: int, today: dt.date) -> list[int]:
    from app.services.catalog import get_catalog

    catalog = [(i.name_it, i.default_unit) for i in get_catalog().ingredients.values()]
    ids: list[int] = []
    for n in range(count):
        body = {
            "title": f"Ricetta di prova {n + 1:03d}",
            "category": rng.choice(CATEGORIES),
            "servings": rng.choice((2, 2, 4, 4, 6)),
            "tags": rng.sample(["veloce", "forno", "estate", "inverno", "pesce", "verdure"], 2),
            "ingredients_text": _recipe_text(rng, catalog),
            "steps_text": "Preparate gli ingredienti.\nCuocete 20 minuti.\nServite.",
            "prep_min": rng.choice((10, 15, 20)),
            "cook_min": rng.choice((5, 15, 30, 60)),
        }
        created = _ok(client.post(f"/api/recipes?today={today}", json=body), 201, "recipe")
        ids.append(created["id"])
        if rng.random() < 0.15:
            flag = {"is_favorite": True}
            _ok(client.patch(f"/api/recipes/{created['id']}?today={today}", json=flag), 200, "flag")
    return ids


def plan_week(client: TestClient, rng: random.Random, monday: dt.date, recipes: list[int]) -> int:
    """Plan the 14 meals of the week of ``monday`` (``today`` = that Monday); return how many
    have a recipe."""
    slots = _ok(client.get(f"/api/plan?today={monday}&week={monday}"), 200, "plan")["slots"]
    planned = 0
    for slot in slots:
        roll = rng.random()
        if roll < 0.06:
            body: dict[str, Any] = {"kind": "out"}
        elif roll < 0.10:
            body = {"kind": "free"}
        else:
            body = {"recipe_id": rng.choice(recipes), "people": 2, "servings": rng.choice((2, 3))}
            planned += 1
        _ok(client.patch(f"/api/plan/slots/{slot['id']}?today={monday}", json=body), 200, "slot")
    return planned


def shop(client: TestClient, rng: random.Random, monday: dt.date) -> int:
    """Monday's shop: "Controlla" answered, then "Ho fatto la spesa"; return the events."""
    data = _ok(client.get(f"/api/shopping?today={monday}"), 200, "list")
    events = 0
    for item in data["check"]:
        answer = "to_buy" if rng.random() < 1 / 3 else "have"
        body = {"key": item["key"], "answer": answer}
        data = _ok(client.post(f"/api/shopping/check?today={monday}", json=body), 201, "check")
        events += 1
    items = [*data["check"], *(i for group in data["aisles"] for i in group["items"])]
    if items:
        body = {"items": [{"key": item["key"]} for item in items]}
        _ok(client.post(f"/api/shopping/bulk-purchase?today={monday}", json=body), 201, "bulk")
        events += len(items)
    return events


def answer_cards(client: TestClient, rng: random.Random, day: dt.date) -> None:
    for card in _ok(client.get(f"/api/cards?today={day}"), 200, "cards")["cards"]:
        if rng.random() < 1 / 3:
            body = {"verdict": "liked"}
            path = f"/api/cards/{card['slot_id']}/verdict?today={day}"
            _ok(client.put(path, json=body), 200, "verdict")


def generate(client: TestClient, recipes: int, weeks: int) -> tuple[Report, dt.date]:
    from sqlmodel import Session, func, select

    from app.db import get_engine
    from app.models.pantry import PantryEvent, PantryProduct

    rng = random.Random(SEED)
    started = time.monotonic()
    first = MEASURED_MONDAY - dt.timedelta(weeks=weeks)
    ids = make_recipes(client, rng, recipes, first)
    # 12 typical stocks confirmed at the first launch (the proposal of the pantry).
    proposal = _ok(client.get(f"/api/pantry?today={first}"), 200, "pantry")["stock_proposal"]
    stocks = sorted(rng.sample([e["ingredient_id"] for e in proposal["items"]], 12))
    for key in stocks:
        path = f"/api/pantry/stock-proposal/confirm?today={first}"
        _ok(client.post(path, json={"ingredient_id": key}), 201, "stock")
    planned = 0
    for week in range(weeks + 1):
        monday = first + dt.timedelta(weeks=week)
        planned += plan_week(client, rng, monday, ids)
        if monday == MEASURED_MONDAY:
            break
        shop(client, rng, monday)
        for offset in (2, 4, 6):
            answer_cards(client, rng, monday + dt.timedelta(days=offset))
        if week % 2 == 1:
            key = rng.choice(stocks)
            body = {"type": "running_low", "source": "question"}
            path = f"/api/pantry/product/events?today={monday + dt.timedelta(days=3)}&key={key}"
            _ok(client.post(path, json=body), 201, "running_low")
    shop(client, rng, MEASURED_MONDAY)
    today = MEASURED_MONDAY + dt.timedelta(days=2)
    with Session(get_engine()) as session:
        events = session.exec(select(func.count()).select_from(PantryEvent)).one()
        products = session.exec(select(func.count()).select_from(PantryProduct)).one()
    report = Report(
        recipes=recipes,
        weeks=weeks,
        planned_meals=planned,
        pantry_events=int(events),
        pantry_products=int(products),
        today=today.isoformat(),
        generation_s=round(time.monotonic() - started, 1),
        budget_ms=0,
    )
    return report, today


def measure(name: str, call: Callable[[], None], runs: int) -> Timing:
    call()  # warm-up (first queries, imports)
    samples: list[float] = []
    for _ in range(runs):
        started = time.perf_counter()
        call()
        samples.append((time.perf_counter() - started) * 1000)
    samples.sort()
    p95 = samples[min(len(samples) - 1, max(0, round(0.95 * len(samples)) - 1))]
    return Timing(
        name, runs, round(statistics.median(samples), 1), round(p95, 1), round(samples[-1], 1)
    )


def run(
    *, recipes: int, weeks: int, runs: int, budget_ms: float, data_dir: Path | None = None
) -> Report:
    """Generate the data (or reuse those of ``data_dir``, if generated there before) and
    measure the two routes."""
    meta = data_dir / DATA_META if data_dir is not None else None
    with temporary_app(data_dir) as client:
        if meta is not None and meta.is_file():
            report = Report(**json.loads(meta.read_text()))
            today = dt.date.fromisoformat(report.today)
        else:
            report, today = generate(client, recipes, weeks)
            if meta is not None:
                meta.write_text(json.dumps(asdict(report)))
        report.budget_ms = budget_ms

        def shopping() -> None:
            _ok(client.get(f"/api/shopping?today={today}"), 200, "shopping")

        def home() -> None:
            _ok(client.get(f"/api/home?today={today}"), 200, "home")
            _ok(client.get(f"/api/cards?today={today}"), 200, "cards")

        report.timings = [
            measure("GET /api/shopping", shopping, runs),
            measure("home: GET /api/home + GET /api/cards", home, runs),
        ]
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="perf_check", description=__doc__.split("\n\n")[0])
    parser.add_argument("--recipes", type=int, default=500)
    parser.add_argument("--weeks", type=int, default=52, help="weeks of history before today")
    parser.add_argument("--runs", type=int, default=30, help="measured requests per route")
    parser.add_argument("--budget-ms", type=float, default=500.0)
    parser.add_argument("--json", type=Path, help="write the report here")
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="keep the data here (not deleted); a second run measures them again without "
        "generating them (e.g. before and after an optimization)",
    )
    args = parser.parse_args(argv)
    report = run(
        recipes=args.recipes,
        weeks=args.weeks,
        runs=args.runs,
        budget_ms=args.budget_ms,
        data_dir=args.data_dir,
    )
    print(
        f"[perf] {report.recipes} ricette, {report.weeks} settimane, {report.planned_meals} pasti, "
        f"{report.pantry_events} eventi di dispensa su {report.pantry_products} prodotti "
        f"(generati in {report.generation_s} s); oggi = {report.today}"
    )
    for timing in report.timings:
        print(
            f"[perf] {timing.route}: mediana {timing.median_ms} ms, p95 {timing.p95_ms} ms, "
            f"max {timing.max_ms} ms ({timing.runs} richieste)"
        )
    if args.json:
        payload = {**asdict(report), "ok": report.ok}
        args.json.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"[perf] {'ok' if report.ok else 'FALLITO'}: soglia {report.budget_ms:.0f} ms")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
