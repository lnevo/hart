#!/usr/bin/env hart-python
"""The measured build-times feed for the admin pages: wiki/projects/gm-pages.md, lane L5."""

from __future__ import annotations

import argparse
import json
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


REPO = "lnevo/hart"
OUT = hartlib.root.REPO_ROOT / "www" / "admin" / "data" / "build-times.json"
TESTS_OUT = OUT.with_name("test-timings.json")
CACHE = Path.home() / ".cache" / "hart" / "build-times"
MAX_RUN_PAGES = 12  # why: 100 runs a page; a month of successful runs is about this many
JOB_CAP = 120  # why: one jobs call per run; keeps one invocation cheap, the cache carries over
JOB_DAYS = 14
# why: the CI changes the owner asked to see on the timeline; each affects only the series of the source named (lane L11)
EVENT_PRS = {2773: "CI", 2782: "CI"}
JOB_NAME = re.compile(r"check shard (\d)/3|guards$")
READY_TOTAL_STEPS = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
# why: D1220-2b96 A; the waits a make ready run spends (capacity.py's slot and load waits, win_run.sh's Windows slot),
# why: left out of ready-total and ready-tests and shown as ready-wait. Rows with a run= word are already net of them
READY_WAITS = ("heavy-slot", "heavy-load", "golden-slot", "win-slot")
NET_SERIES = (
    "ready-total",
    "ready-tests",
)  # why: their old points held waits; a rebuilt point replaces the one at its time
LOCAL_STEPS = (
    ("ready-tests", "make ready tests (affected tests only, Mac)", "tests"),
    ("ready-checks", "Local checks (make ready, checks step)", "checks"),
    ("ready-golden", "Golden gate (make ready, gate step)", "gate"),
)
SCOPE_AFFECTED = (
    "affected"  # why: a series whose size depends on what the change touched; compare per test, not in total
)
TESTS_COL, LOAD_COL = (
    8,
    9,
)  # why: make ready rows from 2026-12-19: tests run and the 1-minute load average (run_progress.extras)
DETAIL_COL = 10  # why: lane H2; the k=v detail of a make ready pr row and a land landed row (time_to_land.py)
CPU_COL = (
    11  # why: the CPU seconds of the commands a step ran (run_progress.extras); rows from before 2026-12-20 have none
)
TEST_CAP = 2000  # why: the slowest tests by median wall seconds; the rest are in the log, 13,000 rows a full run
TEST_DAYS = 30
PANELS_FIRST = "hands"
PANELS_MIN_STEPS = 15


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def gh(args: list[str]) -> Any:
    done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=False, timeout=60)
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or "gh api failed")
    return json.loads(done.stdout)


def seconds_between(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    try:
        gap = (parse(end) - parse(start)).total_seconds()
    except ValueError:
        return None
    return int(gap) if gap > 0 else None


def run_points(runs: list[dict]) -> dict[str, list[list]]:
    # why: lane H2; a failed or cancelled run is kept for the attempts (ci-pr-runs: time, seconds, conclusion), never in a median
    found: dict[str, list[list]] = {"ci-pr": [], "ci-main": [], "ci-pr-runs": []}
    for run in runs:
        secs = seconds_between(run.get("run_started_at"), run.get("updated_at"))
        if secs is None:
            continue
        conclusion = run.get("conclusion", "success")
        if run.get("event") == "pull_request" and conclusion in ("success", "failure"):
            found["ci-pr-runs"].append([run["updated_at"], secs, conclusion])
        if conclusion != "success":
            continue
        if run.get("event") == "pull_request":
            key = "ci-pr"
        elif run.get("event") == "push" and run.get("head_branch") == "main":
            key = "ci-main"
        else:
            continue
        found[key].append([run["updated_at"], secs])
    return found


def job_points(jobs: list[list], ended: str) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {}
    for name, started, completed, conclusion in jobs:
        if conclusion != "success":
            continue
        secs = seconds_between(started, completed)
        if secs is None:
            continue
        match = JOB_NAME.match(name)
        if match:
            sid = f"ci-shard-{match.group(1)}" if match.group(1) else "ci-guards"
            found.setdefault(sid, []).append([completed or ended, secs])
    return found


def fetch_runs(since: datetime, pages: int = MAX_RUN_PAGES) -> list[dict]:
    runs: list[dict] = []
    for page in range(1, pages + 1):
        got = gh([f"repos/{REPO}/actions/workflows/check.yml/runs?per_page=100&page={page}&status=completed"])
        batch = got.get("workflow_runs", []) if isinstance(got, dict) else []
        runs += batch
        if len(batch) < 100 or parse(batch[-1]["created_at"]) < since:
            break
    return [r for r in runs if parse(r["created_at"]) >= since]


def cached_jobs(run_id: int, attempt: int, fetch: bool) -> list[list] | None:
    path = CACHE / f"jobs-{run_id}-{attempt}.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    if not fetch:
        return None
    got = gh([f"repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100"])
    jobs = [[j["name"], j.get("started_at"), j.get("completed_at"), j.get("conclusion")] for j in got.get("jobs", [])]
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jobs), encoding="utf-8")
    return jobs


