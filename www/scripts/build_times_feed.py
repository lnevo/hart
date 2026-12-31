#!/usr/bin/env hart-python
"""The measured build-times feed for the admin pages: wiki/projects/gm-pages.md, lane L5."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import paths  # noqa: E402
from build_times_util import SHARD, detail, iso, job_name, number, parse, seconds_between  # noqa: E402
from build_times_waits import earlier, floor_day, land_dir, scrub, station_steps, wait_points  # noqa: E402
from build_times_phases import LABELS as PHASE_LABELS, land_total_series, phase_series  # noqa: E402
import build_times_steps as steps_ci  # noqa: E402
import build_times_golden as golden_steps  # noqa: E402
import build_times_code  # noqa: E402
import build_times_landing as landing  # noqa: E402
from build_times_runs import runs_block  # noqa: E402
import build_times_last  # noqa: E402
import build_times_shards  # noqa: E402


REPO = "lnevo/hart"
OUT = hartlib.root.REPO_ROOT / "www" / "admin" / "data" / "build-times.json"
CACHE = Path(os.environ.get("HART_BUILD_TIMES_CACHE") or Path.home() / ".cache" / "hart" / "build-times")
RUNS_CACHE = "runs3.json"  # why: every run the feed has read, by id, with only the fields the feed uses; a warm build asks GitHub for newer runs only
RUN_FIELDS = (
    "id",
    "created_at",
    "run_started_at",
    "updated_at",
    "status",
    "conclusion",
    "event",
    "head_branch",
    "head_sha",
    "run_attempt",
)
MAX_RUN_PAGES = 600  # why: 100 runs a page, a day's query: a day is up to 10 pages; the 90 days of DAYS, check.yml has none before 2026-10-31
DAYS = 90  # why: the timeline goes back as far as the data does (the first check.yml run is 2026-10-31); only a cold or newly widened cache reads the old days
FLOOR = "runs3-floor.txt"  # why: the day the cache has read back to; days before it are not asked again
JOB_CAP = 250  # why: one jobs call per run; keeps one invocation cheap, the cache carries over
JOB_DAYS = 14
# why: the CI changes the owner asked to see on the timeline; each affects only the series of the source named
EVENT_PRS = {2773: "CI", 2782: "CI", 3120: "CI"}
# why: a marker the owner named; its chart label is this, not the PR title
EVENT_LABELS = {3120: "ci-trim done"}
JOB_NAME = re.compile(r"check shard (\d+)/\d+|guards$")
# why: the other jobs of check.yml, by exact name, each its own series (the shards and guards keep their own ids above)
CI_JOBS: dict[
    str, tuple[str, str]
] = {}  # why: check.yml job name -> (series id, label), from the ci_job rows of build_times_series.csv
# why: series computed from the log on every build: a point of an earlier feed inside the log's window is replaced by the rebuilt one, a point older than the log's first row (the log keeps 30 days) stays
REBUILT = ("docs-checks", "panels-warm", "panels-cold")
# why: the values of the host= word in a row's detail column; rows without it are unknown
HOSTS = ("mac", "windows", "cloud")
READY_TOTAL_STEPS = ("start", "commit", "merge", "checks", "named-tests", "tests", "push", "gate", "pr")
# why: the waits a make ready run spends (capacity.py's slot and load waits, win_run.sh's Windows slot),
# why: left out of ready-total and ready-tests and shown as ready-wait. Rows with a run= word are already net of them
READY_WAITS = ("heavy-slot", "heavy-load", "golden-slot", "win-slot")
NET_SERIES = (
    "ready-total",
    "ready-tests",
    "ready-attempts",
    "ci-time",
)  # why: their old points held waits; a rebuilt point replaces the one at its time
LOCAL_STEPS = (
    ("ready-tests", "make ready tests step (changed tests, repeat-red, golden gate; Mac)", "tests"),
    ("ready-checks", "Local checks (make ready, checks step)", "checks"),
    ("ready-golden", "Golden gate (make ready, golden step)", "gate"),
)
SCOPE_AFFECTED = (
    "affected"  # why: a series whose size depends on what the change touched; compare per test, not in total
)
TESTS_COL, LOAD_COL = (
    8,
    9,
)  # why: make ready rows from 2026-12-19: tests run and the 1-minute load average (timing_rows.extras)
CPU_COL = (
    11  # why: the CPU seconds of the commands a step ran (timing_rows.extras); rows from before 2026-12-20 have none
)
PATHS = ("full", "docs", "light")
PANELS_FIRST = ("permanent-numbers", "hands")  # why: hands was the first step until 2026-12-30
PANELS_MIN_STEPS = 15


def gh(args: list[str]) -> Any:
    done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=False, timeout=60)
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or "gh api failed")
    return json.loads(done.stdout)


def run_points(runs: list[dict], tags: dict[int, tuple[str | None, str | None]] | None = None) -> dict[str, list[list]]:
    # why: a failed or cancelled run is kept for the attempts (ci-pr-runs: time, seconds, conclusion), never in a median
    # why: a ci-pr point is [time, s, path, cache, PR, sha, branch] (GitHub empties a run's PR number once the PR merges, so the branch and sha are what join it to a landed PR), a ci-pr-runs point [time, s, conclusion, path, cache, PR]; None is untagged
    found: dict[str, list[list]] = {"ci-pr": [], "ci-main": [], "ci-pr-runs": []}
    for run in runs:
        path, cache = (tags or {}).get(run.get("id", 0), (None, None))
        prs = run.get("pull_requests") or [{}]
        number = prs[0].get("number") or None
        sha = (run.get("head_sha") or "")[:9] or None
        branch = run.get("head_branch") or None
        secs = seconds_between(run.get("run_started_at"), run.get("updated_at"))
        if secs is None:
            continue
        conclusion = run.get("conclusion", "success")
        if run.get("event") == "pull_request" and conclusion in ("success", "failure"):
            found["ci-pr-runs"].append([run["updated_at"], secs, conclusion, path, cache, number])
        if conclusion != "success":
            continue
        if run.get("event") == "pull_request":
            key = "ci-pr"
        elif run.get("event") == "push" and run.get("head_branch") == "main":
            key = "ci-main"
        else:
            continue
        found[key].append(
            [run["updated_at"], secs, path, cache, number, sha, branch]
            if key == "ci-pr"
            else [run["updated_at"], secs, path]
            if path
            else [run["updated_at"], secs]
        )
    return found


def tag_run(jobs: list[list]) -> tuple[str | None, str | None]:
    # why: a "checks" job (or an older run's "check shard n/N") ran = full; the docs-light job's step "Quick docs checks" = docs, "Light checks" = light
    # why: cache, full path only, from the jobs' steps: a shard's "Warm the schematic cache when its exact key missed" or the schematic-warm job ran = cold, all skipped = warm
    ran = ("success", "failure")
    shards = [j for j in jobs if SHARD.match(j[0]) and j[3] in ran]
    if shards:
        warm = [
            step[1] for j in shards for step in (j[4] if len(j) > 4 else []) if step[0].startswith("Warm the schematic")
        ]
        cold = any(j[0] == "schematic-warm" and j[3] == "success" for j in jobs) or "success" in warm
        return "full", "cold" if cold else ("warm" if warm else None)
    for j in jobs:
        if j[0] == "docs-light" and j[3] in ran:
            done = {step[0]: step[1] for step in (j[4] if len(j) > 4 else [])}
            return (
                "docs" if done.get("Quick docs checks") in ran else "light" if done.get("Light checks") in ran else None
            ), None
    return None, None


def run_tag(run: dict, jobs: list[list]) -> tuple[str | None, str | None]:
    # why: a pull request run is tagged by path and cache; a main push's first value is its ran/reused tag
    if run.get("event") == "pull_request":
        return tag_run(jobs)
    if run.get("event") == "push" and run.get("head_branch") == "main":
        return (main_tag(jobs), None)
    return (None, None)


def main_tag(jobs: list[list]) -> str | None:
    # why: a main push takes the `passed` path (check.yml, plan job) when a pull request run already passed its tree: the shard jobs are skipped and the run only saves caches; "ran" = a shard job ran, "reused" = shards skipped
    # why: a skipped matrix job keeps its unexpanded name (`matrix.label && format('check shard...`), so shards are not matched by name when skipped: reused = the `guards` job skipped and no shard job ran
    if any(SHARD.match(j[0]) and j[3] in ("success", "failure") for j in jobs):
        return "ran"
    guards = [j for j in jobs if j[0] == "guards"]
    if not guards:  # why: since 2026-12-31 the check job itself passes at once
        return "reused" if any(j[0] == "check" and j[3] == "success" for j in jobs) else None
    return "reused" if all(j[3] == "skipped" for j in guards) else None


def job_points(jobs: list[list], ended: str) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {}
    for name, started, completed, conclusion, *_steps in jobs:
        if conclusion != "success":
            continue
        secs = seconds_between(started, completed)
        if secs is None:
            continue
        match = JOB_NAME.match(name)
        if match:
            sid = f"ci-shard-{match.group(1)}" if match.group(1) else "ci-guards"
            found.setdefault(sid, []).append([completed or ended, secs])
        elif name in CI_JOBS:
            found.setdefault(CI_JOBS[name][0], []).append([completed or ended, secs])
    return found


def fetch_runs(since: datetime, pages: int = MAX_RUN_PAGES, until: datetime | None = None) -> list[dict]:
    # why: the runs list serves at most 1,000 results a query, so each UTC day is its own query (created=DAY); newest first, so ci_series can stop at its age cap
    # why: every status is listed, so a run still queued or running is cached as such and read again by id until it completes
    runs: list[dict] = []
    day, left = (until or datetime.now(UTC)).date(), pages
    while day >= since.date() and left > 0:
        for page in range(1, 11):
            got = gh([f"repos/{REPO}/actions/workflows/check.yml/runs?per_page=100&page={page}&created={day}"])
            batch = got.get("workflow_runs", []) if isinstance(got, dict) else []
            runs += batch
            left -= 1
            if len(batch) < 100 or left <= 0:
                break
        day -= timedelta(days=1)
    return [r for r in runs if parse(r["created_at"]) >= since]


def slim_run(run: dict) -> dict:
    kept = {k: run.get(k) for k in RUN_FIELDS if k in run}
    kept["pull_requests"] = [{"number": p.get("number")} for p in (run.get("pull_requests") or [])[:1]]
    return kept


def load_runs() -> dict[int, dict]:
    try:
        got = json.loads((CACHE / RUNS_CACHE).read_text(encoding="utf-8"))
        return {int(k): v for k, v in got.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def save_runs(runs: dict[int, dict]) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = CACHE / (RUNS_CACHE + ".tmp")
    tmp.write_text(json.dumps({str(k): v for k, v in runs.items()}, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, CACHE / RUNS_CACHE)


def refresh_runs(since: datetime) -> list[dict]:
    # why: GitHub is asked only for runs created from the day of the newest cached run on (a cold cache reads all the days),
    # why: plus each cached run that was not completed, by id; the cache is saved only when every read worked
    cached = {k: v for k, v in load_runs().items() if parse(v["created_at"]) >= since}
    newest = max((parse(v["created_at"]) for v in cached.values()), default=None)
    got = {r["id"]: slim_run(r) for r in fetch_runs(max(since, newest) if newest else since)}
    # why: days older than the cache's floor are read once when the range is widened (until: the day before the oldest cached run)
    floor = floor_day(CACHE / FLOOR)
    if newest and (floor is None or since.date() < floor):
        oldest = min((parse(v["created_at"]) for v in cached.values()), default=newest)
        got.update({r["id"]: slim_run(r) for r in fetch_runs(since, until=oldest)})
    for run_id, old in cached.items():
        if run_id in got or old.get("status") == "completed":
            continue
        try:
            fresh = gh([f"repos/{REPO}/actions/runs/{run_id}"])
        except RuntimeError as err:
            if "404" not in str(err):
                raise
            continue  # why: a run GitHub no longer has is dropped
        got[run_id] = slim_run(fresh)
    kept = {**{k: v for k, v in cached.items() if k in got or v.get("status") == "completed"}, **got}
    save_runs(kept)
    (CACHE / FLOOR).write_text(str(since.date()), encoding="utf-8")
    done = [v for v in kept.values() if v.get("status") == "completed" and parse(v["created_at"]) >= since]
    return sorted(done, key=lambda r: r["created_at"], reverse=True)


def cached_jobs(run_id: int, attempt: int, fetch: bool) -> list[list] | None:
    path = (
        CACHE / f"jobs2-{run_id}-{attempt}.json"
    )  # why: jobs2 holds the steps tag_run reads; the older jobs-* files have none
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    if not fetch:
        return None
    got = gh([f"repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100"])
    keep = ("Warm the schematic", "Quick docs", "Light checks")
    jobs = [
        [job_name(j), j.get("started_at"), j.get("completed_at"), j.get("conclusion")]
        + [[[x["name"], x.get("conclusion")] for x in j.get("steps", []) if x["name"].startswith(keep)]]
        + [steps_ci.slim_steps(j)]  # why: each step's seconds, from the payload this call already holds
        for j in got.get("jobs", [])
    ]
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jobs), encoding="utf-8")
    return jobs


def pr_measures(run: dict, jobs: list[list]) -> dict[str, list[list]]:
    # why: PR checks from run created: the wall, the slowest shard and the queue wait
    if run.get("event") != "pull_request" or not run.get("created_at"):
        return {}
    end = run["updated_at"]
    begin = run.get("run_started_at") or run["created_at"]  # why: created_at does not reset on a re-run
    found = {"ci-pr-wall": seconds_between(begin, end)}
    starts = [j[1] for j in jobs if j[1]]
    found["ci-pr-queue-wait"] = max(0, seconds_between(begin, min(starts)) or 0) if starts else None
    shards = [seconds_between(j[1], j[2]) for j in jobs if SHARD.match(j[0]) and j[3] == "success"]
    found["ci-pr-slowest-shard"] = max((x for x in shards if x), default=None)
    return {sid: [[end, secs]] for sid, secs in found.items() if secs is not None}


def ci_series(days: int, github: bool) -> dict[str, list[list]]:
    if not github:
        return {}
    now = datetime.now(UTC)
    runs = refresh_runs(now - timedelta(days=days))
    found: dict[str, list[list]] = {}
    tags: dict[int, tuple[str | None, str | None]] = {}
    budget = JOB_CAP
    for run in runs:
        if parse(run["created_at"]) < now - timedelta(days=JOB_DAYS):
            break
        ok = run.get("conclusion", "success") == "success"
        if not ok and not (run.get("event") == "pull_request" and run.get("conclusion") == "failure"):
            continue  # why: only a failed PR run is read for jobs (its path tag), the rest of the failed ones only for attempts
        attempt = run.get("run_attempt") or 1
        known = (CACHE / f"jobs2-{run['id']}-{attempt}.json").is_file()
        if not known and budget <= 0:
            continue
        budget -= 0 if known else 1
        jobs = cached_jobs(run["id"], attempt, True) or []
        tags[run["id"]] = run_tag(run, jobs)
        found.setdefault("_runs", []).append((run, jobs, tags[run["id"]][0]))
        if run.get("event") == "pull_request":
            if table := steps_ci.run_table(run, jobs):
                found.setdefault("_steps", []).append(table)  # why: not a series; build() takes it out
        for sid, pts in (job_points(jobs, run["updated_at"]) if ok else {}).items():
            found.setdefault(sid, []).extend(pts)
        for sid, pts in (pr_measures(run, jobs) if ok else {}).items():
            found.setdefault(sid, []).extend(pts)
    return {**found, **run_points(runs, tags)}


def safe_ci_series(days: int, github: bool) -> dict[str, list[list]]:
    try:
        return ci_series(days, github)
    except (RuntimeError, subprocess.TimeoutExpired) as err:
        print(f"warning: GitHub not read, no CI points this build: {err}", file=sys.stderr)
        return {}


def merged_events() -> list[dict]:
    found = []
    for pr_number, affects in EVENT_PRS.items():
        path = CACHE / f"pr-{pr_number}.json"
        if path.is_file():
            info = json.loads(path.read_text(encoding="utf-8"))
        else:
            try:
                info = gh([f"repos/{REPO}/pulls/{pr_number}"])
            except RuntimeError:
                continue
            info = {"merged_at": info.get("merged_at"), "title": info.get("title")}
            if info["merged_at"]:
                CACHE.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(info), encoding="utf-8")
        if info.get("merged_at"):
            found.append(
                {
                    "ts": info["merged_at"],
                    "pr": pr_number,
                    "label": EVENT_LABELS.get(pr_number) or f"#{pr_number} {info.get('title', '')}".strip(),
                    "affects": affects,
                }
            )
    return sorted(found, key=lambda e: e["ts"])


def log_rows(path: Path | None) -> list[list[str]]:
    if path is None or not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        cols = line.split("\t")
        if len(cols) >= 5 and re.match(r"\d{4}-\d\d-\d\dT", cols[0]):
            rows.append(cols)
    return rows


def ready_runs(rows: list[list[str]]) -> list[list[list[str]]]:
    # why: a run is the rows from one "start" on in one worktree; every worktree counts, not only workflow ones
    runs: list[list[list[str]]] = []
    open_run: dict[str, list[list[str]]] = {}
    for cols in rows:
        if cols[1] != "ready" or len(cols) < 7:
            continue
        if cols[2] == "start" or cols[6] not in open_run:
            open_run[cols[6]] = []
            runs.append(open_run[cols[6]])
        open_run[cols[6]].append(cols)
    return runs


def waits_of(group: list[list[str]], waits: dict[str, list[list[str]]]) -> tuple[int, int, int]:
    # why: (seconds the run waited, of them to take off the run's step sum, of them to take off its tests row); a run
    # why: with a run= word matches its wait rows by it, and its step rows are net already; an older run matches the
    # why: wait rows of its worktree between its first and last row, the tests row's share up to that row
    def secs(cols: list[str]) -> int:
        return int(float(cols[3])) if cols[3] else 0

    if run := run_word(group):
        return sum(map(secs, waits.get(run, []))), 0, 0
    first, last, place = group[0][0], group[-1][0], group[0][6]
    # why: a wait row with its own run= word belongs to a newer run, never to this one
    mine = [c for c in waits.get("", []) if len(c) > 6 and c[6] == place and first < c[0] <= last]
    tests = next((c for c in group if c[2] == "tests"), None)
    if tests is None:
        return sum(map(secs, mine)), sum(map(secs, mine)), 0
    since = max((c[0] for c in group if c[0] < tests[0]), default=first)
    in_tests = sum(secs(c) for c in mine if since < c[0] <= tests[0])
    return sum(map(secs, mine)), sum(map(secs, mine)), in_tests


def waits_by_run(waits: list[list[str]]) -> dict[str, list[list[str]]]:
    found: dict[str, list[list[str]]] = {}
    for cols in waits:
        found.setdefault(detail(cols).get("run", ""), []).append(cols)
    return found


def run_word(group: list[list[str]]) -> str:
    return next((run for c in group if (run := detail(c).get("run"))), "")


def ready_series(rows: list[list[str]]) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {sid: [] for sid, _l, _s in LOCAL_STEPS}
    found["ready-total"], found["ready-wait"] = [], []
    waits = waits_by_run([c for c in rows if c[1] == "wait" and c[2] in READY_WAITS])
    golden = golden_steps.ready_rows(rows)
    for group in ready_runs(rows):
        steps = golden_steps.run_steps(group, golden)
        if "pr" not in steps or "tests" not in steps:
            continue  # why: a run that stopped early is not a make ready time
        waited, off, tests_off = waits_of(group, waits)
        spent = sum(int(float(c[3])) for c in group if c[2] in READY_TOTAL_STEPS)
        found["ready-total"].append([group[-1][0], max(0, spent - off)])
        found["ready-wait"].append([group[-1][0], waited])
        for sid, _label, step in LOCAL_STEPS:
            if step not in steps:
                continue
            took = int(float(steps[step][3])) - (tests_off if step == "tests" else 0)
            point: list[Any] = [steps[step][0], max(0, took)]
            if step == "tests":
                # why: what the step ran and how busy the Mac was; rows from before the columns have neither
                ran, load = number(steps[step], TESTS_COL), number(steps[step], LOAD_COL)
                point += [int(ran) if ran is not None else None, load]
            found[sid].append(point)
    return found


def ready_tags(group: list[list[str]]) -> tuple[str | None, str | None]:
    # why: a make ready run's path (full, docs or light: the "path=" word timing_rows.extras puts in a row's detail) and its golden gate (built or hit)
    path = next((detail(c)["path"] for c in group if detail(c).get("path")), None)
    gate = next((c[5] for c in group if c[2] == "gate" and len(c) > 5 and c[5] in ("built", "hit")), None)
    return path, gate


def landed_prs(rows: list[list[str]]) -> set[int]:
    return {
        int(detail(c)["pr"])
        for c in rows
        if c[1] == "land" and c[2] == "landed" and c[4] == "ok" and detail(c).get("pr", "").isdigit()
    }


def ci_run_for(points: list[list], num: int, branch: str | None, sha: str | None) -> list | None:
    # why: a reused branch name carries several PRs' runs; the exact head sha or the listed PR number wins, the branch is the fallback only when neither matches
    exact: list | None = None
    by_branch: list | None = None
    for point in points:
        # why: a run still carrying another PR's number is never this PR's, whatever its branch
        listed = int(point[4]) if len(point) > 4 and point[4] else None
        if listed not in (None, num):
            continue
        if listed == num or (sha is not None and len(point) > 5 and point[5] == sha):
            exact = point if exact is None or point[0] > exact[0] else exact
        elif branch is not None and len(point) > 6 and point[6] == branch:
            by_branch = point if by_branch is None or point[0] > by_branch[0] else by_branch
    return exact or by_branch


def ci_time_series(
    rows: list[list[str]],
    ci: dict[str, list[list]],
    heads: dict[int, tuple[str | None, str | None]] | None = None,
) -> list[list]:
    # why: per landed PR, its final make ready run plus its last green pull_request run, never the wait to the merge: [time, ci s, path, cache, local s, github s, PR, golden, local path]
    # why: GitHub empties a run's pull_requests once its PR merges, so the run is matched by its head branch or sha (heads: PR -> (branch, sha), or the pr row's own branch= / head= words), and by PR number only as a fallback
    landed = landed_prs(rows)
    mine: dict[int, tuple[str, int, tuple[str | None, str | None], tuple[str | None, str | None]]] = {}
    for group in ready_runs(rows):
        steps = {c[2]: c for c in group if c[4] == "ok"}
        pr = detail(steps["pr"]).get("pr", "") if "pr" in steps else ""
        if pr.isdigit() and "tests" in steps:
            total = sum(int(float(c[3])) for c in group if c[2] in READY_TOTAL_STEPS)
            words = detail(steps["pr"])
            own = (words.get("branch") or None, (words.get("head") or "")[:9] or None)
            mine[int(pr)] = (group[-1][0], total, ready_tags(group), own)
    out = []
    for num in sorted(landed & mine.keys()):
        branch, sha = (heads or {}).get(num, (None, None))
        branch, sha = branch or mine[num][3][0], sha or mine[num][3][1]
        best = ci_run_for(ci.get("ci-pr", []), num, branch, sha)
        if best is None:
            continue
        local, (path, golden) = mine[num][1], mine[num][2]
        out.append([best[0], local + best[1], best[2], best[3], local, best[1], num, golden, path])
    return out


def tag_counts(series: list[dict], steps_rows: list[list[str]]) -> dict:
    # why: tagged against untagged per tag, so no figure hides a run it could not split ("not split: n")
    def count(values: list[str | None], names: tuple[str, ...]) -> dict[str, int]:
        return {**{n: values.count(n) for n in names}, "untagged": sum(1 for v in values if v not in names)}

    def col(sid: str, at: int) -> list[str | None]:
        pts: list[list] = next((x["points"] for x in series if x["id"] == sid), [])
        return [p[at] if len(p) > at else None for p in pts]

    ready = [ready_tags(g) for g in ready_runs(steps_rows)]
    return {
        "ci_pr_path": count(col("ci-pr", 2), PATHS),
        "ci_pr_runs_path": count(col("ci-pr-runs", 3), PATHS),
        "ci_pr_cache_full": count(
            [
                p[3] if len(p) > 3 else None
                for p in next((x["points"] for x in series if x["id"] == "ci-pr"), [])
                if len(p) > 2 and p[2] == "full"
            ],
            ("cold", "warm"),
        ),
        "ready_path": count([r[0] for r in ready], PATHS),
        "ready_golden": count([r[1] for r in ready], ("built", "hit")),
        "ci_time": {"points": len(col("ci-time", 0))},
    }


def cpu_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: a series' CPU seconds, one [time, seconds] per point the series has a row for; a run counts only when every step has the column
    found: dict[str, list[list]] = {}
    golden = golden_steps.ready_rows(rows)
    for group in ready_runs(rows):
        steps = golden_steps.run_steps(group, golden)
        if "pr" not in steps or "tests" not in steps:
            continue
        spent = [number(c, CPU_COL) for c in group if c[2] in READY_TOTAL_STEPS]
        if spent and all(v is not None for v in spent):
            found.setdefault("ready-total", []).append([group[-1][0], round(sum(v for v in spent if v is not None), 1)])
        for sid, _label, step in LOCAL_STEPS:
            if step in steps and (v := number(steps[step], CPU_COL)) is not None:
                found.setdefault(sid, []).append([steps[step][0], v])
    found.update(panels_cpu(rows))
    for cols in rows:
        if len(cols) > 5 and cols[1] == "static" and cols[2] == "run" and cols[4] == "ok":
            if (v := number(cols, CPU_COL)) is not None:
                found.setdefault("static-" + (cols[5] if cols[5] in ("warm", "cold") else "warm"), []).append(
                    [cols[0], v]
                )
    return found


def panels_cpu(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: the CPU of a whole make panels run, as panels_series counts its seconds; a run counts only when every step has the column
    found: dict[str, list[list]] = {}
    for mode, stamp, run in panels_runs(rows):
        spent = [number(c, CPU_COL) for c in run]
        if all(v is not None for v in spent):
            found.setdefault("panels-" + mode, []).append([stamp, round(sum(v for v in spent if v is not None), 1)])
    return found


def merge_cpu(old: list[list], new: list[list]) -> list[list]:
    seen = {p[0] for p in new}
    return sorted([list(p) for p in new] + [list(p) for p in old if p[0] not in seen])


def attempt_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: one point per real make ready run, passed or not: [time, seconds, ok|failed, PR, attempt]
    # why: attempt is the pr row's tries (time_to_land.note_pr: pushes after a failed run or a red check, since
    # why: 12-22); rows before then counted every push, and the row's pushes= word holds that figure now
    # why: a run whose start stopped (mode refused; before the mode column, a failed start) is not an attempt
    found: dict[str, list[list]] = {"ready-attempts": [], "ready-golden-build": []}
    for group in ready_runs(rows):
        first = group[0]
        if first[2] != "start" or first[5] == "refused" or (first[5] != "ran" and first[4] != "ok"):
            continue
        done = next((c for c in group if c[2] == "pr" and c[4] == "ok"), None)
        secs = sum(int(float(c[3])) for c in group if c[2] in READY_TOTAL_STEPS and c[3])
        info = detail(done) if done else {}
        pr = int(info["pr"]) if info.get("pr", "").isdigit() else None
        attempt = int(info["attempt"]) if info.get("attempt", "").isdigit() else None
        # why: the pr row's first= word is the PR's first make ready start (failed tries and waits included), for the page's request-to-merged median; failed tries carry no PR and no first
        first_try = info.get("first") or None
        found["ready-attempts"].append([group[-1][0], secs, "ok" if done else "failed", pr, attempt, first_try])
    for cols in rows:
        if (
            len(cols) > 5
            and cols[1] == "ready"
            and cols[2] in ("tests", "gate")
            and cols[4] == "ok"
            and cols[5] in ("hit", "built")
        ):
            # why: the golden build's own seconds from the detail; the note is on the tests row
            # why: (the gate runs inside that step), on the gate row before
            took = detail(cols).get("secs", "")
            found["ready-golden-build"].append([cols[0], int(took) if took.isdigit() else None, cols[5]])
    return found


def panels_runs(rows: list[list[str]]) -> list[tuple[str, str, list[list[str]]]]:
    # why: one make panels run is the rows from its first step (PANELS_FIRST) on; only a whole run (all steps ok) is one: (mode, time of its last row, rows)
    out: list[tuple[str, str, list[list[str]]]] = []
    run: list[list[str]] = []
    stream: list[list[str] | None] = [c for c in rows if c[1] == "panels"]
    stream.append(None)
    for cols in stream:
        if run and (
            cols is None or cols[2] == PANELS_FIRST[0] or (cols[2] == PANELS_FIRST[1] and run[-1][2] != PANELS_FIRST[0])
        ):
            if len(run) >= PANELS_MIN_STEPS and all(c[4] == "ok" for c in run):
                out.append(
                    (run[0][5] if len(run[0]) > 5 and run[0][5] in ("warm", "cold") else "warm", run[-1][0], run)
                )
            run = []
        if cols is not None:
            run.append(cols)
    return out


def panels_series(rows: list[list[str]]) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {"panels-warm": [], "panels-cold": []}
    for mode, stamp, run in panels_runs(rows):
        found["panels-" + mode].append([stamp, sum(int(float(c[3])) for c in run)])
    return found


def static_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: make static writes one "static run" row per run (factory/agent/timed_run.py); a failed run is not a time
    found: dict[str, list[list]] = {"static-warm": [], "static-cold": []}
    for cols in rows:
        if len(cols) > 5 and cols[1] == "static" and cols[2] == "run" and cols[4] == "ok":
            mode = cols[5] if cols[5] in ("warm", "cold") else "warm"
            found["static-" + mode].append([cols[0], int(float(cols[3]))])
    return found


# why: flow_rows.py writes the deploy rows now and make wt still writes wt created rows (ship_rows.py); review and land rows are older log lines only: (series id, group, step, status the row must have, the extra value)
FLOW_ROWS = (
    ("review-time", "review", "end", "next"),
    ("deploy-site", "deploy", "site", "what"),
    ("deploy-pi", "deploy", "pi", "what"),
    ("deploy-windows", "deploy", "win", "what"),
    ("deploy-pi-win", "deploy", "pi-win", "what"),
    ("land-merged-tree", "land", "merged-tree", "mode"),
    ("golden-warm", "golden-warm", "build", "mode"),
    ("wt-created", "wt", "created", ""),
    # why: four parts of the site check (www/scripts/site_timing.py, runner site-check; build-pages is stage 1b, _build_pages)
    ("site-photo-early", "site-check", "photo-early", ""),
    ("site-photo-late", "site-check", "photo-late", ""),
    ("site-build-pages", "site-check", "build-pages", ""),
    ("site-search", "site-check", "search", ""),
) + golden_steps.ROWS  # why: a series per golden gate build step


def flow_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: one point per ok row: [time, seconds, the row's own word (review: what came next; deploy: what; land and golden: the mode column ran, built or hit)]
    found: dict[str, list[list]] = {sid: [] for sid, *_ in FLOW_ROWS}
    for cols in rows:
        if len(cols) < 5 or cols[4] != "ok":
            continue
        for sid, group, step, word in FLOW_ROWS:
            if cols[1] == group and cols[2] == step:
                extra = (cols[5] if len(cols) > 5 else "") if word == "mode" else detail(cols).get(word, "")
                found[sid].append([cols[0], int(float(cols[3] or 0))] + ([extra] if extra else []))
    return found


DOCS_GAP = 120  # why: rows of one docs-only make ready sit seconds apart; a longer gap, another worktree, or a step seen twice, starts a new run


def docs_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: the "docs" rows are the quick checks of a docs-only make ready, run side by side and stamped as each ends; one point per run with every step ok:
    # why: [time of its last row, wall seconds (first row to last, plus the first step's own), mode]
    found: list[list] = []
    run: list[list[str]] = []

    def close() -> None:
        if run and all(c[4] == "ok" for c in run):
            wall = (parse(run[-1][0]) - parse(run[0][0])).total_seconds() + float(run[0][3] or 0)
            found.append([run[-1][0], int(wall)] + ([run[0][5]] if run[0][5] else []))

    for cols in (c for c in rows if c[1] == "docs" and len(c) > 6):
        gap = (parse(cols[0]) - parse(run[-1][0])).total_seconds() if run else 0
        if run and (cols[6] != run[-1][6] or gap > DOCS_GAP or any(c[2] == cols[2] for c in run)):
            close()
            run = []
        run.append(cols)
    close()
    return {"docs-checks": found}


def host_index(rows: list[list[str]]) -> dict[str, str]:
    # why: the host of a row by its time, from the host= word of its detail column (index 10); a row with no such word, a word that is not a host, or a time two hosts wrote in the same second, is left out (never guessed)
    seen: dict[str, str | None] = {}
    for cols in rows:
        word = detail(cols).get("host", "")
        if word in HOSTS:
            seen[cols[0]] = word if seen.get(cols[0], word) == word else None
    return {t: h for t, h in seen.items() if h}


def with_hosts(points: list[list], index: dict[str, str]) -> list[list]:
    # why: lane T2/T3; the host is a trailing string on the point ("mac", "windows" or "cloud"), after the time, the seconds and any extras (www/admin/build-times.js hostOf); added only when known, a point that has one keeps it
    return [p if any(v in HOSTS for v in p[2:]) or p[0] not in index else [*p, index[p[0]]] for p in points]


def local_series(rows: list[list[str]]) -> dict[str, list[list]]:
    return {
        **docs_series(rows),
        **flow_series(rows),
        **ready_series(rows),
        **attempt_series(rows),
        **panels_series(rows),
        **static_series(rows),
        **phase_series(rows),
    }


def panel_steps(rows: list[list[str]]) -> dict:
    warm: dict[str, list[float]] = {}
    cpus: dict[str, list[float]] = {}
    last = ""
    order: list[str] = []
    for cols in rows:
        if cols[1] != "panels" or cols[4] != "ok":
            continue
        if cols[2] not in order:
            order.append(cols[2])
        if len(cols) > 5 and cols[5] == "warm":
            warm.setdefault(cols[2], []).append(float(cols[3]))
            if (spent := number(cols, CPU_COL)) is not None:
                cpus.setdefault(cols[2], []).append(spent)
            last = max(last, cols[0])
    steps = []
    for step in order:
        vals = warm.get(step)
        stat = (
            {"median": statistics.median(vals), "low": min(vals), "high": max(vals), "n": len(vals)} if vals else None
        )
        if stat and cpus.get(step):  # why: the CPU bay's figure, the warm side only (a cold side is not built here)
            stat["cpu_median"], stat["cpu_n"] = round(statistics.median(cpus[step]), 1), len(cpus[step])
        steps.append({"id": step, "warm": stat})
    return {"source": "local log", "measured": last or None, "steps": steps}


def merge(old: list[list], new: list[list], keep_old: bool, width: int = 2) -> list[list]:
    # why: width 1 matches a local point by its time alone, so a figure computed anew (net of waits) replaces the old one
    seen = {tuple(p[:width]) for p in new}
    out = [list(p) for p in new]
    if keep_old:
        out += [p for p in old if tuple(p[:width]) not in seen]
    return sorted(out, key=lambda p: (p[0], p[1] or 0))


def scope_of(sid: str) -> str | None:
    return SCOPE_AFFECTED if sid == "ready-tests" else None


def with_affects(events: list[dict]) -> list[dict]:
    return [
        {
            **e,
            "affects": EVENT_PRS.get(int(e.get("pr") or 0), e.get("affects", "")),
            "label": EVENT_LABELS.get(int(e.get("pr") or 0), e.get("label", "")),
        }
        for e in events
    ]


# why: series the build-times page reads by id; their labels are the id in words
ATTEMPT_LABELS = {
    "ci-pr-runs": "PR check runs, passed and failed (every run, with its result)",
    "ci-pr-wall": "PR checks, whole run (first queued to last job done)",
    "ci-pr-slowest-shard": "PR checks, the job that runs the tests (the slowest of three before 30 Dec)",
    "ci-pr-queue-wait": "PR checks, wait for a runner before the first job",
    "ready-attempts": "Make ready, every try (passed or stopped; passed ones carry the PR's first try)",
    "ready-golden-build": "Golden gate, the build itself (built or hit)",
}
ATTEMPT_SERIES = (
    "ci-pr-runs",
    "ci-pr-wall",
    "ci-pr-slowest-shard",
    "ci-pr-queue-wait",
    "ready-attempts",
    "ready-golden-build",
)


FLOW_LABELS = {
    "review-time": "Review, start to end of a review round",
    "deploy-site": "Website deploy, start to end",
    "deploy-pi": "Pi deploy, start to end",
    "deploy-windows": "Windows deploy, start to end",
    "deploy-pi-win": "Pi and Windows deployed together, start to end",
    "land-merged-tree": "Make land, the merged-tree guards (ran or hit)",
    "golden-warm": "Golden warm after a landing (built or hit)",
    "wt-created": "Worktree created",
    "docs-checks": "Docs-only make ready, the quick checks (whole set)",
    "land-total": "Make land, start to merged",
    "site-photo-early": "Site check, early photo step",
    "site-photo-late": "Site check, late photo step",
    "site-build-pages": "Site check, building the pages",
    "site-search": "Site check, search index",
} | golden_steps.LABELS


def describe(sid: str) -> tuple[str, str]:
    known = {
        **{sid_: label for sid_, label, _step in LOCAL_STEPS},
        **FLOW_LABELS,
        **PHASE_LABELS,
        **landing.LABELS,
        **ATTEMPT_LABELS,
        **dict(CI_JOBS.values()),
    }
    if sid in known:
        return known[sid], "CI" if sid.startswith("ci-") or sid in landing.LABELS else "local log"
    if sid.startswith("ci-shard-"):
        return f"CI test group {sid.removeprefix('ci-shard-')}", "CI"
    if sid == "ci-guards":
        return "CI guards job", "CI"
    if sid == "ci-time":
        return "CI time (final make ready + GitHub checks, per landed PR)", "CI and local log"
    if sid.startswith("ci-"):
        return ("PR checks (CI wall, pull request runs)" if sid == "ci-pr" else "CI wall, main pushes"), "CI"
    if sid == "waits":
        return "Waiting: make land, capacity and load holds, GitHub queue (30 s or more)", "CI and local log"
    if sid == "ready-total":
        return "Make ready (whole run, without waits)", "local log"
    if sid == "ready-wait":
        return "Make ready waits (heavy and golden slots, load, Windows slot)", "local log"
    return f"Make {sid.split('-')[0]}, " + sid.split("-")[1], "local log"


def _series_table() -> tuple[str, ...]:
    # why: the feed's series ids in order (hand-kept, build_times_series.columns.csv describes it); a row with a ci_job is that job's series
    with Path(__file__).with_name("build_times_series.csv").open(encoding="utf-8", newline="") as table:
        rows = list(csv.DictReader(table))
    CI_JOBS.update({r["ci_job"]: (r["id"], r["label"]) for r in rows if r["ci_job"]})
    return tuple(r["id"] for r in rows)


SERIES_IDS = _series_table()


def earlier_points(out: Path) -> tuple[dict[str, list], dict[str, list]]:
    # why: the points and the CPU points each series had in the last feed, kept when the local log is not here
    if not out.is_file():
        return {}, {}
    # why: a feed that is there but cannot be read stops the build; read as "no history" it would drop every older point
    try:
        old = json.loads(out.read_text(encoding="utf-8"))["series"]
        return {s["id"]: s["points"] for s in old}, {s["id"]: s.get("cpu", []) for s in old}
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise build_times_last.FeedError(f"the earlier build-times feed {out} cannot be read ({err})") from err


def series_entry(
    sid: str, earlier: tuple[dict, dict], now: tuple[dict, dict], hosts: dict[str, str], window: str | None = None
) -> dict[str, Any] | None:
    # why: one series of the feed from its earlier points and the ones just read ((points, cpu) each); None when it has no point
    label, source = describe(sid)
    # why: CI points are re-read from GitHub, local ones are kept from earlier builds when the log is not here
    width = 1 if sid in NET_SERIES else 3 if sid == "waits" else 2
    fresh = now[0].get(sid, [])
    old, old_cpu = earlier[0].get(sid, []), earlier[1].get(sid, [])
    if sid in REBUILT and fresh and window:
        old, old_cpu = ([p for p in kept if p[0] < window] for kept in (old, old_cpu))
    points = scrub(merge(old, fresh, keep_old=True, width=width))
    if source == "local log":
        points = with_hosts(points, hosts)
    if not points:
        return None
    entry: dict[str, Any] = {"id": sid, "label": label, "source": source, "points": points}
    if scope_of(sid):
        entry["scope"] = scope_of(sid)
    if seconds := merge_cpu(old_cpu, now[1].get(sid, [])):
        entry["cpu"] = seconds
    return entry


def build(out: Path, days: int, github: bool, log: Path | None, land: Path | None = None) -> dict:
    # why: out is the earlier feed, only read here (build_times_last.prior picks it); main() writes the new one
    previous, previous_cpu = earlier_points(out)
    rows = log_rows(log)
    ci = safe_ci_series(days, github)
    step_runs, read = ci.pop("_steps", []), ci.pop("_runs", [])
    prs = landing.closed_prs(gh, REPO, github, load_runs(), CACHE)
    heads = landing.pr_heads(landed_prs(rows), prs, CACHE)
    fresh = {**ci, **local_series(rows), "ci-time": ci_time_series(rows, ci, heads)}
    fresh["waits"] = wait_points(rows, ci.get("ci-pr-queue-wait", []), land)
    fresh.update(land_total_series(land))
    fresh["landing"] = landing.landing_series(prs, read)
    cpu = cpu_series(rows)
    hosts = host_index(rows)
    # why: the flow series come from FLOW_ROWS, not a second list
    groups = sorted({s for s in (*previous, *fresh) if s.startswith("ci-shard-")} - set(SERIES_IDS))
    ids = (*SERIES_IDS, *groups, *(row[0] for row in FLOW_ROWS))
    entries = (
        series_entry(sid, (previous, previous_cpu), (fresh, cpu), hosts, rows[0][0] if rows else None) for sid in ids
    )
    series = [entry for entry in entries if entry]
    steps = panel_steps(rows) if rows else None
    if steps is None:
        try:
            steps = json.loads(out.read_text(encoding="utf-8")).get("panel_steps")
        except (OSError, ValueError):
            steps = None
    events = merged_events() if github else []
    if not events and out.is_file():
        try:
            events = json.loads(out.read_text(encoding="utf-8")).get("events", [])
        except (OSError, ValueError):
            events = []
    return {
        "version": 1,
        "built": iso(datetime.now(UTC)),
        "series": series,
        "tags": tag_counts(series, rows),
        "panel_steps": steps,
        "station_steps": station_steps(rows) if rows else earlier(out, "station_steps"),
        "ci_steps": steps_ci.summary(step_runs, steps_ci.earlier(out)),
        "test_shards": build_times_shards.latest(read, out, REPO, gh),
        "events": with_affects(events),
        "code_size": build_times_code.code_size(hartlib.root.REPO_ROOT, CACHE, out),
        "code_files": build_times_code.code_files(hartlib.root.REPO_ROOT, out),
        "code_runs": runs_block(rows, ready_runs(rows), [run for _, _, run in panels_runs(rows)], datetime.now(UTC))
        or earlier(out, "code_runs"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--days", type=int, default=DAYS)
    parser.add_argument("--no-github", action="store_true")
    args = parser.parse_args()
    log = paths.timings_log()
    # why: the feed file is gitignored; where it is missing, the copy the last build kept carries the older points
    try:
        prior = build_times_last.prior(args.out, hartlib.root.REPO_ROOT)
        feed = build(prior, args.days, not args.no_github, log, land_dir())
    except build_times_last.FeedError as err:
        print(f"build-times feed not built: {err}", file=sys.stderr)
        return 1
    text = json.dumps(feed, separators=(",", ":")) + "\n"
    build_times_last.write_whole(args.out, text)
    build_times_last.keep(text)
    for s in feed["series"]:
        print(f"{s['id']}: {len(s['points'])} points, {s['points'][0][0]} to {s['points'][-1][0]} ({s['source']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
