"""Per-step CI times for the build-times feed: the step durations of every job in a check.yml pull request run."""

from __future__ import annotations

import re
import statistics
from typing import Any

from build_times_util import parse

RUNS_KEPT = 20  # why: the owner asked for the median over the last 20 PR runs
MIN_SECONDS = 2  # why: a step under 2 s is checkout noise; leaving it out keeps the per-run table small
ROWS_SHOWN = 30
PIN = re.compile(r"@[0-9a-f]{40}")


def step_name(name: str) -> str:
    # why: "Run actions/checkout@<sha>" is the step's name for a `uses:`; the pin is no part of what the step is
    return PIN.sub("", name).removeprefix("Run ").strip()


def job_label(name: str) -> str:
    # why: a shard's name carries the groups it ran ("check shard 1/3: jmri tests, panels"), which change between runs
    return name.split(":", 1)[0].strip()


def slim_steps(job: dict[str, Any]) -> list[list]:
    # why: [step name, seconds] from the jobs payload the feed already fetches; a skipped or unfinished step has no time
    found = []
    for step in job.get("steps", []):
        if step.get("conclusion") not in ("success", "failure"):
            continue
        start, end = step.get("started_at"), step.get("completed_at")
        if not start or not end:
            continue
        secs = round((parse(end) - parse(start)).total_seconds())
        if secs >= MIN_SECONDS:
            found.append([step_name(step["name"]), secs])
    return found


def run_table(run: dict[str, Any], jobs: list[list]) -> dict[str, Any] | None:
    # why: {"id", "t", "s": {"<job> | <step>": seconds}, "j": {"<job>": seconds}} for one run; None for a run whose cached jobs have no step times
    if not any(len(j) > 5 for j in jobs):
        return None
    secs: dict[str, int] = {}
    for job in jobs:
        for name, took in job[5] if len(job) > 5 else []:
            key = f"{job_label(job[0])} | {name}"
            secs[key] = secs.get(key, 0) + took  # why: a job can run two steps of one name
    # why: a job's whole time beside its steps, so the page times both over the same runs
    whole = {
        job_label(j[0]): round((parse(j[2]) - parse(j[1])).total_seconds())
        for j in jobs
        if j[1] and j[2] and j[3] == "success"
    }
    return {"id": run["id"], "t": run["updated_at"], "s": secs, "j": whole}


def newest_tables(read: list[tuple]) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for run, jobs, *_ in sorted(read, key=lambda r: r[0]["updated_at"], reverse=True):
        if run.get("event") == "pull_request" and (table := run_table(run, jobs)):
            tables.append(table)
            if len(tables) == RUNS_KEPT:
                break
    return tables


def summary(fresh: list[dict[str, Any]], previous: list[dict[str, Any]]) -> dict[str, Any] | None:
    # why: the runs of this build and the ones an earlier feed kept, newest RUNS_KEPT; None when there are none
    by_id = {r["id"]: r for r in [*previous, *fresh]}
    runs = sorted(by_id.values(), key=lambda r: r["t"], reverse=True)[:RUNS_KEPT]
    if not runs:
        return None
    seen: dict[str, list[int]] = {}
    for run in runs:
        for key, took in run["s"].items():
            seen.setdefault(key, []).append(took)
    rows = [
        [*key.split(" | ", 1), statistics.median(v), len(v)]
        for key, v in sorted(seen.items(), key=lambda kv: -statistics.median(kv[1]))[:ROWS_SHOWN]
    ]
    return {
        "runs": len(runs),
        "from": runs[-1]["t"],
        "to": runs[0]["t"],
        "columns": ["job", "step", "median_s", "runs_with_step"],
        "rows": rows,
        "per_run": runs,
    }
