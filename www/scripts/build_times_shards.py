"""What one run's three test shards held: each shard's wall time, its check.sh jobs, test files and slowest tests, from the job logs."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from build_times_util import SHARD, parse

SHARDS = 3
TESTS_KEPT = 10  # the slowest single tests of a shard that the feed holds
TRIES = 3  # why: GitHub drops old logs; a run whose logs cannot be read gives way to the next, not to every run
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ?")
GROUP = re.compile(r"##\[group\](.+) \((\d+)s, passed\)$")  # check.sh's fold title of a passed job
STOP = re.compile(r"^::stop-commands::(.+)$")  # why: a job's own output sits between this and ::<token>::
BATCH = re.compile(r"^unit batch: (test_\w+)$")  # unit_batch.py, as each file of a bundle starts
RAN = re.compile(r"^Ran (\d+) tests? in ([\d.]+)s$")  # unittest's own line
ONE = re.compile(r"^(\d+\.\d+)s +(\w+) \((test\w*(?:\.\w+)+)\)$")  # a line of unittest's --durations list
SINGLE = re.compile(r"^unit-[\w-]+ (test_\w+(?:\.\w+)?)$")  # a job of one test file, or of one class of it


def parse_log(text: str) -> tuple[list[list], list[list], list[list]]:
    # why: jobs [name, seconds]; files [job, test file, tests, seconds]. A job over a whole folder names no file.
    # tests [job, module.Class.method, seconds], of the runs that printed their durations
    jobs: list[list] = []
    files: list[list] = []
    tests: list[list] = []
    job = name = token = None
    for raw in text.splitlines():
        line = STAMP.sub("", raw.lstrip("\ufeff"))
        if token is None and (stop := STOP.match(line)):
            token = f"::{stop.group(1)}::"
        elif line == token:
            token = None
        elif token is None and (group := GROUP.search(line)):
            job, name = group.group(1), None
            jobs.append([job, int(group.group(2))])
        elif token is None and line.startswith("##[endgroup]"):
            job = None
        elif job and (batch := BATCH.match(line)):
            name = batch.group(1)
        elif job and (ran := RAN.match(line)):
            single = SINGLE.match(job)
            file = name or (single.group(1) if single else None)
            if file:
                files.append([job, file, int(ran.group(1)), float(ran.group(2))])
            name = None
        elif job and (one := ONE.match(line)):
            tests.append([job, one.group(3), float(one.group(1))])
    return (
        sorted(jobs, key=lambda j: (-j[1], j[0])),
        sorted(files, key=lambda f: (-f[3], f[1])),
        sorted(tests, key=lambda t: (-t[2], t[1]))[:TESTS_KEPT],
    )


def job_log(repo: str, job_id: int) -> str:
    # why: a newer gh refuses a log with colour codes without the flag, an older one does not know the flag
    args = ["gh", "api", f"repos/{repo}/actions/jobs/{job_id}/logs"]
    for extra in (["--allow-escape-sequences"], []):
        done = subprocess.run(args + extra, capture_output=True, check=False, timeout=60)
        if not done.returncode:
            return done.stdout.decode("utf-8", "replace")
        if b"unknown flag" not in done.stderr:
            break
    raise RuntimeError(done.stderr.decode("utf-8", "replace").strip() or "gh api failed")


def full_runs(read: list[tuple]) -> list[dict]:
    # why: newest first, only a run whose three shards all passed; a selected pull request run has one shard
    found = [
        run
        for run, jobs, *_ in read
        if run.get("conclusion", "success") == "success"
        and sum(1 for j in jobs if SHARD.match(j[0]) and j[3] == "success") == SHARDS
    ]
    return sorted(found, key=lambda r: r["updated_at"], reverse=True)


def read_run(run: dict, repo: str, gh: Callable, log: Callable) -> dict[str, Any] | None:
    got = gh([f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100"])
    shards = []
    for job in got.get("jobs", []):
        match = SHARD.match(job["name"])
        if not match or job.get("conclusion") != "success":
            continue
        jobs, files, tests = parse_log(log(repo, job["id"]))
        if not jobs:
            return None  # why: no fold titles read, so the run tells nothing about its jobs
        check = [
            round((parse(s["completed_at"]) - parse(s["started_at"])).total_seconds())
            for s in job.get("steps", [])
            if s["name"].endswith("check.sh") and s.get("started_at") and s.get("completed_at")
        ]
        shards.append(
            {
                "shard": int(match.group(1)),
                "wall_s": round((parse(job["completed_at"]) - parse(job["started_at"])).total_seconds()),
                "check_s": check[0] if check else None,
                "jobs": jobs,
                "files": files,
                "tests": tests,
            }
        )
    if len(shards) != SHARDS:
        return None
    prs = run.get("pull_requests") or [{}]
    return {
        "run": run["id"],
        "t": run["updated_at"],
        "event": run.get("event"),
        "pr": prs[0].get("number"),
        "branch": run.get("head_branch"),
        "shards": sorted(shards, key=lambda s: s["shard"]),
    }


def latest(read: list[tuple], out: Path, repo: str, gh: Callable, log: Callable = job_log) -> dict[str, Any] | None:
    # why: the newest full run's shards; with none readable, the earlier feed's, which carry their own run's date
    try:
        previous = json.loads(out.read_text(encoding="utf-8")).get("test_shards")
    except (OSError, ValueError, AttributeError):
        previous = None
    for run in full_runs(read)[:TRIES]:
        if previous and previous.get("run") == run["id"]:
            return previous
        try:
            if found := read_run(run, repo, gh, log):
                return found
        except (RuntimeError, subprocess.TimeoutExpired, KeyError, ValueError) as err:
            print(f"warning: shard logs of run {run['id']} not read: {err}")
    return previous
