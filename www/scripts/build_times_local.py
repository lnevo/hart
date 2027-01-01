"""The series and step tables of the build-times feed that come from the step-timings log, make ready's aside."""

from __future__ import annotations

import statistics

from build_times_log import Log, Row, cpu_sum
from build_times_series import SERIES
from build_times_util import number, parse

# why: which of the three stations a "check" row belongs to by its via word (check.sh's CHECK_VIA); "ready" rows are make ready's checks step
VIA_STATION = {"static": "static", "ready": "checks"}
# why: ready-step rows are the parts of a make ready step; these sit inside the tests step (the golden gate runs inside it since D1220-2b96 A), the rest inside checks
# why: merge-main sits in the merge step, in no station; its own series is ready-merge-main
READY_STEP_STATION = {
    "unit-tests": "unit",
    "changed-tests": "unit",
    "repeat-red": "unit",
    "golden": "unit",
    "merge-main": "",
}
DOCS_GAP = 120  # why: rows of one docs-only make ready sit seconds apart; a longer gap, another worktree, or a step seen twice, starts a new run


def row_series(log: Log) -> dict[str, list[list]]:
    # why: the series build_times_series.csv gives a runner and step: one point per ok row, [time, seconds, the row's own word if any]
    found: dict[str, list[list]] = {}
    for series in SERIES:
        if not series.runner:
            continue
        points = found[series.id] = []
        for row in (r for runner in series.runner.split() for r in log[runner]):
            if row.step != series.step or not row.ok:
                continue
            extra: str | int | None = row.mode if series.extra == "mode" else row.words.get(series.extra)
            if series.extra == "pr":
                extra = row.count("pr")
            points.append([row.stamp, row.seconds, extra] if extra else [row.stamp, row.seconds])
    return found


def static_runs(log: Log) -> list[Row]:
    # why: make static writes one "static run" row per run (factory/agent/timed_run.py); a failed run is not a time
    return [row for row in log["static"] if row.step == "run" and row.ok]


def static_series(log: Log) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {"static-warm": [], "static-cold": []}
    for row in static_runs(log):
        found["static-" + row.cache].append([row.stamp, row.seconds])
    return found


def panels_series(panels: list[tuple[str, str, list[Row]]]) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {"panels-warm": [], "panels-cold": []}
    for cache, stamp, run in panels:
        found["panels-" + cache].append([stamp, sum(row.seconds for row in run)])
    return found


def local_cpu(log: Log, panels: list[tuple[str, str, list[Row]]]) -> dict[str, list[list]]:
    # why: a series' CPU seconds, one [time, seconds] per point the series has a row for
    spent = [("static-" + row.cache, row.stamp, number(row.cpu)) for row in static_runs(log)]
    spent += [("panels-" + cache, stamp, cpu_sum(run)) for cache, stamp, run in panels]
    found: dict[str, list[list]] = {}
    for sid, stamp, secs in spent:
        if secs is not None:
            found.setdefault(sid, []).append([stamp, secs])
    return found


def unit_run_series(log: Log) -> dict[str, list[list]]:
    # why: the unit rows of one make test share a unit-run= word (run_tests.py); a run is a point only when every suite
    # why: it was given has an ok row: [time of its last row, the suites' seconds summed, suites]
    runs: dict[str, list[Row]] = {}
    for row in log["unit"]:
        if run := row.words.get("unit-run"):
            runs.setdefault(run, []).append(row)
    found = []
    for group in runs.values():
        suites = group[0].count("suites")
        if len(group) == suites and all(row.ok for row in group):
            found.append([group[-1].stamp, sum(row.seconds for row in group), suites])
    return {"unit-run": found}


def docs_series(log: Log) -> dict[str, list[list]]:
    # why: the "docs" rows are the quick checks of a docs-only make ready, run side by side and stamped as each ends; one point per run with every step ok:
    # why: [time of its last row, wall seconds (first row to last, plus the first step's own), mode]
    runs: list[list[Row]] = []
    for row in log["docs"]:
        run = runs[-1] if runs else []
        if (
            not run
            or row.place != run[-1].place
            or (parse(row.stamp) - parse(run[-1].stamp)).total_seconds() > DOCS_GAP
            or any(row.step == other.step for other in run)
        ):
            runs.append([])
        runs[-1].append(row)
    found = []
    for run in runs:
        if all(row.ok for row in run):
            wall = (parse(run[-1].stamp) - parse(run[0].stamp)).total_seconds() + run[0].seconds
            found.append([run[-1].stamp, int(wall)] + ([run[0].mode] if run[0].mode else []))
    return {"docs-checks": found}


def station_steps(rows: list[Row]) -> dict[str, dict[str, list[list]]]:
    # why: the steps inside make static, make ready's checks and its tests step, as [time, seconds] per step name: the page takes the median over the range chosen
    out: dict[str, dict[str, list[list]]] = {"static": {}, "checks": {}, "unit": {}}
    for row in rows:
        station = None
        if row.runner == "check":
            station = VIA_STATION.get(row.via)
        elif row.runner == "ready-step":
            station = READY_STEP_STATION.get(row.step, "checks")
        if station and row.ok:
            out[station].setdefault(row.step, []).append([row.stamp, row.seconds])
    return out


def panel_steps(log: Log) -> dict:
    ok = [row for row in log["panels"] if row.ok]
    steps: dict[str, list[Row]] = {row.step: [] for row in ok}
    for row in ok:
        if row.mode == "warm":
            steps[row.step].append(row)
    last = max((run[-1].stamp for run in steps.values() if run), default=None)
    return {
        "source": "local log",
        "measured": last,
        "steps": [{"id": step, "warm": step_stat(rows) if rows else None} for step, rows in steps.items()],
    }


def step_stat(rows: list[Row]) -> dict:
    secs = [float(row.secs) for row in rows]
    stat = {"median": statistics.median(secs), "low": min(secs), "high": max(secs), "n": len(secs)}
    if cpus := [spent for row in rows if (spent := number(row.cpu)) is not None]:
        stat |= {"cpu_median": round(statistics.median(cpus), 1), "cpu_n": len(cpus)}
    return stat
