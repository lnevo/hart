#!/usr/bin/env python3
"""The weekly Dependabot batch lane: lane U-L13 of wiki/projects/ux-eight.md; the map desc says how."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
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

FIELDS = "number,title,state,headRefName,url,statusCheckRollup,files"
REVIEWED_PATHS = (".github/",)  # why: land.py's RISKY rule; a bot PR there needs a review
LAND_TIMEOUT = 120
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


def needs_review(pr: dict[str, Any]) -> bool:
    return any(str(f.get("path", "")).startswith(REVIEWED_PATHS) for f in pr.get("files") or [] if isinstance(f, dict))


def why_not(pr: dict[str, Any]) -> str:
    state = summary.checks_state(pr.get("statusCheckRollup"))
    if state != "pass":
        return f"check {state or 'not run'}"
    return "changes .github/: needs a review" if needs_review(pr) else ""


def plan(prs: list[dict[str, Any]]) -> Plan:
    green = [pr for pr in prs if not why_not(pr)]
    return Plan(green, [pr for pr in prs if pr not in green])


def lines(p: Plan) -> list[str]:
    out = [f"land #{pr['number']}: make land PR={pr['number']}  ({pr.get('title', '')})" for pr in p.land]
    out += [f"report #{pr['number']}: {why_not(pr)}  ({pr.get('title', '')})" for pr in p.report]
    return out or ["no open Dependabot PR"]


def last_due(now: datetime) -> datetime:
    """The latest batch start (Monday 09:00) at or before now."""
    start = now.replace(hour=close_rules.BATCH_HOUR, minute=0, second=0, microsecond=0)
    start -= timedelta(days=(now.weekday() - close_rules.BATCH_DAY) % 7)
    return start if start <= now else start - timedelta(days=7)


def is_batch(ev: dict[str, Any]) -> bool:
    return (
        ev.get("project") == close_rules.DEPENDABOT_ID
        and ev.get("lane") == close_rules.DEPENDABOT_LANE
        and str(ev.get("text", "")).startswith("batch:")
    )


def due(now: datetime, folder: Path | None = None) -> bool:
    """True when no batch was logged since the last batch start."""
    start = last_due(now)
    for ev in events.read(start.date(), folder, kinds=("lane",)):
        try:
            at = datetime.fromisoformat(str(ev["at"]))
        except ValueError:
            continue
        if is_batch(ev) and at >= start:
            return False
    return True


def land(p: Plan, root: Path, run: Run = run_cmd) -> list[str]:
    """Start land.py's background job for each PR to land; one line each."""
    out = []
    for pr in p.land:
        n = str(pr["number"])
        try:
            done = run([sys.executable, str(root / "tools/agent/land.py"), n], cwd=root, timeout=LAND_TIMEOUT)
            ok, why = done.returncode == 0, (done.stderr or done.stdout).strip().splitlines()[-1:] or [""]
        except (OSError, subprocess.TimeoutExpired) as err:
            ok, why = False, [str(err)]
        out.append(f"#{n}: land started" if ok else f"#{n}: land not started ({why[0]})")
    return out


def status(p: Plan, landed: list[str] | None) -> str:
    """review when something needs a look or a land did not start; running while lands go; done with no PR."""
    failed = landed is not None and any(not ln.endswith("land started") for ln in landed)
    if p.report or failed:
        return "review"
    return "running" if p.land else "done"


def log_text(p: Plan, landed: list[str]) -> str:
    started = [ln.split(":")[0] for ln in landed if ln.endswith("land started")]
    parts = [f"landing {', '.join(started)}"] if started else []
    if p.report:
        parts.append("needs a look: " + "; ".join(f"#{pr['number']} {why_not(pr)}" for pr in p.report))
    if len(started) < len(p.land):
        parts.append("not started: " + "; ".join(ln for ln in landed if not ln.endswith("land started")))
    return "batch: " + ("; ".join(parts) or "no open Dependabot PR")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="List the weekly Dependabot batch: the green PRs to land, the rest to report."
    )
    ap.add_argument("--log", action="store_true", help="log the batch as a lane event for the status portal")
    ap.add_argument("--due", action="store_true", help="do nothing unless no batch was logged since Monday 09:00")
    ap.add_argument("--land", action="store_true", help="start make land's job for each PR to land")
    args = ap.parse_args(argv)
    if args.due and not due(datetime.now().astimezone()):
        print("dependabot batch: not due (this week's batch is logged)")
        return 0
    try:
        p = plan(open_prs())
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as err:
        print(f"dependabot batch: {err}", file=sys.stderr)
        return 2
    print("\n".join(lines(p)))
    landed = land(p, hartlib.root.REPO_ROOT) if args.land else []
    print("\n".join(landed))
    if args.log:
        events.append(
            "lane",
            log_text(p, landed) if args.land else f"batch: {len(p.land)} green to land, {len(p.report)} to report",
            project=close_rules.DEPENDABOT_ID,
            lane=close_rules.DEPENDABOT_LANE,
            status=status(p, landed if args.land else None),
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
