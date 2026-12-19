#!/usr/bin/env hart-python
"""A check run's wall time, slowest shard and queue wait for the step summary: wiki/projects/test-cleanup.md, lane H2."""

# why: the `check` job waits on every shard, so it runs this last; it needs GH_TOKEN, GITHUB_REPOSITORY and GITHUB_RUN_ID
# why: and exits 0 whatever happens (a recorder never fails the job); build_times_feed.py works out the same numbers from the Actions API

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime

STAMP = "%Y-%m-%dT%H:%M:%SZ"
SHARD = re.compile(r"check shard \d/3")


def parse(text: str) -> datetime:
    return datetime.strptime(text, STAMP).replace(tzinfo=UTC)


def measures(created: str, ended: str, jobs: list[list]) -> dict[str, int]:
    # why: seconds; wall is run created to ended, slowest the longest ok shard job, queue run created to the first job start
    # why: a job is [name, started_at, completed_at, conclusion]; a measure with no data is left out
    found: dict[str, int] = {"wall": int((parse(ended) - parse(created)).total_seconds())}
    started = [parse(j[1]) for j in jobs if j[1]]
    if started:
        found["queue"] = max(0, int((min(started) - parse(created)).total_seconds()))
    shards = [
        int((parse(j[2]) - parse(j[1])).total_seconds())
        for j in jobs
        if SHARD.match(j[0]) and j[1] and j[2] and j[3] == "success"
    ]
    if shards:
        found["slowest"] = max(shards)
    return found


def started(info: dict) -> str:
    # why: created_at does not reset on a re-run; run_started_at does
    return info.get("run_started_at") or info["created_at"]


def line(found: dict[str, int]) -> str:
    names = (("wall", "CI wall from run created"), ("slowest", "slowest shard"), ("queue", "queue wait"))
    return "build-times: " + "; ".join(f"{label} {found[key]} s" for key, label in names if key in found)


def gh(path: str) -> dict:
    done = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False, timeout=60)
    return json.loads(done.stdout) if done.returncode == 0 else {}


def main() -> int:
    try:
        repo, run = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
        info = gh(f"repos/{repo}/actions/runs/{run}")
        jobs = [
            [j["name"], j.get("started_at"), j.get("completed_at"), j.get("conclusion")]
            for j in gh(f"repos/{repo}/actions/runs/{run}/jobs?per_page=100").get("jobs", [])
        ]
        text = line(measures(started(info), datetime.now(UTC).strftime(STAMP), jobs))
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(text + "\n")
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as err:
        print(f"ci_wall: no measure this run ({type(err).__name__}: {err})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
