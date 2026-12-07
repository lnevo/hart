#!/usr/bin/env python3
"""The weekly Dependabot batch lane: lane U-L13 of wiki/projects/ux-eight.md; the map desc says how."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent", "tools/status")
import close_rules  # noqa: E402
import events  # noqa: E402
import summary  # noqa: E402

FIELDS = "number,title,state,headRefName,url,statusCheckRollup"
Run = Callable[..., "subprocess.CompletedProcess[str]"]


class Plan(NamedTuple):
    land: list[dict[str, Any]]
    report: list[dict[str, Any]]


def run_cmd(args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=60, check=False, **kw)


def open_prs(run: Run = run_cmd) -> list[dict[str, Any]]:
    done = run(["gh", "pr", "list", "--state", "open", "--limit", "100", "--json", FIELDS])
    if done.returncode != 0:
        raise RuntimeError(f"gh pr list: {done.stderr.strip() or done.returncode}")
    prs = json.loads(done.stdout)
    if not isinstance(prs, list):
        raise RuntimeError("gh pr list: not a list")
    return close_rules.dependabot_prs(prs)


def plan(prs: list[dict[str, Any]]) -> Plan:
    green = [pr for pr in prs if summary.checks_state(pr.get("statusCheckRollup")) == "pass"]
    return Plan(green, [pr for pr in prs if pr not in green])


def lines(p: Plan) -> list[str]:
    out = [f"land #{pr['number']}: make land PR={pr['number']}  ({pr.get('title', '')})" for pr in p.land]
    for pr in p.report:
        state = summary.checks_state(pr.get("statusCheckRollup")) or "no check"
        out.append(f"report #{pr['number']}: check {state}  ({pr.get('title', '')})")
    return out or ["no open Dependabot PR"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="List the weekly Dependabot batch: the green PRs to land, the rest to report."
    )
    ap.add_argument("--log", action="store_true", help="log the batch as a lane event for the status portal")
    args = ap.parse_args(argv)
    try:
        p = plan(open_prs())
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as err:
        print(f"dependabot batch: {err}", file=sys.stderr)
        return 2
    print("\n".join(lines(p)))
    if args.log:
        events.append(
            "lane",
            f"batch: {len(p.land)} green to land, {len(p.report)} to report",
            project=close_rules.DEPENDABOT_ID,
            lane=close_rules.DEPENDABOT_LANE,
            status="running" if p.land or p.report else "done",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
