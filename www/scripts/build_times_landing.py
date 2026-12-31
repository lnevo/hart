"""One landing time for the build-times feed, PR opened to merged on GitHub's clock: wiki/projects/rerail.md, W7a."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from build_times_util import SHARD, iso, parse, seconds_between

LABELS = {"landing": "Landing, PR opened to merged"}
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


def closed_prs(
    gh: Callable[[list[str]], Any], repo: str, github: bool, runs: dict[int, dict], cache: Path
) -> list[dict]:
    if not github:
        return []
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


def pr_heads(numbers: set[int], prs: list[dict], cache: Path) -> dict[int, tuple[str | None, str | None]]:
    listed = {p["number"]: p.get("head") or {} for p in prs}
    found: dict[int, tuple[str | None, str | None]] = {}
    for num in sorted(numbers):
        path = cache / f"pr-head-{num}.json"
        if num in listed:
            head = listed[num]
            info = {"branch": head.get("ref"), "sha": (head.get("sha") or "")[:9] or None}
            cache.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(info), encoding="utf-8")
        elif path.is_file():
            info = json.loads(path.read_text(encoding="utf-8"))
        else:
            continue
        found[num] = (info.get("branch"), info.get("sha"))
    return found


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
    green = [r for r in runs if r[0].get("conclusion") == "success"]
    found = []
    for pr in prs:
        opened, merged = pr.get("created_at"), pr.get("merged_at")
        head = (pr.get("head") or {}).get("sha")
        if not opened or not merged or not head or (pr.get("base") or {}).get("ref") != "main":
            continue
        mine = [r for r in green if r[0].get("event") == "pull_request" and r[0].get("head_sha") == head]
        if not mine:
            continue
        run, jobs, _tag = max(mine, key=lambda r: r[0]["created_at"])
        split: dict[str, Any] | None = parts(opened, merged, run, jobs)
        if split is None:
            continue
        for main, _jobs, tag in green:
            if main.get("event") == "push" and main.get("head_branch") == "main":
                if main.get("head_sha") == pr.get("merge_commit_sha"):
                    took = seconds_between(main.get("run_started_at"), main.get("updated_at"))
                    split |= {"main": took, "main_tag": tag}
        found.append([merged, gap(opened, merged), pr["number"], split])
    return sorted(found, key=lambda p: (p[0], p[2]))