def pr_measures(run: dict, jobs: list[list]) -> dict[str, list[list]]:
    # why: lane H2; PR checks from run created: the wall, the slowest shard and the queue wait (the same numbers factory/ci/ci_wall.py writes to the step summary)
    if run.get("event") != "pull_request" or not run.get("created_at"):
        return {}
    end = run["updated_at"]
    begin = run.get("run_started_at") or run["created_at"]  # why: created_at does not reset on a re-run
    found = {"ci-pr-wall": seconds_between(begin, end)}
    starts = [j[1] for j in jobs if j[1]]
    found["ci-pr-queue-wait"] = max(0, seconds_between(begin, min(starts)) or 0) if starts else None
    shards = [seconds_between(j[1], j[2]) for j in jobs if re.match(r"check shard \d/3", j[0]) and j[3] == "success"]
    found["ci-pr-slowest-shard"] = max((x for x in shards if x), default=None)
    return {sid: [[end, secs]] for sid, secs in found.items() if secs is not None}


def ci_series(days: int, github: bool) -> dict[str, list[list]]:
    if not github:
        return {}
    now = datetime.now(UTC)
    runs = fetch_runs(now - timedelta(days=days))
    series = run_points(runs)
    budget = JOB_CAP
    for run in runs:
        if parse(run["created_at"]) < now - timedelta(days=JOB_DAYS):
            break
        if run.get("conclusion", "success") != "success":
            continue  # why: lane H2; the feed reads failed runs for attempts only, not for job times
        attempt = run.get("run_attempt") or 1
        known = (CACHE / f"jobs-{run['id']}-{attempt}.json").is_file()
        if not known and budget <= 0:
            continue
        budget -= 0 if known else 1
        jobs = cached_jobs(run["id"], attempt, True)
        for sid, pts in job_points(jobs or [], run["updated_at"]).items():
            series.setdefault(sid, []).extend(pts)
        for sid, pts in pr_measures(run, jobs or []).items():
            series.setdefault(sid, []).extend(pts)
    return series


def safe_ci_series(days: int, github: bool) -> dict[str, list[list]]:
    try:
        return ci_series(days, github)
    except (RuntimeError, subprocess.TimeoutExpired) as err:
        print(f"warning: GitHub not read, no CI points this build: {err}", file=sys.stderr)
        return {}


def merged_events() -> list[dict]:
    found = []
    for number, affects in EVENT_PRS.items():
        path = CACHE / f"pr-{number}.json"
        if path.is_file():
            info = json.loads(path.read_text(encoding="utf-8"))
        else:
            try:
                info = gh([f"repos/{REPO}/pulls/{number}"])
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
                    "pr": number,
                    "label": f"#{number} {info.get('title', '')}".strip(),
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


def number(cols: list[str], at: int) -> float | None:
    try:
        return float(cols[at]) if len(cols) > at and cols[at] != "" else None
    except ValueError:
        return None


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


