#!/usr/bin/env hart-python
"""Lanes U-L12 and U-L13 of archive/history/wiki/projects/ux-eight.md: the data each lane and project in work.json must carry, as counts."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

LANE_STATES = ("queued", "running", "remote", "review", "ci", "merged", "done", "blocked", "failed", "closed", "paused")
NEEDS_ETA = ("running",)
STEP_ETA = ("review", "ci", "remote")  # why: the lane workflow posts an ETA at review start, each fix round and CI wait
FINISHED = ("merged", "done")
SHOWN_DONE = ("closed", "merged", "done", "failed", "review")
PAUSED_RUNS = ("queued", "running", "remote", "ci", "blocked")
OPEN = "open_pr_numbers"  # why: gaps() adds the open PR numbers to each project it hands a project or lane check
TOPICS = "loose_topics"  # why: and the worktree topics that no event names as a lane, read from the timeline once
TAKEOVER = re.compile(r"\ATakeover-\d{8,14}\Z")
# why: one-off work (factory/status/unowned.py) has no plan to post an ETA against; a lane workflow run posts its own
NO_ETA_PROJECTS = ("unowned",)

Item = dict[str, Any]


@dataclass(frozen=True)
class Check:
    name: str
    label: str
    scope: Literal["lane", "project", "pr", "work"]
    gap: Callable[[Item, Item], bool]


CHECKS: list[Check] = []


def check(
    name: str, label: str, scope: Literal["lane", "project", "pr", "work"]
) -> Callable[[Callable[[Item, Item], bool]], Any]:
    def add(gap: Callable[[Item, Item], bool]) -> Callable[[Item, Item], bool]:
        CHECKS.append(Check(name, label, scope, gap))
        return gap

    return add


def waits_on_pr(p: Item, ln: Item) -> bool:  # why: close_rules.close keeps a lane whose PR is open
    return bool(set(ln.get("prs") or []) & set(p.get(OPEN) or ()))


def closed(p: Item, ln: Item) -> bool:
    stopped = p.get("status") in ("done", "paused", "parked")  # why: a finished lane there is no gap
    return stopped and ln.get("status") in SHOWN_DONE and ln.get("status") != "review"


def lacks_eta(p: Item, ln: Item) -> bool:
    # why: a blank ETA cleared on purpose is a judged lane, not missing data
    return not ln.get("eta_at") and not ln.get("eta_cleared") and (p.get("wave") or p.get("id")) not in NO_ETA_PROJECTS


@check("what", "no description", "lane")
def no_what(p: Item, ln: Item) -> bool:
    has_source = ln.get("prs") or ln.get("text") or ln.get("branch")  # why: portal text is derived, never written
    return bool(has_source) and not closed(p, ln) and not str(ln.get("what") or "").strip()


@check("eta", "running with no ETA", "lane")
def no_eta(p: Item, ln: Item) -> bool:
    return ln.get("status") in NEEDS_ETA and lacks_eta(p, ln)


@check("step_eta", "in review or CI with no ETA", "lane")
def no_step_eta(p: Item, ln: Item) -> bool:
    waits = p.get("status") == "running" and ln.get("status") in STEP_ETA
    return waits and lacks_eta(p, ln)


@check("paused_runs", "running in a paused project", "lane")
def paused_runs(p: Item, ln: Item) -> bool:
    return p.get("status") == "paused" and ln.get("status") in PAUSED_RUNS and not waits_on_pr(p, ln)


@check("event_lane", "a coordinator or project event shown as a lane", "lane")
def event_lane(p: Item, ln: Item) -> bool:
    lid = str(ln.get("id", ""))
    return bool(TAKEOVER.match(lid)) or lid in p[TOPICS]


@check("status", "unknown status", "lane")
def unknown_status(p: Item, ln: Item) -> bool:
    return ln.get("status") not in LANE_STATES


@check("all_merged", "running with every lane merged", "project")
def all_finished(p: Item, _: Item) -> bool:
    lanes = p.get("lanes") or []
    return p.get("status") == "running" and bool(lanes) and all(ln.get("status") in FINISHED for ln in lanes)


@check("done_shows", "done but showing a coordinator, an ETA or a running lane", "project")
def done_shows(p: Item, _: Item) -> bool:
    lanes = p.get("lanes") or []
    return p.get("status") == "done" and (
        bool(p.get("coordinator") or p.get("eta_at"))
        or any(ln.get("status") not in SHOWN_DONE and not waits_on_pr(p, ln) for ln in lanes)
    )


@check("no_waits", "running with no lanes and no waits line", "project")
def no_waits(p: Item, _: Item) -> bool:
    return p.get("status") == "running" and not p.get("lanes") and not str(p.get("waits") or "").strip()


@check("unowned", "open PR in no lane and not in the unowned group", "pr")
def unowned_pr(work: Item, pr: Item) -> bool:
    owned = {n for p in work.get("projects") or [] for ln in p.get("lanes") or [] for n in ln.get("prs") or []}
    return pr.get("number") not in owned and pr.get("number") not in (work.get("unowned") or [])


def loose_topics(timeline: list[Item]) -> set[Any]:
    topics = {e.get("topic") for e in timeline if e.get("kind") == "worktree" and not e.get("lane")}
    return topics - {e.get("lane") for e in timeline}


def gaps(work: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {c.name: [] for c in CHECKS}
    for c in CHECKS:
        if c.scope == "pr":
            out[c.name] += [f"#{pr.get('number', '?')}" for pr in work.get("open_prs") or [] if c.gap(work, pr)]
        if c.scope == "work" and c.gap(work, {}):
            out[c.name].append("work.json")
    open_nums = {pr.get("number") for pr in work.get("open_prs") or []}
    for item in work.get("projects") or []:
        pid = str(item.get("id", "?"))
        p = item | {OPEN: open_nums, TOPICS: loose_topics(item.get("timeline") or [])}
        for c in CHECKS:
            if c.scope == "project" and c.gap(p, {}):
                out[c.name].append(pid)
            if c.scope == "lane":
                out[c.name] += [f"{pid}/{ln.get('id', '?')}" for ln in p.get("lanes") or [] if c.gap(p, ln)]
    return out


def lanes_missing(found: dict[str, list[str]]) -> int:
    return len({ref for c in CHECKS if c.scope == "lane" for ref in found.get(c.name, [])})


def line(found: dict[str, list[str]]) -> str:
    if not any(found.values()):
        return ""
    parts = [f"{c.label} {len(found[c.name])}" for c in CHECKS if c.scope == "lane" and found[c.name]]
    out = [f"lanes missing data: {lanes_missing(found)}" + (f" ({', '.join(parts)})" if parts else "")]
    out += [f"projects {c.label}: {', '.join(found[c.name])}" for c in CHECKS if c.scope == "project" and found[c.name]]
    out += [f"{c.label}: {', '.join(found[c.name])}" for c in CHECKS if c.scope in ("pr", "work") and found[c.name]]
    return "; ".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Count the lanes and projects in work.json that miss data.")
    ap.add_argument("work_json")
    ap.add_argument("--list", action="store_true", help="name each lane or project, not only the counts")
    args = ap.parse_args(argv)
    try:
        with open(args.work_json, encoding="utf-8") as f:
            work = json.load(f)
        found = gaps(work)
        lanes = sum(len(p.get("lanes") or []) for p in work.get("projects") or [])
    except (OSError, ValueError, TypeError, AttributeError) as err:  # why: a file the check cannot read fails it
        print(f"work_check: {args.work_json} not checked: {err}", file=sys.stderr)
        return 2
    print(f"{lanes} lanes, {lanes_missing(found)} missing data")
    for c in CHECKS:
        print(f"  {c.name}: {len(found[c.name])} {c.scope}(s) {c.label}")
        if args.list:
            print("".join(f"    {ref}\n" for ref in found[c.name]), end="")
    return 1 if any(found.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
