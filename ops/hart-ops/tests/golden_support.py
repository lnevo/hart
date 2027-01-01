"""Shared helpers for the golden-output tests (station maps).

A golden file is plain data under tests/golden/w4c/. Each test feeds the code small frozen
fixtures (never live repo data), so a snapshot changes only when the behaviour does.
"""

from __future__ import annotations

import difflib
import os
from pathlib import Path

GOLDEN_DIR = Path(__file__).resolve().parent / "golden" / "w4c"


def check_golden(case, name: str, actual: str, *, depends_on: str, test_id: str) -> None:
    """Compare ``actual`` with golden/w4c/<name>; UPDATE_GOLDEN=1 rewrites it.

    ``depends_on`` says what the snapshot is built from; ``test_id`` is the test module name
    used in the refresh command printed on failure.
    """
    path = GOLDEN_DIR / name
    refresh = (
        "UPDATE_GOLDEN=1 python3 -m unittest discover -s ops/hart-ops/tests "
        f"-p '{test_id}.py'   (from the repo root, with the packages in "
        "ops/hart-ops/requirements.txt, e.g. ops/hart-ops/.venv/bin/python)"
    )
    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(actual, encoding="utf-8")
        return
    if not path.is_file():
        case.fail(f"golden file {path} is missing. It is built from {depends_on}. Create it with:\n  {refresh}")
    expected = path.read_text(encoding="utf-8")
    if expected != actual:
        diff = "\n".join(
            list(
                difflib.unified_diff(expected.splitlines(), actual.splitlines(), "golden", "actual", lineterm="", n=1)
            )[:60]
        )
        case.fail(
            f"{name} differs from its golden. The snapshot depends on {depends_on}; it should change "
            f"only when the code's behaviour changes. If the change is intended, refresh it with:\n"
            f"  {refresh}\n{diff}"
        )
