#!/usr/bin/env hart-python
"""The session-start list of open PRs nobody lands, with one owner alarm each: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import capacity  # noqa: E402
import owner_notify  # noqa: E402
import pr_owner  # noqa: E402
from pr_owner import Owner, Run, failing, landing, read, run_cmd  # noqa: E402

PROJECTS_ENV = "HART_CLAUDE_PROJECTS"  # why: the tests point the transcript search at a temporary folder
UNLANDED_AFTER = timedelta(hours=2)
IDLE_AFTER = timedelta(hours=1)  # why: a session whose transcript sat this long is not watching its PR
SWEEP_GH_TIMEOUT = 8
BRANCH_PREFIX = "agent/"  # why: only agent branches are shipped by make ready and landed by a session
LIST_FIELDS = "number,headRefName,statusCheckRollup,updatedAt"
LIST_LIMIT = 100
KEEP_NEW = timedelta(minutes=10)  # why: make ready records a PR after gh created it; the sweep's list can predate it


def pid_alive(pid: int) -> bool:
    return pid > 0 and capacity.pid_alive(pid)


def last_push(pr: Mapping[str, Any]) -> datetime | None:
    # why: commits in a 100-PR list passes GitHub's node limit; updatedAt is the push or a later comment or edit
    try:
        return datetime.fromisoformat(str(pr.get("updatedAt")).replace("Z", "+00:00"))
    except ValueError:
        return None


def transcript_touched(session: str) -> datetime | None:
    # why: a subagent writes only <session>/subagents/*.jsonl, so its parent's own transcript can sit still for hours
    if not session or "/" in session:
        return None
    base = Path(os.environ.get(PROJECTS_ENV) or Path.home() / ".claude" / "projects")
    times = []
    for path in [*base.glob(f"*/{session}.jsonl"), *base.glob(f"*/{session}/subagents/*.jsonl")]:
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            continue
    return datetime.fromtimestamp(max(times)).astimezone() if times else None


def owner_gone(owner: Owner | None, at: datetime, alive: Callable[[int], bool] = pid_alive) -> str:
    if owner is None:
        return "no owner recorded"
    # why: a record with a session but no CLAUDE_PID is judged by its transcript alone
    if (owner.pid or not owner.session) and not alive(owner.pid):
        return f"owner process {owner.pid or '(none)'} gone"
    last = transcript_touched(owner.session)
    if last is None and not owner.pid:
        return "owner session not found"
    if last is not None and at - last > IDLE_AFTER:
        return f"owner session idle since {last:%H:%M}"
    return ""


def unlanded(
    prs: Iterable[Mapping[str, Any]],
    at: datetime,
    is_landing: Callable[[int], bool] = landing,
    gone: Callable[[Owner | None, datetime], str] = owner_gone,
) -> list[tuple[int, str]]:
    found = []
    for pr in prs:
        number, branch = pr.get("number"), str(pr.get("headRefName") or "")
        pushed = last_push(pr)
        if not isinstance(number, int) or not branch.startswith(BRANCH_PREFIX) or pushed is None:
            continue
        if at - pushed < UNLANDED_AFTER or failing(pr.get("statusCheckRollup")) or is_landing(number):
            continue
        why = gone(read(number), at)
        if why:
            hours = (at - pushed).total_seconds() / 3600
            found.append((number, f"#{number} {branch}: last push {hours:.0f} h ago, {why}: make highball PR={number}"))
    return found


def list_open(timeout: float, run: Run = run_cmd) -> list[dict[str, Any]]:
    args = ["gh", "pr", "list", "--state", "open", "--limit", str(LIST_LIMIT), "--json", LIST_FIELDS]
    done = run(args, timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or f"exit {done.returncode}")
    prs = json.loads(done.stdout or "null")
    if not isinstance(prs, list):
        raise RuntimeError("gh pr list gave no list")
    return prs


def recent(owner: Owner, at: datetime) -> bool:
    try:
        return at - datetime.fromisoformat(owner.at) < KEEP_NEW
    except ValueError:
        return False


def sweep(at: datetime, timeout: float, run: Run = run_cmd, dry_run: bool = False) -> list[str]:
    try:
        prs = list_open(timeout, run)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as err:
        return [f"Unlanded PRs not read ({err}); make orient lists open PRs"]
    numbers = {pr["number"] for pr in prs if isinstance(pr.get("number"), int)}
    try:
        # why: a full page may leave open PRs out, and a record younger than the list may be a PR it predates
        # why: a dry run leaves open.json and the owner records as they are; open.json can drop an alarm
        if len(prs) < LIST_LIMIT and not dry_run:
            pr_owner.write_json(
                pr_owner.owners_dir() / pr_owner.OPEN_FILE, {"at": at.isoformat(), "open": sorted(numbers)}
            )
            for owner in pr_owner.read_all():
                if owner.pr not in numbers and not recent(owner, at):
                    pr_owner.drop(owner.pr)
    except OSError as err:
        return [f"Unlanded PRs not checked ({err})"]
    found = unlanded(prs, at)
    if not found:
        return []
    lines = ["Unlanded PRs (open, checks not failing, no live owner; land each or hand it off):"]
    lines += [f"  {line}" for _, line in found]
    return lines + ([] if dry_run else raise_alarms(found, at))


def raise_alarms(found: list[tuple[int, str]], at: datetime) -> list[str]:
    notices = [
        owner_notify.Notice(
            "pr-unlanded",
            f"pr-unlanded:{n}",
            f"PR #{n} is open and passing with no session landing it: make highball PR={n}",
        )
        for n, _ in found
    ]
    try:
        owner_notify.raise_new(notices, owner_notify.recent_events(at), dry_run=False)
    except OSError as err:
        return [f"  owner alarms not raised ({err})"]
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="list the open PRs nobody lands and raise an owner alarm for each")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sw = sub.add_parser("sweep", help="list the unlanded PRs and raise an owner alarm for each")
    sw.add_argument("--gh-timeout", type=float, default=SWEEP_GH_TIMEOUT)
    sw.add_argument("--dry-run", action="store_true", help="list them; write no record, raise no alarm")
    a = ap.parse_args(argv)
    lines = sweep(pr_owner.now(), a.gh_timeout, dry_run=a.dry_run)
    print("\n".join(lines), end="\n" if lines else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
