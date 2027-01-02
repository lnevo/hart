#!/usr/bin/env hart-python
"""What each admin page loads of the build-times feed. www/admin/data/build-times.json stays whole: it is where the
older points are kept (build_times_last.py). The site gets three files cut from it.

Usage: python3 www/scripts/build_times_views.py FEED FOLDER
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# why: read by the Code Size page (admin/eng/code/) alone
CODE = ("code_files", "code_size", "code_runs")
# why: the series www/admin/build-times.js measures() reads for the Headquarters card and rows() for its duty board
HQ_SERIES = (
    "ci-pr",
    "ci-pr-slowest-shard",
    "ci-pr-queue-wait",
    "ci-main",
    "ready-attempts",
    "ready-total",
    "ready-tests",
    "ready-checks",
    "ready-golden-build",
    "panels-warm",
    "static-warm",
)
# why: a point's first values (time, seconds, tag, cache state or change, tries) are all those figures read
HQ_VALUES = 5
# why: those figures cover the last 24 h and the 24 h before; a third day covers a feed some hours old
HQ_DAYS = 3
PAGE, HQ, CODE_SIZE = "build-times.json", "build-times-hq.json", "code-size.json"


def hq_points(sid: str, points: list[list], since: str) -> list[list]:
    recent = [p for p in points if p[0] >= since]
    if sid == "ready-attempts":  # why: a change is placed by its first ok run, which can be older (value 4 is its PR)
        prs = {p[3] for p in recent if len(p) > 3 and p[3] is not None}
        return [p for p in points if p[0] >= since or (len(p) > 3 and p[3] in prs)]
    if sid == "ci-pr-slowest-shard" and points and points[0] not in recent:
        return [points[0], *recent]  # why: its first point dates the runs whose path is not recorded (prSplit)
    return recent


def views(feed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{file name: contents} of the three files."""
    head = {"version": feed.get("version"), "built": feed["built"]}
    since = (datetime.fromisoformat(feed["built"]) - timedelta(days=HQ_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    series = [
        {k: v for k, v in s.items() if k != "cpu"}
        | {"points": [p[:HQ_VALUES] for p in hq_points(s["id"], s["points"], since)]}
        for s in feed["series"]
        if s["id"] in HQ_SERIES
    ]
    return {
        PAGE: {k: v for k, v in feed.items() if k not in CODE},
        HQ: head | {"series": series},
        CODE_SIZE: head | {"series": []} | {k: feed.get(k) for k in CODE},
    }


def text(data: dict[str, Any]) -> str:
    return json.dumps(data, separators=(",", ":")) + "\n"


def main() -> None:
    feed, folder = Path(sys.argv[1]), Path(sys.argv[2])
    for name, data in views(json.loads(feed.read_text(encoding="utf-8"))).items():
        (folder / name).write_text(text(data), encoding="utf-8")


if __name__ == "__main__":
    main()
