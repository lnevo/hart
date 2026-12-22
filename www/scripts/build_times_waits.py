"""Waiting time and per-step times for the admin build-times feed: wiki/projects/gm-pages.md, lane L5."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from build_times_util import iso

WAIT_MIN = (
    30  # why: a gap under this is queue noise, not a wait anyone sat through; the timeline draws only longer ones
)
LOCAL_WAITS = {"heavy-slot": "capacity", "golden-slot": "capacity", "win-slot": "capacity", "heavy-load": "load"}
# why: which of the three stations a "check" row belongs to by its via word (check.sh's CHECK_VIA); "ready" rows are make ready's checks step
VIA_STATION = {"static": "static", "ready": "checks"}
# why: ready-step rows are the parts of a make ready step; these three sit inside the tests step (the golden gate runs inside it since D1220-2b96 A), the rest inside checks
# why: merge-main sits in the merge step, in no station; its own series is ready-merge-main (build_times_phases.py)
READY_STEP_STATION = {"changed-tests": "unit", "repeat-red": "unit", "golden": "unit", "merge-main": ""}
VIA_COL = 7


def land_dir() -> Path:
    return Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land")


def land_runs(folder: Path) -> list[list]:
    # why: every make land that merged: its log's last 'make land' line is the local start time (detach appends one per attempt), its .result file the end (epoch); nothing else records the older lands
    # why: [time of the end, seconds, PR number or None]
    found: list[list] = []
    try:
        results = sorted(folder.glob("*.result"))
    except OSError:
        return found
    for result in results:
        try:
            done = json.loads(result.read_text(encoding="utf-8"))
            with result.with_suffix(".log").open(encoding="utf-8", errors="replace") as log:
                heads = [ln for ln in log if "make land" in ln[19:40]]
            head = heads[-1] if heads else ""
            begun = time.mktime(time.strptime(head[:19], "%Y-%m-%d %H:%M:%S"))
        except (OSError, ValueError):
            continue
        if done.get("code") != 0 or "make land" not in head:
            continue
        pr = re.search(r"PR=(\d+)", head)
        took = int(done["at"] - begun)
        found.append([iso(datetime.fromtimestamp(done["at"], UTC)), took, int(pr.group(1)) if pr else None])
    return found


def land_points(folder: Path) -> list[list]:
    # why: the lands that took WAIT_MIN or more, as waits
    return [[p[0], p[1], "land"] for p in land_runs(folder) if p[1] >= WAIT_MIN]


def local_wait_points(rows: list[list[str]]) -> list[list]:
    # why: the wait rows make ready writes (capacity.py's slots and load holds, win_run.sh's Windows slot)
    found = []
    for cols in rows:
        kind = LOCAL_WAITS.get(cols[2]) if cols[1] == "wait" else None
        if kind and cols[3] and float(cols[3]) >= WAIT_MIN:
            found.append([cols[0], int(float(cols[3])), kind])
    return found


def ci_queue_points(waits: list[list]) -> list[list]:
    # why: ci-pr-queue-wait (a pull request run's start to its first job's start) points of 30 s or more; a run's created_at to run_started_at never reached 30 s
    return [[p[0], p[1], "ci-queue"] for p in waits if p[1] >= WAIT_MIN]


def wait_points(rows: list[list[str]], queued: list[list], folder: Path | None = None) -> list[list]:
    return sorted(
        (land_points(folder) if folder else []) + local_wait_points(rows) + ci_queue_points(queued),
        key=lambda p: (p[0], p[1]),
    )


def station_steps(rows: list[list[str]]) -> dict[str, dict[str, list[list]]]:
    # why: the steps inside make static, make ready's checks and its tests step, as [time, seconds] per step name: the page takes the median over the range chosen
    out: dict[str, dict[str, list[list]]] = {"static": {}, "checks": {}, "unit": {}}
    for cols in rows:
        if cols[4] != "ok" or not cols[3]:
            continue
        station = None
        if cols[1] == "check" and len(cols) > VIA_COL:
            station = VIA_STATION.get(cols[VIA_COL])
        elif cols[1] == "ready-step":
            station = READY_STEP_STATION.get(cols[2], "checks")
        if station:
            out[station].setdefault(cols[2], []).append([cols[0], int(float(cols[3]))])
    return out


def earlier(out: Path, key: str):
    # why: a block the last feed held, kept when the local log is not here
    try:
        return json.loads(out.read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError):
        return None


def floor_day(path: Path):
    # why: the day the runs cache has been read back to
    try:
        return datetime.strptime(path.read_text(encoding="utf-8").strip(), "%Y-%m-%d").date()
    except (OSError, ValueError):
        return None


def scrub(points: list[list]) -> list[list]:
    # why: the published tree may not name local hosts, and a branch name from an old run did; the name is dropped, the point stays
    return [[None if isinstance(v, str) and "localhost" in v else v for v in p] for p in points]
