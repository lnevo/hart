"""What runs the most: runs and running time in the last day by program, for the Code Size page."""

from __future__ import annotations

import statistics
from collections.abc import Callable
from datetime import datetime, timedelta

from build_times_util import iso

HOURS = 24
Row = list[str]


def rows_of(runner: str, *steps: str) -> Callable[[Row], bool]:
    # why: a "hit" row found the build already made, so nothing ran
    return lambda cols: cols[1] == runner and cols[2] in steps and cols[5:6] != ["hit"]


# why: whole runs only, never a step of another line, so no time is counted twice. The last two are the area and topic of its code
SINGLE = (
    (
        "Status page",
        "Reads the work and refreshes the page",
        rows_of("portal", "run"),
        "Factory",
        "Status and build times",
    ),
    ("Website update", "Sends the site to the web server", rows_of("deploy", "site"), "Site", "Site deploys"),
    (
        "Layout computers update",
        "Sends panels and data to the Pi and Windows",
        rows_of("deploy", "pi", "win", "pi-win"),
        "Control",
        "Deploys",
    ),
    (
        "Build kept for the next change",
        "Made after each merge",
        rows_of("golden-warm", "build"),
        "Factory",
        "Checks and tests",
    ),
    ("New work folder", "A copy of the files for one job", rows_of("wt", "created"), "Factory", "Agents and sessions"),
    ("Quick file checks", "Run by hand", rows_of("static", "run"), "Factory", "Checks and tests"),
)
SENDING = ("Sending in a change", "Its checks, tests and comparison, waiting left out", "Factory", "Shipping")
PANELS = ("Control panel build", "Run by hand", "Layout", "Panels and track diagrams")


def runs_block(rows: list[Row], ready: list[list[Row]], panels: list[list[Row]], now: datetime) -> dict | None:
    # why: ready and panels are the log's rows already grouped into runs; None when the log is not here
    if not rows:
        return None
    start = iso(now - timedelta(hours=HOURS))
    listed = [(name, what, area, topic, [[r] for r in rows if match(r)]) for name, what, match, area, topic in SINGLE]
    listed += [(*SENDING, ready), (*PANELS, panels)]
    out = []
    for name, what, area, topic, runs in listed:
        # why: dated by its first row; a panels run's last row is the next run's first step (panels_runs)
        times = [sum(float(r[3] or 0) for r in run) for run in runs if run[0][0] >= start]
        first = min((run[0][0] for run in runs), default=None)
        out.append(
            {
                "name": name,
                "what": what,
                "area": area,
                "topic": topic,
                "runs": len(times),
                "typical": round(statistics.median(times)) if times else None,
                "total": round(sum(times)),
                # why: a program logged for less than the whole time says from when
                "since": first if first is None or first > start else "",
            }
        )
    return {"hours": HOURS, "rows": sorted(out, key=lambda r: -r["total"])}