def waits_of(group: list[list[str]], waits: list[list[str]]) -> tuple[int, int, int]:
    # why: (seconds the run waited, of them to take off the run's step sum, of them to take off its tests row); a run
    # why: with a run= word matches its wait rows by it, and its step rows are net already; an older run matches the
    # why: wait rows of its worktree between its first and last row, the tests row's share up to that row
    def secs(cols: list[str]) -> int:
        return int(float(cols[3])) if cols[3] else 0

    run = next((detail(c)["run"] for c in group if detail(c).get("run")), "")
    if run:
        return sum(secs(c) for c in waits if detail(c).get("run") == run), 0, 0
    first, last, place = group[0][0], group[-1][0], group[0][6]
    # why: a wait row with its own run= word belongs to a newer run, never to this one
    mine = [c for c in waits if len(c) > 6 and c[6] == place and first < c[0] <= last and not detail(c).get("run")]
    tests = next((c for c in group if c[2] == "tests"), None)
    if tests is None:
        return sum(map(secs, mine)), sum(map(secs, mine)), 0
    since = max((c[0] for c in group if c[0] < tests[0]), default=first)
    in_tests = sum(secs(c) for c in mine if since < c[0] <= tests[0])
    return sum(map(secs, mine)), sum(map(secs, mine)), in_tests


def ready_series(rows: list[list[str]]) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {sid: [] for sid, _l, _s in LOCAL_STEPS}
    found["ready-total"], found["ready-wait"] = [], []
    waits = [c for c in rows if c[1] == "wait" and c[2] in READY_WAITS]
    for group in ready_runs(rows):
        steps = {c[2]: c for c in group if c[4] == "ok"}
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


def cpu_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: a series' CPU seconds, one [time, seconds] per point the series has a row for; a run counts only when every step has the column
    found: dict[str, list[list]] = {}
    for group in ready_runs(rows):
        steps = {c[2]: c for c in group if c[4] == "ok"}
        if "pr" not in steps or "tests" not in steps:
            continue
        spent = [number(c, CPU_COL) for c in group if c[2] in READY_TOTAL_STEPS]
        if spent and all(v is not None for v in spent):
            found.setdefault("ready-total", []).append([group[-1][0], round(sum(v for v in spent if v is not None), 1)])
        for sid, _label, step in LOCAL_STEPS:
            if step in steps and (v := number(steps[step], CPU_COL)) is not None:
                found.setdefault(sid, []).append([steps[step][0], v])
    for cols in rows:
        if len(cols) > 5 and cols[1] == "static" and cols[2] == "run" and cols[4] == "ok":
            if (v := number(cols, CPU_COL)) is not None:
                found.setdefault("static-" + (cols[5] if cols[5] in ("warm", "cold") else "warm"), []).append(
                    [cols[0], v]
                )
    return found


def merge_cpu(old: list[list], new: list[list]) -> list[list]:
    seen = {p[0] for p in new}
    return sorted([list(p) for p in new] + [list(p) for p in old if p[0] not in seen])


def tests_summary(rows: list[list[str]], now: datetime, days: int = TEST_DAYS, cap: int = TEST_CAP) -> dict:
    # why: the per-test log (factory/agent/unit_timings.py): iso, where, test, wall s, CPU s, outcome, worktree; one entry per test
    since = iso(now - timedelta(days=days))
    found: dict[str, list[list[str]]] = {}
    for cols in rows:
        if len(cols) >= 6 and cols[0] >= since:
            found.setdefault(cols[2], []).append(cols)
    tests: list[list[Any]] = []
    for name, got in found.items():
        walls = [w for c in got if (w := number(c, 3)) is not None]
        cpus = [v for c in got if (v := number(c, 4)) is not None]
        if not walls:
            continue
        failed = sum(1 for c in got if c[5] in ("fail", "error"))
        tests.append(
            [
                name,
                len(got),
                round(statistics.median(walls), 3),
                round(statistics.median(cpus), 3) if cpus else None,
                failed,
                max(c[0] for c in got),
            ]
        )
    tests.sort(key=lambda t: (-t[2], t[0]))
    return {
        "version": 1,
        "built": iso(now),
        "days": days,
        "columns": ["test", "runs", "median_wall_s", "median_cpu_s", "failed", "last"],
        "tests_seen": len(tests),
        "rows_read": sum(len(g) for g in found.values()),
        "wall_s_total": round(sum(t[2] * t[1] for t in tests), 1),
        "cpu_s_total": round(sum((t[3] or 0) * t[1] for t in tests), 1),
        "tests": tests[:cap],
    }


