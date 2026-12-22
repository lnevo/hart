"""Land phases, whole test runs and merge-main for the build-times feed: wiki/projects/timings.md, lane T6b."""

from __future__ import annotations

from pathlib import Path

from build_times_util import detail
from build_times_waits import land_runs

# why: (series id, runner, step) of the rows make land writes per phase: land.py's gates, merge and post-merge rows and
# why: its two wait rows; the phases follow each other, so together they split land-total
LAND_PHASES = (
    ("land-gates", "land", "gates"),
    ("land-queue", "wait", "land-queue"),
    ("land-merge", "land", "merge"),
    ("land-ci", "wait", "land-ci"),
    ("land-post-merge", "land", "post-merge"),
)
# why: make ready's merge-main part: a ready row of its own in an older make ready, a ready-step row since lane T6b
MERGE_MAIN = (("ready", "merge-main"), ("ready-step", "merge-main"))
LABELS = {
    "land-gates": "Make land, checks before the queue (review, ETA, main red, resync)",
    "land-queue": "Make land, wait in the land queue",
    "land-merge": "Make land, from its turn to auto-merge armed (merged-tree guards)",
    "land-ci": "Make land, wait for the PR checks and the merge",
    "land-post-merge": "Make land, after the merge (main's run watched, housekeeping)",
    "unit-run": "Make test, whole run (every suite given, all passed)",
    "ready-merge-main": "Make ready, merging main into the branch when both changed a path",
}


def ok_rows(rows: list[list[str]], runner: str, step: str) -> list[list[str]]:
    return [c for c in rows if len(c) > 4 and c[1] == runner and c[2] == step and c[4] == "ok" and c[3]]


def land_total_series(land: Path | None) -> dict[str, list[list]]:
    # why: make land from its start to the merge, every land that has a log (the older ones too); [time, seconds, PR]
    return {"land-total": land_runs(land) if land else []}


def land_phase_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: one point per ok row: [time, seconds, PR]; a wait row from before lane T6b has no pr= word, so [time, seconds]
    found: dict[str, list[list]] = {}
    for sid, runner, step in LAND_PHASES:
        found[sid] = []
        for cols in ok_rows(rows, runner, step):
            pr = detail(cols).get("pr", "")
            found[sid].append([cols[0], int(float(cols[3]))] + ([int(pr)] if pr.isdigit() else []))
    return found


def unit_run_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: the unit rows of one make test share a unit-run= word (run_tests.py); a run is a point only when every suite
    # why: it was given has an ok row: [time of its last row, the suites' seconds summed, suites]
    runs: dict[str, list[list[str]]] = {}
    for cols in rows:
        if len(cols) > 4 and cols[1] == "unit" and (run := detail(cols).get("unit-run")):
            runs.setdefault(run, []).append(cols)
    found = []
    for group in runs.values():
        suites = detail(group[0]).get("suites", "")
        if suites.isdigit() and len(group) == int(suites) and all(c[4] == "ok" and c[3] for c in group):
            found.append([group[-1][0], sum(int(float(c[3])) for c in group), int(suites)])
    return {"unit-run": sorted(found)}


def merge_main_series(rows: list[list[str]]) -> dict[str, list[list]]:
    points = [[c[0], int(float(c[3]))] for runner, step in MERGE_MAIN for c in ok_rows(rows, runner, step)]
    return {"ready-merge-main": sorted(points)}


def phase_series(rows: list[list[str]]) -> dict[str, list[list]]:
    return {**land_phase_series(rows), **unit_run_series(rows), **merge_main_series(rows)}
