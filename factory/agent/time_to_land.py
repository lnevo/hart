#!/usr/bin/env hart-python
"""Time to land: step-timings log rows tying a make ready to its make land; wiki/projects/test-cleanup.md, lane H2."""

from __future__ import annotations

import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import run_progress

# why: make ready's `pr` row carries `pr=N attempt=K first=ISO` and make land's `landed` row `pr=N start=ISO cause=X`
# why: in column 10, after worktree (6), via (7), tests run (8) and load (9); a recorder here never fails its caller
DETAIL_COL = 10
STAMP = "%Y-%m-%dT%H:%M:%SZ"
CONFLICT = re.compile(r"conflict", re.I)
CI_RED = re.compile(r"`[^`]+` on [0-9a-f]{7,40} ended|check.*(failed|red)|main (is )?red|ci red", re.I)


def detail_of(cols: list[str]) -> dict[str, str]:
    text = cols[DETAIL_COL] if len(cols) > DETAIL_COL else ""
    return dict(p.split("=", 1) for p in text.split() if "=" in p)


def rows(log: Path | None) -> list[list[str]]:
    try:
        text = log.read_text(encoding="utf-8", errors="replace") if log else ""
    except OSError:
        return []
    return [line.split("\t") for line in text.splitlines() if line.count("\t") >= 4]


def stamp(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, STAMP).replace(tzinfo=UTC)
    except ValueError:
        return None


def first_start(found: list[list[str]], worktree: str, pr: int) -> str:
    # why: walks back through the worktree's make ready rows to the `pr` row of another PR, so a change's later
    # why: attempts keep its first real start (a refused start is not one); "" when none is logged
    first = ""
    for cols in reversed(found):
        if len(cols) < 7 or cols[1] != "ready" or cols[6] != worktree:
            continue
        if cols[2] == "pr" and detail_of(cols).get("pr", str(pr)) != str(pr):
            break
        began = stamp(cols[0])
        if cols[2] == "start" and cols[5] == "ran" and began:
            try:
                first = datetime.fromtimestamp(began.timestamp() - float(cols[3]), UTC).strftime(STAMP)
            except ValueError:
                first = cols[0]
    return first


def note_pr(pr: int, worktree: str | None = None, log: Path | None = None) -> None:
    # why: queues the detail of the `pr` row make ready writes next: PR, attempt number, first real start
    try:
        found = rows(log if log is not None else run_progress.store())
        prior = [c for c in found if len(c) > 2 and c[1] == "ready" and c[2] == "pr"]
        attempt = 1 + sum(1 for c in prior if detail_of(c).get("pr") == str(pr))
        first = first_start(found, worktree or Path.cwd().name, pr)
        run_progress.note("pr", detail=f"pr={pr} attempt={attempt}" + (f" first={first}" if first else ""))
    except (OSError, ValueError, IndexError) as err:
        print(f"time_to_land: pr row detail not written: {err}", file=sys.stderr)


def cause_of(stop: str) -> str:
    # why: the land's STOP text to the causes the Engineering page counts: conflict, ci-red or other
    if CONFLICT.search(stop):
        return "conflict"
    return "ci-red" if CI_RED.search(stop) else "other"


def landed(pr: int, ok: bool, cause: str, log: Path | None = None) -> None:
    # why: one `land landed` row: seconds from the first real make ready start to now (main green when ok)
    try:
        path = log if log is not None else run_progress.store()
        if path is None:
            return
        start = ""
        for cols in reversed(rows(path)):
            if len(cols) > 2 and cols[1] == "ready" and cols[2] == "pr" and detail_of(cols).get("pr") == str(pr):
                start = detail_of(cols).get("first", "")
                break
        began = stamp(start)
        secs = max(0.0, time.time() - began.timestamp()) if began else 0.0
        detail = f"pr={pr}" + (f" start={start}" if start else "") + (f" cause={cause}" if cause and not ok else "")
        run_progress.note("landed", detail=detail, runner="land")
        run_progress.record("land", "landed", secs, "ok" if ok else "failed", path)
    except (OSError, ValueError, IndexError) as err:
        print(f"time_to_land: landed row not written: {err}", file=sys.stderr)
