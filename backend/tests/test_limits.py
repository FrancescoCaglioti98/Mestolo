"""The UI steppers and the API share the same maximum of people/servings."""

import re
from pathlib import Path

from app.domain.limits import MAX_SERVINGS

FRONTEND_LIMITS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "limits.ts"


def test_frontend_max_servings_matches_the_backend() -> None:
    source = FRONTEND_LIMITS.read_text(encoding="utf-8")
    match = re.search(r"export const MAX_SERVINGS = (\d+);", source)
    assert match is not None, f"MAX_SERVINGS not found in {FRONTEND_LIMITS}"
    assert int(match.group(1)) == MAX_SERVINGS
