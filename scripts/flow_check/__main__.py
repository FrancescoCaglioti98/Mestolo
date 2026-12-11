"""``python3 scripts/flow_check --base-url http://127.0.0.1:<port>``.

Walks the acceptance test of PIANO.md §6 through the API of a live instance
(``make dev``, the Docker container, ...). Standard library only, plus the pure domain
of the backend (``backend/app/domain``, itself standard library only) for the constants
of the estimates, which are defined there once. See ``flowlib.py`` for the framework
and ``flow_steps/`` for the checks.
"""

import sys
from pathlib import Path

# Run as a folder (`python3 scripts/flow_check`): make the sibling modules importable,
# and the backend's pure domain (`app.domain`) for its constants (appended: it never
# shadows anything of the standard library).
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parents[2] / "backend"))

import flow_steps
import flowlib

if __name__ == "__main__":
    sys.exit(flowlib.main(sys.argv[1:], flow_steps, sys.stdout))