def detail(cols: list[str]) -> dict[str, str]:
    text = cols[DETAIL_COL] if len(cols) > DETAIL_COL else ""
    return dict(p.split("=", 1) for p in text.split() if "=" in p)


def attempt_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: lane H2; one point per real make ready run, passed or not: [time, seconds, ok|failed, PR, attempt]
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
        found["ready-attempts"].append([group[-1][0], secs, "ok" if done else "failed", pr, attempt])
    for cols in rows:
        if (
            len(cols) > 5
            and cols[1] == "ready"
            and cols[2] in ("tests", "gate")
            and cols[4] == "ok"
            and cols[5] in ("hit", "built")
        ):
            # why: the golden build's own seconds from the detail; the note is on the tests row since D1220-2b96 A
            # why: (the gate runs inside that step), on the gate row before
            took = detail(cols).get("secs", "")
            found["ready-golden-build"].append([cols[0], int(took) if took.isdigit() else None, cols[5]])
    return found


def land_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: lane H2; make land's one landed row per land: [time, seconds from the first real make ready start, ok|failed, PR, cause]
    found: list[list] = []
    for cols in rows:
        if len(cols) > 4 and cols[1] == "land" and cols[2] == "landed":
            info = detail(cols)
            pr = int(info["pr"]) if info.get("pr", "").isdigit() else None
            secs = int(float(cols[3])) if cols[3] and info.get("start") else None
            found.append([cols[0], secs, cols[4], pr, info.get("cause", "")])
    return {"land-time": found}


def panels_series(rows: list[list[str]]) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {"panels-warm": [], "panels-cold": []}
    run: list[list[str]] = []
    stream: list[list[str] | None] = [c for c in rows if c[1] == "panels"]
    stream.append(None)
    for cols in stream:
        if run and (cols is None or cols[2] == PANELS_FIRST):
            if len(run) >= PANELS_MIN_STEPS and all(c[4] == "ok" for c in run):
                mode = run[0][5] if len(run[0]) > 5 and run[0][5] in ("warm", "cold") else "warm"
                found["panels-" + mode].append([run[-1][0], sum(int(float(c[3])) for c in run)])
            run = []
        if cols is not None:
            run.append(cols)
    return found


def static_series(rows: list[list[str]]) -> dict[str, list[list]]:
    # why: make static writes one "static run" row per run (factory/agent/timed_run.py); a failed run is not a time
    found: dict[str, list[list]] = {"static-warm": [], "static-cold": []}
    for cols in rows:
        if len(cols) > 5 and cols[1] == "static" and cols[2] == "run" and cols[4] == "ok":
            mode = cols[5] if cols[5] in ("warm", "cold") else "warm"
            found["static-" + mode].append([cols[0], int(float(cols[3]))])
    return found


def local_series(rows: list[list[str]]) -> dict[str, list[list]]:
    return {
        **ready_series(rows),
        **attempt_series(rows),
        **land_series(rows),
        **panels_series(rows),
        **static_series(rows),
    }


def panel_steps(rows: list[list[str]]) -> dict:
    warm: dict[str, list[float]] = {}
    last = ""
    order: list[str] = []
    for cols in rows:
        if cols[1] != "panels" or cols[4] != "ok":
            continue
        if cols[2] not in order:
            order.append(cols[2])
        if len(cols) > 5 and cols[5] == "warm":
            warm.setdefault(cols[2], []).append(float(cols[3]))
            last = max(last, cols[0])
    steps = []
    for step in order:
        vals = warm.get(step)
        stat = (
            {"median": statistics.median(vals), "low": min(vals), "high": max(vals), "n": len(vals)} if vals else None
        )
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
    return [{**e, "affects": EVENT_PRS.get(int(e.get("pr") or 0), e.get("affects", ""))} for e in events]


