"""The per-test timing summary of the build-times feed (www/scripts/build_times_feed.py)."""

from __future__ import annotations

import statistics
from datetime import datetime, timedelta
from typing import Any

from build_times_util import iso, number

TEST_CAP = 2000  # why: the slowest tests by median wall seconds; the rest are in the log, 13,000 rows a full run
TEST_DAYS = 30


def tests_summary(rows: list[list[str]], now: datetime, days: int = TEST_DAYS, cap: int = TEST_CAP) -> dict:
    # why: the per-test log (factory/agent/unit_timings.py): iso, where, test, wall s, CPU s, outcome, worktree; one entry per test
    since = iso(now - timedelta(days=days))
    found: dict[str, list[list[str]]] = {}
    for cols in rows:
        if len(cols) >= 6 and cols[0] >= since:
            found.setdefault(cols[2], []).append(cols)
    tests: list[list[Any]] = []
    for name, got in found.items():
        walls = [w for c in got if (w := number(c, 3)) is not None]
        cpus = [v for c in got if (v := number(c, 4)) is not None]
        if not walls:
            continue
        failed = sum(1 for c in got if c[5] in ("fail", "error"))
        tests.append(
            [
                name,
                len(got),
                round(statistics.median(walls), 3),
                round(statistics.median(cpus), 3) if cpus else None,
                failed,
                max(c[0] for c in got),
            ]
        )
    tests.sort(key=lambda t: (-t[2], t[0]))
    return {
        "version": 1,
        "built": iso(now),
        "days": days,
        "columns": ["test", "runs", "median_wall_s", "median_cpu_s", "failed", "last"],
        "tests_seen": len(tests),
        "rows_read": sum(len(g) for g in found.values()),
        "wall_s_total": round(sum(t[2] * t[1] for t in tests), 1),
        "cpu_s_total": round(sum((t[3] or 0) * t[1] for t in tests), 1),
        "tests": tests[:cap],
    }
