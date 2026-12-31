"""The make ready series of the build-times feed: each run's time, its steps, its waits and its CPU seconds."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from build_times_log import Log, Row, cpu_sum
from build_times_util import number

TOTAL_STEPS = ("start", "commit", "merge", "checks", "named-tests", "tests", "push", "gate", "pr")
# why: the waits a make ready run spends (capacity.py's slot and load waits, win_run.sh's Windows slot),
# why: left out of ready-total and ready-tests and shown as ready-wait. Rows with a run= word are already net of them
WAITS = ("heavy-slot", "heavy-load", "golden-slot", "win-slot")
STEP_SERIES = {"ready-tests": "tests", "ready-checks": "checks", "ready-golden": "gate"}


@dataclass
class ReadyRun:
    rows: list[Row]
    steps: dict[str, Row]  # why: its ok rows by step; "gate" is the ready-step golden row where the run has no gate row
    waits: list[Row]
    net: bool

    @property
    def end(self) -> str:
        return self.rows[-1].stamp

    @property
    def whole(self) -> bool:
        # why: a run that stopped early is not a make ready time
        return "pr" in self.steps and "tests" in self.steps

    @property
    def total_rows(self) -> list[Row]:
        return [row for row in self.rows if row.step in TOTAL_STEPS]

    @property
    def spent(self) -> int:
        return sum(row.seconds for row in self.total_rows)

    @property
    def waited(self) -> int:
        return sum(row.seconds for row in self.waits)

    @property
    def tests_waited(self) -> int:
        # why: the waits between the row before the tests row and the tests row
        tests = next(row.stamp for row in self.rows if row.step == "tests")
        since = max((row.stamp for row in self.rows if row.stamp < tests), default=self.rows[0].stamp)
        return sum(row.seconds for row in self.waits if since < row.stamp <= tests)

    @property
    def path(self) -> str | None:
        # why: full, docs or light: the "path=" word timing_rows.extras puts in a row's detail
        return next((row.words["path"] for row in self.rows if row.words.get("path")), None)

    @property
    def golden(self) -> str | None:
        return next((row.mode for row in self.rows if row.step == "gate" and row.mode in ("built", "hit")), None)


def read_runs(groups: list[list[Row]], log: Log) -> list[ReadyRun]:
    # why: a run with a run= word matches its wait rows by it; an older run matches the wait rows without the word of its
    # why: worktree between its first and last row
    waits, golden = defaultdict(list), defaultdict(list)
    for row in log["wait"]:
        if row.step in WAITS:
            waits[row.words.get("run") or ("", row.place)].append(row)
    for row in log["ready-step"]:
        if row.step == "golden" and row.ok:
            golden[row.place].append(row)
    found = []
    for rows in groups:
        first, last, place = rows[0].stamp, rows[-1].stamp, rows[0].place
        run = next((word for row in rows if (word := row.words.get("run"))), "")
        steps = {row.step: row for row in rows if row.ok}
        for row in golden[place]:
            if first <= row.stamp <= last and row.words.get("run") in (None, run):
                steps.setdefault("gate", row)
        mine = waits[run] if run else [row for row in waits["", place] if first < row.stamp <= last]
        found.append(ReadyRun(rows, steps, mine, bool(run)))
    return found


def ready_series(runs: list[ReadyRun]) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {sid: [] for sid in ("ready-total", "ready-wait", *STEP_SERIES)}
    for run in runs:
        if not run.whole:
            continue
        found["ready-total"].append([run.end, max(0, run.spent - (0 if run.net else run.waited))])
        found["ready-wait"].append([run.end, run.waited])
        for sid, step in STEP_SERIES.items():
            if step not in run.steps:
                continue
            row = run.steps[step]
            point: list[Any] = [row.stamp, row.seconds]
            if step == "tests":
                # why: what the step ran and how busy the Mac was; rows from before the columns have neither
                ran = number(row.tests)
                took = max(0, row.seconds - (0 if run.net else run.tests_waited))
                point = [row.stamp, took, int(ran) if ran is not None else None, number(row.load)]
            found[sid].append(point)
    return found


def ready_cpu(runs: list[ReadyRun]) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {sid: [] for sid in ("ready-total", *STEP_SERIES)}
    for run in runs:
        if not run.whole:
            continue
        if (spent := cpu_sum(run.total_rows)) is not None:
            found["ready-total"].append([run.end, spent])
        for sid, step in STEP_SERIES.items():
            if step in run.steps and (spent := number(run.steps[step].cpu)) is not None:
                found[sid].append([run.steps[step].stamp, spent])
    return found


def attempt_series(runs: list[ReadyRun], log: Log) -> dict[str, list[list]]:
    # why: one point per real make ready run, passed or not: [time, seconds, ok|failed, PR, attempt, first try]
    # why: attempt is the pr row's tries (time_to_land.note_pr: pushes after a failed run or a red check, since
    # why: 12-22); rows before then counted every push, and the row's pushes= word holds that figure now
    # why: a run whose start stopped (mode refused; before the mode column, a failed start) is not an attempt
    attempts: list[list] = []
    for run in runs:
        first = run.rows[0]
        if first.step != "start" or first.mode == "refused" or (first.mode != "ran" and not first.ok):
            continue
        point = [run.end, run.spent, "failed", None, None, None]
        if done := next((row for row in run.rows if row.step == "pr" and row.ok), None):
            # why: the pr row's first= word is the PR's first make ready start (failed tries and waits included), for the page's request-to-merged median; failed tries carry no PR and no first
            point[2:] = ["ok", done.count("pr"), done.count("attempt"), done.words.get("first") or None]
        attempts.append(point)
    # why: the golden build's own seconds from the detail; the note is on the tests row
    # why: (the gate runs inside that step), on the gate row before
    golden = [
        [row.stamp, row.count("secs"), row.mode]
        for row in log["ready"]
        if row.step in ("tests", "gate") and row.ok and row.mode in ("hit", "built")
    ]
    return {"ready-attempts": attempts, "ready-golden-build": golden}
