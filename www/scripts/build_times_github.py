"""GitHub's part of the build-times feed: check.yml's runs and jobs, read once per build and kept in the cache."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from build_times_last import CACHE
from build_times_series import SERIES
from build_times_steps import slim_steps
from build_times_util import SHARD, job_name, parse, seconds_between

REPO = "lnevo/hart"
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
JOB_NAME = re.compile(r"check shard (\d+)/\d+|guards$")
CI_JOBS = {series.ci_job: series.id for series in SERIES if series.ci_job}
# why: the CI changes the owner asked to see on the timeline; each affects only the series of the source named
EVENT_PRS = {2773: "CI", 2782: "CI", 3120: "CI"}
# why: a marker the owner named; its chart label is this, not the PR title
EVENT_LABELS = {3120: "ci-trim done"}

Tag = tuple[str | None, str | None]


@dataclass
class Checks:
    runs: dict[int, dict]  # why: every run the cache holds, by id
    series: dict[str, list[list]] = field(default_factory=dict)
    read: list[tuple[dict, list[list], str | None]] = field(default_factory=list)  # why: (run, its jobs, its path tag)


def gh(args: list[str]) -> Any:
    done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=False, timeout=60)
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or "gh api failed")
    return json.loads(done.stdout)


def read_checks(days: int) -> Checks:
    held, now = load_runs(), datetime.now(UTC)
    try:
        held = refresh_runs(held, now - timedelta(days=days))
        return checks_of(held, now - timedelta(days=JOB_DAYS))
    except (RuntimeError, subprocess.TimeoutExpired) as err:
        print(f"warning: GitHub not read, no CI points this build: {err}", file=sys.stderr)
        return Checks(held)


def load_runs() -> dict[int, dict]:
    try:
        got = json.loads((CACHE / RUNS_CACHE).read_text(encoding="utf-8"))
        return {int(k): v for k, v in got.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def save_runs(runs: dict[int, dict], since: datetime) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = CACHE / (RUNS_CACHE + ".tmp")
    tmp.write_text(json.dumps({str(k): v for k, v in runs.items()}, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, CACHE / RUNS_CACHE)
    (CACHE / FLOOR).write_text(str(since.date()), encoding="utf-8")


def floor_day() -> date | None:
    # why: the day the runs cache has been read back to
    try:
        return date.fromisoformat((CACHE / FLOOR).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def refresh_runs(held: dict[int, dict], since: datetime) -> dict[int, dict]:
    # why: GitHub is asked only for runs created from the newest held run on (a cold cache reads all the days),
    # why: plus each held run that was not completed, by id; the cache is saved only when every read worked
    held = {k: v for k, v in held.items() if parse(v["created_at"]) >= since}
    created = [parse(v["created_at"]) for v in held.values()]
    found = fetch_runs(max(created, default=since))
    # why: days older than the cache's floor are read once when the range is widened (until: the day before the oldest held run)
    floor = floor_day()
    if created and (floor is None or since.date() < floor):
        found += fetch_runs(since, until=min(created))
    got = {r["id"]: slim_run(r) for r in found}
    for run_id, old in held.items():
        if run_id in got or old.get("status") == "completed":
            continue
        try:
            got[run_id] = slim_run(gh([f"repos/{REPO}/actions/runs/{run_id}"]))
        except RuntimeError as err:
            if "404" not in str(err):
                raise  # why: a run GitHub no longer has is dropped
    kept = {k: v for k, v in held.items() if k in got or v.get("status") == "completed"} | got
    save_runs(kept, since)
    return kept


def fetch_runs(since: datetime, until: datetime | None = None) -> list[dict]:
    # why: the runs list serves at most 1,000 results a query, so each UTC day is its own query (created=DAY); newest first, so the page that reaches `since` is the last one read
    # why: every status is listed, so a run still queued or running is cached as such and read again by id until it completes
    runs: list[dict] = []
    day, left = (until or datetime.now(UTC)).date(), MAX_RUN_PAGES
    while day >= since.date() and left > 0:
        for page in range(1, 11):
            got = gh([f"repos/{REPO}/actions/workflows/check.yml/runs?per_page=100&page={page}&created={day}"])
            batch = got.get("workflow_runs", []) if isinstance(got, dict) else []
            runs += batch
            left -= 1
            if len(batch) < 100 or left <= 0 or parse(batch[-1]["created_at"]) < since:
                break
        day -= timedelta(days=1)
    return [r for r in runs if parse(r["created_at"]) >= since]


def slim_run(run: dict) -> dict:
    kept = {k: run.get(k) for k in RUN_FIELDS if k in run}
    kept["pull_requests"] = [{"number": p.get("number")} for p in (run.get("pull_requests") or [])[:1]]
    return kept


def checks_of(runs: dict[int, dict], jobs_since: datetime) -> Checks:
    done = sorted(
        (run for run in runs.values() if run.get("status") == "completed"), key=lambda r: r["created_at"], reverse=True
    )
    read = [(run, jobs, run_tag(run, jobs)) for run, jobs in read_jobs(done, jobs_since)]
    series = run_points(done, {run["id"]: tag for run, _jobs, tag in read})
    for run, jobs, _tag in read:
        if run.get("conclusion", "success") == "success":
            for sid, points in (*job_points(jobs, run["updated_at"]).items(), *pr_measures(run, jobs).items()):
                series.setdefault(sid, []).extend(points)
    return Checks(runs, series, [(run, jobs, tag[0]) for run, jobs, tag in read])


def read_jobs(runs: list[dict], since: datetime) -> Iterator[tuple[dict, list[list]]]:
    budget = JOB_CAP
    for run in runs:
        if parse(run["created_at"]) < since:
            break
        # why: only a failed PR run is read for jobs (its path tag), the rest of the failed ones only for attempts
        if run.get("conclusion", "success") != "success" and (run.get("event"), run["conclusion"]) != (
            "pull_request",
            "failure",
        ):
            continue
        # why: jobs2 holds the steps tag_run reads; the older jobs-* files have none
        path = CACHE / f"jobs2-{run['id']}-{run.get('run_attempt') or 1}.json"
        if path.is_file():
            yield run, json.loads(path.read_text(encoding="utf-8"))
        elif budget > 0:
            budget -= 1
            jobs = fetch_jobs(run["id"])
            path.write_text(json.dumps(jobs), encoding="utf-8")
            yield run, jobs


def fetch_jobs(run_id: int) -> list[list]:
    got = gh([f"repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100"])
    keep = ("Warm the schematic", "Quick docs", "Light checks")
    return [
        [
            job_name(j),
            j.get("started_at"),
            j.get("completed_at"),
            j.get("conclusion"),
            [[x["name"], x.get("conclusion")] for x in j.get("steps", []) if x["name"].startswith(keep)],
            slim_steps(j),  # why: each step's seconds, from the payload this call already holds
        ]
        for j in got.get("jobs", [])
    ]


def run_tag(run: dict, jobs: list[list]) -> Tag:
    # why: a pull request run is tagged by path and cache; a main push's first value is its ran/reused tag
    if run.get("event") == "pull_request":
        return tag_run(jobs)
    if run.get("event") == "push" and run.get("head_branch") == "main":
        return (main_tag(jobs), None)
    return (None, None)


def tag_run(jobs: list[list]) -> Tag:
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


def main_tag(jobs: list[list]) -> str | None:
    # why: a main push takes the `passed` path (check.yml, plan job) when a pull request run already passed its tree: the shard jobs are skipped and the run only saves caches; "ran" = a shard job ran, "reused" = shards skipped
    # why: a skipped matrix job keeps its unexpanded name (`matrix.label && format('check shard...`), so shards are not matched by name when skipped: reused = the `guards` job skipped and no shard job ran
    if any(SHARD.match(j[0]) and j[3] in ("success", "failure") for j in jobs):
        return "ran"
    guards = [j for j in jobs if j[0] == "guards"]
    if not guards:  # why: since 2026-12-31 the check job itself passes at once
        return "reused" if any(j[0] == "check" and j[3] == "success" for j in jobs) else None
    return "reused" if all(j[3] == "skipped" for j in guards) else None


def run_points(runs: list[dict], tags: dict[int, Tag]) -> dict[str, list[list]]:
    # why: a failed or cancelled run is kept for the attempts (ci-pr-runs: time, seconds, conclusion), never in a median
    # why: a ci-pr point is [time, s, path, cache, PR, sha, branch] (GitHub empties a run's PR number once the PR merges, so the branch and sha are what join it to a landed PR), a ci-pr-runs point [time, s, conclusion, path, cache, PR]; None is untagged
    found: dict[str, list[list]] = {"ci-pr": [], "ci-main": [], "ci-pr-runs": []}
    for run in runs:
        ended, conclusion = run.get("updated_at"), run.get("conclusion", "success")
        secs = seconds_between(run.get("run_started_at"), ended)
        if secs is None or conclusion not in ("success", "failure"):
            continue
        path, cache = tags.get(run["id"], (None, None))
        if run.get("event") == "pull_request":
            prs = run.get("pull_requests") or [{}]
            number = prs[0].get("number") or None
            found["ci-pr-runs"].append([ended, secs, conclusion, path, cache, number])
            if conclusion == "success":
                sha = (run.get("head_sha") or "")[:9] or None
                found["ci-pr"].append([ended, secs, path, cache, number, sha, run.get("head_branch") or None])
        elif run.get("event") == "push" and run.get("head_branch") == "main" and conclusion == "success":
            found["ci-main"].append([ended, secs, path] if path else [ended, secs])
    return found


def job_points(jobs: list[list], ended: str) -> dict[str, list[list]]:
    found: dict[str, list[list]] = {}
    for name, started, completed, conclusion, *_steps in jobs:
        secs = seconds_between(started, completed) if conclusion == "success" else None
        if secs is None:
            continue
        match = JOB_NAME.match(name)
        if match:
            sid = f"ci-shard-{match.group(1)}" if match.group(1) else "ci-guards"
        elif name in CI_JOBS:
            sid = CI_JOBS[name]
        else:
            continue
        found.setdefault(sid, []).append([completed or ended, secs])
    return found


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


def merged_events() -> list[dict]:
    found = []
    for pr_number in EVENT_PRS:
        path = CACHE / f"pr-{pr_number}.json"
        if path.is_file():
            info = json.loads(path.read_text(encoding="utf-8"))
        else:
            try:
                got = gh([f"repos/{REPO}/pulls/{pr_number}"])
            except RuntimeError:
                continue
            info = {"merged_at": got.get("merged_at"), "title": got.get("title")}
            if info["merged_at"]:
                CACHE.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(info), encoding="utf-8")
        if info.get("merged_at"):
            label = f"#{pr_number} {info.get('title', '')}".strip()
            found.append({"ts": info["merged_at"], "pr": pr_number, "label": label})
    return sorted(found, key=lambda e: e["ts"])


def named_events(events: list[dict]) -> list[dict]:
    # why: the label and the source of the owner's list win over the ones an earlier feed or a PR title gave
    return [
        {
            **e,
            "label": EVENT_LABELS.get(int(e.get("pr") or 0), e.get("label", "")),
            "affects": EVENT_PRS.get(int(e.get("pr") or 0), e.get("affects", "")),
        }
        for e in events
    ]
