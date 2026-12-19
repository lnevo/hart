#!/usr/bin/env hart-python
"""make cost: the step-timings log and GitHub job times, ranked (wiki/projects/repo-trim.md)."""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from calendar import timegm
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths  # noqa: E402


class Row(NamedTuple):
    at: float
    runner: str
    step: str
    seconds: float
    result: str


def parse(text: str, since: float) -> list[Row]:
    rows = []
    for line in text.splitlines():
        cols = line.split("\t")
        if len(cols) < 5:
            continue
        try:
            at = timegm(time.strptime(cols[0], "%Y-%m-%dT%H:%M:%SZ"))
            seconds = float(cols[3])
        except ValueError:
            continue
        if at >= since and cols[4] != "skipped":
            rows.append(Row(at, cols[1], cols[2], seconds, cols[4]))
    return rows


def p90(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(0.9 * len(ordered)))]


def ranked(rows: list[Row], runner: str, top: int) -> list[str]:
    by_step: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        if r.runner == runner:
            by_step[r.step].append(r.seconds)
    table = sorted(by_step.items(), key=lambda kv: -sum(kv[1]))[:top]
    return [
        f"| {step} | {len(v)} | {statistics.median(v):.0f} | {p90(v):.0f} | {sum(v) / 60:.0f} |" for step, v in table
    ]


def local(rows: list[Row], top: int) -> list[str]:
    out = []
    rows = [
        r for r in rows if r.runner != "land"
    ]  # why: the landed row spans time the ready and wait rows already count
    # why: waits first (nothing runs while they last), then the runners by their total seconds
    spent: dict[str, float] = defaultdict(float)
    for r in rows:
        spent[r.runner] += r.seconds
    for runner in sorted(spent, key=lambda name: (name != "wait", -spent[name])):
        out += [f"## {runner} ({spent[runner] / 60:.0f} min)", "", "| step | runs | median s | p90 s | total min |"]
        out += ["|---|---|---|---|---|", *ranked(rows, runner, top), ""]
    return out


def seconds_between(a: str, b: str) -> float:
    return timegm(time.strptime(b, "%Y-%m-%dT%H:%M:%SZ")) - timegm(time.strptime(a, "%Y-%m-%dT%H:%M:%SZ"))


def gh_json(args: list[str]) -> object:
    done = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise RuntimeError(
            done.stderr.strip().splitlines()[-1] if done.stderr.strip() else f"gh exit {done.returncode}"
        )
    return json.loads(done.stdout)


def ci(count: int, ask: Callable[[list[str]], object] = gh_json) -> list[str]:
    listed = ask(
        [
            "run",
            "list",
            "--workflow",
            "check.yml",
            "--status",
            "success",
            "--limit",
            str(count),
            "--json",
            "databaseId,event,createdAt",
        ]
    )
    queue: dict[str, list[float]] = defaultdict(list)
    took: dict[str, list[float]] = defaultdict(list)
    for run in listed:  # type: ignore[attr-defined]
        if run.get("event") != "pull_request":
            continue
        for job in ask(["run", "view", str(run["databaseId"]), "--json", "jobs"])["jobs"]:  # type: ignore[index]
            if job.get("conclusion") != "success" or not job.get("startedAt") or not job.get("completedAt"):
                continue
            queue[job["name"]].append(max(0.0, seconds_between(run["createdAt"], job["startedAt"])))
            took[job["name"]].append(seconds_between(job["startedAt"], job["completedAt"]))
    table = sorted(took.items(), key=lambda kv: -statistics.median(kv[1]))
    lines = [
        f"| {name} | {len(v)} | {statistics.median(v):.0f} | {p90(v):.0f} | {statistics.median(queue[name]):.0f} |"
        for name, v in table
    ]
    head = [f"## GitHub check jobs (last {count} passed runs, pull requests only)", ""]
    head += ["| job | runs | median s | p90 s | median start delay s |", "|---|---|---|---|---|"]
    return [*head, *lines, ""]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Where the time goes: each section is ranked by total seconds, with runs, median and p90. A wait is "
        "time spent doing nothing (the heavy slot, the load wait, a land's queue and CI wait): read the waits first. "
        "--ci N adds the job time and start delay of GitHub's last N passed check runs."
    )
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--ci", type=int, default=0, help="also read this many passed check runs from GitHub")
    ap.add_argument("--log", type=Path, default=None)
    a = ap.parse_args(argv)
    log = a.log or paths.cache_dir("step-timings.tsv")
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        print(f"cost_report: no timings log ({e})", file=sys.stderr)
        return 1
    rows = parse(text, time.time() - a.days * 86400)
    out = [f"# Cost report: the last {a.days:g} day(s), {len(rows)} timed runs", "", *local(rows, a.top)]
    if a.ci:
        try:
            out += ci(a.ci)
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as e:
            out += [f"(GitHub job times not read: {e})", ""]
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
