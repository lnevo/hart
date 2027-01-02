"""What the admin pages load of the work data: work-light.json for the pages read every minute, projects/<id>.json for the
project page. work.json stays whole beside them for local readers and is not published."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

# why: the id becomes a file name; www/admin/super/project-page.js asks for the same shape
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
TOP_UNREAD = ("decisions", "merge_stops")  # why: the pages read these from summary.json
PROJECT_UNREAD = ("goal", "questions", "coordinator", "samples_span", "unstarted", "page_done")
LANE_UNREAD = ("branch", "eta_cleared")
SAMPLE_READ = ("at", "mac_load1", "mac_cpus", "win_load1", "win_cpus", "sessions", "subagents")
MERGES_NAMED = 5  # why: the Superintendent's Last merged lists these in full; today's merges are on the duty board


def timeline(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # why: the pages take a project's start and end from the first and last event, and count and list its merges
    last = len(events) - 1
    return [
        {k: e[k] for k in ("at", "kind", "text") if k in e} if e["kind"] == "merge" else {"at": e["at"]}
        for i, e in enumerate(events)
        if i in (0, last) or e["kind"] == "merge"
    ]


def light_lane(lane: dict[str, Any]) -> dict[str, Any]:
    # why: a note that repeats the lane's What, or only names its worktree, is not drawn (hartLaneWords, hqLaneWords)
    what, text = lane.get("what"), lane.get("text", "")
    unread = (*LANE_UNREAD, "text") if what and (text == what or re.match(r"worktree\b", text)) else LANE_UNREAD
    return {k: v for k, v in lane.items() if k not in unread}


def light_project(p: dict[str, Any]) -> dict[str, Any]:
    # why: a project that is not running shows no merged lane; its counts are in total and finished
    lanes = p["lanes"] if p["status"] == "running" else [x for x in p["lanes"] if x["status"] not in ("done", "merged")]
    return {k: v for k, v in p.items() if k not in PROJECT_UNREAD} | {
        "lanes": [light_lane(x) for x in lanes],
        "timeline": timeline(p["timeline"]),
    }


def light(data: dict[str, Any], since: str) -> dict[str, Any]:
    """work.json cut to what Headquarters, Superintendent and Signals read; a merge before the day `since` keeps its time."""
    return {k: v for k, v in data.items() if k not in TOP_UNREAD} | {
        "projects": [light_project(p) for p in data["projects"]],
        "samples": [{k: s[k] for k in SAMPLE_READ if k in s} for s in data["samples"]],
        "merged": [
            {k: v for k, v in m.items() if k not in ("branch", "url")}
            if i < MERGES_NAMED or m["at"][:10] >= since
            else {"at": m["at"]}
            for i, m in enumerate(data["merged"])
        ],
    }


def project_samples(samples: list[dict[str, Any]], shown: int) -> list[dict[str, Any]]:
    # why: thinned to `shown`; every Windows sample stays, as Windows is sampled only about every fifth minute
    step = -(-len(samples) // shown) or 1
    return [
        {k: s[k] for k in SAMPLE_READ if k in s} for i, s in enumerate(samples) if i % step == 0 or "win_load1" in s
    ]


def write(
    folder: Path,
    data: dict[str, Any],
    inside: Callable[[int, int], list[dict[str, Any]]],
    shown: int,
    write_json: Callable[[Path, Any], None],
) -> None:
    """Write folder/work-light.json and folder/projects/<id>.json; `inside` gives the samples of a [from, to] span."""
    yesterday = (date.fromisoformat(data["built"][:10]) - timedelta(days=1)).isoformat()
    write_json(folder / "work-light.json", light(data, yesterday))
    projects = folder / "projects"
    projects.mkdir(exist_ok=True)
    written = set()
    for p in data["projects"]:
        if not SAFE_ID.fullmatch(p["id"]):
            print(f"work: no page data for a project whose id is no file name: {p['id']!r}", file=sys.stderr)
            continue
        own = project_samples(inside(*p["samples_span"]), shown) if p["samples_span"] else []
        one = {"schema": 1, "built": data["built"], "project": p, "samples": own}
        write_json(projects / f"{p['id']}.json", one)
        written.add(f"{p['id']}.json")
    for old in projects.glob("*.json"):
        if old.name not in written:
            old.unlink()
