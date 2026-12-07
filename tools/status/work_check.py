#!/usr/bin/env python3
"""Lane U-L12 of wiki/projects/ux-eight.md: the data each lane and project in work.json must carry, as counts."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

LANE_STATES = ("queued", "running", "remote", "review", "ci", "merged", "done", "blocked", "failed", "closed")
NEEDS_ETA = ("running",)
FINISHED = ("merged", "done")

Item = dict[str, Any]


@dataclass(frozen=True)
class Check:
    name: str
    label: str
    scope: Literal["lane", "project"]
    gap: Callable[[Item, Item], bool]


def all_finished(p: Item, _: Item) -> bool:
    lanes = p.get("lanes") or []
    return p.get("status") == "running" and bool(lanes) and all(ln.get("status") in FINISHED for ln in lanes)


CHECKS = (
    Check("what", "no description", "lane", lambda p, ln: not str(ln.get("what") or "").strip()),
    Check("eta", "running with no ETA", "lane", lambda p, ln: ln.get("status") in NEEDS_ETA and not ln.get("eta_at")),
    Check("status", "unknown status", "lane", lambda p, ln: ln.get("status") not in LANE_STATES),
    Check("all_merged", "running with every lane merged", "project", all_finished),
)


def gaps(work: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {c.name: [] for c in CHECKS}
    for p in work.get("projects") or []:
        pid = str(p.get("id", "?"))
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
