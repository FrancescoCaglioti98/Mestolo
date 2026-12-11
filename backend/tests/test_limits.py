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


BACKEND_APP = Path(__file__).resolve().parents[1] / "app"
LIMITS_MODULE = BACKEND_APP / "domain" / "limits.py"


def test_no_other_backend_module_defines_a_servings_limit() -> None:
    # A second constant (the v2 ``SERVINGS_MAX = 100`` of scaling.py) could drift from
    # MAX_SERVINGS: every bound on servings must import it from app.domain.limits.
    name = r"[A-Z_]*SERVINGS[A-Z_]*"
    definition = re.compile(rf"^\s*(?:{name}\s*,\s*)*{name}\s*[:=](?!=)", re.M)
    offenders = [
        f"{path.relative_to(BACKEND_APP)}: {match.group(0).strip()}"
        for path in sorted(BACKEND_APP.rglob("*.py"))
        if path != LIMITS_MODULE
        for match in definition.finditer(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