# why: lane H2; series the build-times page reads by id; their labels are the id in words
ATTEMPT_SERIES = (
    "ci-pr-runs",
    "ci-pr-wall",
    "ci-pr-slowest-shard",
    "ci-pr-queue-wait",
    "ready-attempts",
    "ready-golden-build",
    "land-time",
)


def describe(sid: str) -> tuple[str, str]:
    steps = {sid_: label for sid_, label, _step in LOCAL_STEPS}
    if sid in ATTEMPT_SERIES:
        return sid.replace("-", " ").capitalize(), "CI" if sid.startswith("ci-") else "local log"
    if sid in steps:
        return steps[sid], "local log"
    if sid.startswith("ci-shard-"):
        return f"CI shard {sid[-1]}/3", "CI"
    if sid == "ci-guards":
        return "CI guards job", "CI"
    if sid.startswith("ci-"):
        return ("PR checks (CI wall, pull request runs)" if sid == "ci-pr" else "CI wall, main pushes"), "CI"
    if sid == "ready-total":
        return "Make ready (whole run, without waits)", "local log"
    if sid == "ready-wait":
        return "Make ready waits (heavy and golden slots, load, Windows slot)", "local log"
    return f"Make {sid.split('-')[0]}, " + sid.split("-")[1], "local log"


SERIES_IDS = (
    "ci-pr",
    "ci-main",
    "ci-shard-1",
    "ci-shard-2",
    "ci-shard-3",
    "ci-guards",
    "ready-total",
    "ready-wait",
    "ready-tests",
    "ready-checks",
    "ready-golden",
    "panels-warm",
    "panels-cold",
    "static-warm",
    "static-cold",
    *ATTEMPT_SERIES,
)


def earlier_points(out: Path) -> tuple[dict[str, list], dict[str, list]]:
    # why: the points and the CPU points each series had in the last feed, kept when the local log is not here
    if out.is_file():
        try:
            old = json.loads(out.read_text(encoding="utf-8")).get("series", [])
            return {s["id"]: s["points"] for s in old}, {s["id"]: s.get("cpu", []) for s in old}
        except (ValueError, KeyError):
            pass
    return {}, {}


def build(out: Path, days: int, github: bool, log: Path | None) -> dict:
    previous, previous_cpu = earlier_points(out)
    rows = log_rows(log)
    ci = safe_ci_series(days, github)
    fresh = {**ci, **local_series(rows)}
    cpu = cpu_series(rows)
    series = []
    for sid in SERIES_IDS:
        label, source = describe(sid)
        # why: CI points are re-read from GitHub, local ones are kept from earlier builds when the log is not here
        points = merge(previous.get(sid, []), fresh.get(sid, []), keep_old=True, width=1 if sid in NET_SERIES else 2)
        if points:
            entry: dict[str, Any] = {"id": sid, "label": label, "source": source, "points": points}
            if scope_of(sid):
                entry["scope"] = scope_of(sid)
            if seconds := merge_cpu(previous_cpu.get(sid, []), cpu.get(sid, [])):
                entry["cpu"] = seconds
            series.append(entry)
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
        "panel_steps": steps,
        "events": with_affects(events),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--tests-out", type=Path, default=TESTS_OUT)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--no-github", action="store_true")
    args = parser.parse_args()
    log = paths.cache_dir("step-timings.tsv")
    feed = build(args.out, args.days, not args.no_github, log)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(feed, separators=(",", ":")) + "\n", encoding="utf-8")
    summary = tests_summary(log_rows(paths.cache_dir("test-timings.tsv")), datetime.now(UTC))
    if summary["tests"]:
        args.tests_out.parent.mkdir(parents=True, exist_ok=True)
        args.tests_out.write_text(json.dumps(summary, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"test timings: {summary['tests_seen']} tests, {summary['rows_read']} rows ({args.tests_out.name})")
    for s in feed["series"]:
        print(f"{s['id']}: {len(s['points'])} points, {s['points'][0][0]} to {s['points'][-1][0]} ({s['source']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
