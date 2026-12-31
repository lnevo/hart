"""Waiting time and the make land records for the admin build-times feed: wiki/projects/gm-pages.md, lane L5."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from build_times_log import Row
from build_times_util import iso

WAIT_MIN = (
    30  # why: a gap under this is queue noise, not a wait anyone sat through; the timeline draws only longer ones
)
LOCAL_WAITS = {"heavy-slot": "capacity", "golden-slot": "capacity", "win-slot": "capacity", "heavy-load": "load"}


def land_dir() -> Path:
    return Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land")


def land_runs(folder: Path | None) -> list[list]:
    # why: every make land that merged: its log's last 'make land' line is the local start time (detach appends one per attempt), its .result file the end (epoch); nothing else records the older lands
    # why: [time of the end, seconds, PR number or None]
    found: list[list] = []
    try:
        results = sorted(folder.glob("*.result")) if folder else []
    except OSError:
        return found
    for result in results:
        try:
            done = json.loads(result.read_text(encoding="utf-8"))
            if done.get("code") != 0:
                continue
            with result.with_suffix(".log").open(encoding="utf-8", errors="replace") as log:
                heads = [ln for ln in log if "make land" in ln[19:40]]
            if not heads:
                continue
            begun = time.mktime(time.strptime(heads[-1][:19], "%Y-%m-%d %H:%M:%S"))
        except (OSError, ValueError):
            continue
        pr = re.search(r"PR=(\d+)", heads[-1])
        took = int(done["at"] - begun)
        found.append([iso(datetime.fromtimestamp(done["at"], UTC)), took, int(pr.group(1)) if pr else None])
    return found


def wait_points(lands: list[list], waits: list[Row], queued: list[list]) -> list[list]:
    # why: [time, seconds, kind], 30 s or more: the whole make land runs, the wait rows make ready writes (capacity.py's
    # why: slots and load holds, win_run.sh's Windows slot) and the ci-pr-queue-wait points
    held = [[row.stamp, row.seconds, LOCAL_WAITS[row.step]] for row in waits if row.step in LOCAL_WAITS]
    points = [[*p[:2], "land"] for p in lands] + held + [[*p[:2], "ci-queue"] for p in queued]
    return sorted((p for p in points if p[1] >= WAIT_MIN), key=lambda p: (p[0], p[1]))
