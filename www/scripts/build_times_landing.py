"""What a landed PR took, for the build-times feed: opened to merged on GitHub's clock, and its CI time: archive/history/wiki/projects/rerail.md, W7a."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from build_times_log import Log
from build_times_ready import ReadyRun
from build_times_util import SHARD, iso, parse, seconds_between

LIST_CACHE = "pulls-closed.json"
LIST_LAG = timedelta(hours=1)


def held_list(path: Path) -> tuple[datetime | None, list[dict]]:
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
        return parse(held["at"]), list(held["prs"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, []


def unlisted_merge(runs: dict[int, dict], prs: list[dict], asked: datetime) -> bool:
    listed = {p.get("merge_commit_sha") for p in prs}
    return any(
        r.get("event") == "push"
        and r.get("head_branch") == "main"
        and r.get("head_sha") not in listed
        and parse(r["created_at"]) >= asked - LIST_LAG
        for r in runs.values()
    )


def slim_pull(pr: dict) -> dict:
    head, base = pr.get("head") or {}, pr.get("base") or {}
    return {
        **{k: pr.get(k) for k in ("number", "created_at", "merged_at", "merge_commit_sha")},
        "head": {"ref": head.get("ref"), "sha": head.get("sha")},
        "base": {"ref": base.get("ref")},
    }


def closed_prs(gh: Callable[[list[str]], Any], repo: str, runs: dict[int, dict], cache: Path) -> list[dict]:
    path = cache / LIST_CACHE
    asked, prs = held_list(path)
    if asked and not unlisted_merge(runs, prs, asked):
        return prs
    now = iso(datetime.now(UTC))
    try:
        got = gh([f"repos/{repo}/pulls?state=closed&sort=updated&direction=desc&per_page=100"])
    except (RuntimeError, subprocess.TimeoutExpired) as err:
        print(f"warning: GitHub not read, the last PR list is used: {err}", file=sys.stderr)
        return prs
    if not isinstance(got, list):
        return prs
    prs = [slim_pull(p) for p in got]
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"at": now, "prs": prs}), encoding="utf-8")
    return prs


def landed_prs(log: Log) -> set[int]:
    return {pr for row in log["land"] if row.step == "landed" and row.ok and (pr := row.count("pr")) is not None}


def pr_heads(numbers: set[int], prs: list[dict], cache: Path) -> dict[int, tuple[str | None, str | None]]:
    # why: a landed PR's head does not change, so its branch and sha are kept once and read from then on
    listed = {p["number"]: p.get("head") or {} for p in prs}
    found: dict[int, tuple[str | None, str | None]] = {}
    for num in sorted(numbers):
        path = cache / f"pr-head-{num}.json"
        if path.is_file():
            info = json.loads(path.read_text(encoding="utf-8"))
        elif num in listed:
            info = {"branch": listed[num].get("ref"), "sha": (listed[num].get("sha") or "")[:9] or None}
            path.write_text(json.dumps(info), encoding="utf-8")
        else:
            continue
        found[num] = (info.get("branch"), info.get("sha"))
    return found


def newest_by(points: list[list], at: int) -> dict[Any, list]:
    found: dict[Any, list] = {}
    for point in points:
        if point[at] and (point[at] not in found or point[0] > found[point[at]][0]):
            found[point[at]] = point
    return found


def ci_time_series(
    ready: list[ReadyRun], landed: set[int], checks: list[list], heads: dict[int, tuple[str | None, str | None]]
) -> list[list]:
    # why: per landed PR, its final make ready run plus its last green pull_request run, never the wait to the merge: [time, ci s, path, cache, local s, github s, PR, golden, local path]
    # why: GitHub empties a run's pull_requests once its PR merges, so the run is matched by the PR number it still lists or the exact head sha, and by the branch only when neither matches (a reused branch carries several PRs' runs)
    # why: heads is PR -> (branch, sha); without one the pr row's own branch= and head= words are used
    unlisted = [point for point in checks if not point[4]]
    by_pr, by_sha, by_branch = newest_by(checks, 4), newest_by(unlisted, 5), newest_by(unlisted, 6)
    mine = {pr: run for run in ready if run.whole and (pr := run.steps["pr"].count("pr")) is not None}
    out = []
    for num in sorted(landed & mine.keys()):
        run = mine[num]
        words = run.steps["pr"].words
        branch, sha = heads.get(num, (None, None))
        exact = [p for p in (by_pr.get(num), by_sha.get(sha or words.get("head", "")[:9])) if p]
        best = max(exact, key=lambda p: p[0]) if exact else by_branch.get(branch or words.get("branch"))
        if best:
            ended, github, path, cache, *_ = best
            out.append([ended, run.spent + github, path, cache, run.spent, github, num, run.golden, run.path])
    return out


def gap(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    secs = int((parse(end) - parse(start)).total_seconds())
    return secs if secs >= 0 else None


def parts(opened: str, merged: str, run: dict, jobs: list[list]) -> dict[str, int] | None:
    done = {j[0].split(":", 1)[0]: j for j in jobs if j[3] == "success" and j[1] and j[2]}
    plan, gate, docs = done.get("plan"), done.get("check"), done.get("docs-light")
    groups = [j for name, j in done.items() if SHARD.match(name)]
    begun = run.get("run_started_at") or run.get("created_at")
    one = max([*groups, *([docs] if docs else [])], key=lambda j: j[2], default=None)
    if one and not plan and not gate:  # why: since 2026-12-31 one job plans, checks and reports
        plan, gate = [*one[:1], one[1], one[1]], [*one[:1], one[2], one[2]]
    if not plan or not gate or not one or not begun or plan[1] < begun:
        return None
    warm = done.get("schematic-warm")
    found = {
        "before_push": gap(opened, run.get("created_at")),
        "push": gap(run.get("created_at"), begun),
        "plan": gap(plan[1], plan[2]),
        "schematic_warm": gap(warm[1], warm[2]) if warm else 0,
        "group": max((gap(j[1], j[2]) or 0 for j in groups), default=0),
        "docs": gap(docs[1], docs[2]) if docs else 0,
        "gate": gap(gate[1], gate[2]),
        "merge": gap(gate[2], merged),
    }
    whole = gap(begun, gate[2])
    if whole is None or any(v is None for v in found.values()):
        return None
    wait = whole - sum(found[k] or 0 for k in ("plan", "schematic_warm", "group", "docs", "gate"))
    return {**found, "wait": wait} if wait >= 0 else None  # type: ignore[dict-item]


def landing_series(prs: list[dict], runs: list[tuple[dict, list[list], str | None]]) -> list[list]:
    pushed: dict[str, tuple[dict, list[list]]] = {}
    merged_runs: dict[str, dict[str, Any]] = {}
    for run, jobs, tag in runs:
        sha = run.get("head_sha")
        if run.get("conclusion") != "success" or not sha:
            continue
        if run.get("event") == "pull_request":
            if sha not in pushed or run["created_at"] > pushed[sha][0]["created_at"]:
                pushed[sha] = (run, jobs)
        elif run.get("event") == "push" and run.get("head_branch") == "main":
            took = seconds_between(run.get("run_started_at"), run.get("updated_at"))
            merged_runs[sha] = {"main": took, "main_tag": tag}
    found = []
    for pr in prs:
        opened, merged = pr.get("created_at"), pr.get("merged_at")
        head = (pr.get("head") or {}).get("sha")
        if not opened or not merged or not head or (pr.get("base") or {}).get("ref") != "main":
            continue
        split: dict[str, Any] | None = parts(opened, merged, *pushed[head]) if head in pushed else None
        if split is None:
            continue
        split |= merged_runs.get(pr.get("merge_commit_sha") or "", {})
        found.append([merged, gap(opened, merged), pr["number"], split])
    return sorted(found, key=lambda p: (p[0], p[2]))
