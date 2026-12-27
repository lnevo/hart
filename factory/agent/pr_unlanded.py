#!/usr/bin/env hart-python
"""The session-start list of open PRs nobody lands, with one owner alarm each: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import argparse
import json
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

hartlib.root.use("factory/agent", "factory/repo")
import job_record  # noqa: E402
import owner_notify  # noqa: E402
import pr_owner  # noqa: E402
from pr_owner import Run, failing, landing, run_cmd  # noqa: E402

UNLANDED_AFTER = timedelta(hours=2)
SWEEP_GH_TIMEOUT = 8
BRANCH_PREFIX = "agent/"  # why: only agent branches are shipped by make ready and landed by a session
LIST_FIELDS = "number,headRefName,statusCheckRollup,updatedAt,body,labels"
LIST_LIMIT = 100


def last_push(pr: Mapping[str, Any]) -> datetime | None:
    # why: commits in a 100-PR list passes GitHub's node limit; updatedAt is the push or a later comment or edit
    try:
        return datetime.fromisoformat(str(pr.get("updatedAt")).replace("Z", "+00:00"))
    except ValueError:
        return None


def on_hold(pr: Mapping[str, Any]) -> bool:
    # why: make land refuses a PR with this label; missing or odd labels keep the alarm
    labels = pr.get("labels")
    return isinstance(labels, list) and any(isinstance(x, dict) and x.get("name") == "hold" for x in labels)


def blocked_or_ahead(pr: Mapping[str, Any], at: datetime) -> bool:
    # why: a job that waits on purpose or is not due yet is no alarm; no record, a bad one or any error keeps the alarm
    try:
        jobs = job_record.matching(
            job_record.read_all()[0],
            pr=int(pr["number"]),
            branches=[str(pr["headRefName"])],
            lane=job_record.pr_lane(dict(pr)),
        )
        return bool(jobs) and (bool(jobs[0]["blocked_on"].get("why")) or job_record.local(jobs[0]["due"]) >= at)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        return False


def unlanded(
    prs: Iterable[Mapping[str, Any]],
    at: datetime,
    is_landing: Callable[[int], bool] = landing,
) -> list[tuple[int, str]]:
    found = []
    for pr in prs:
        number, branch = pr.get("number"), str(pr.get("headRefName") or "")
        pushed = last_push(pr)
        if not isinstance(number, int) or not branch.startswith(BRANCH_PREFIX) or pushed is None:
            continue
        if (
            at - pushed < UNLANDED_AFTER
            or on_hold(pr)
            or failing(pr.get("statusCheckRollup"))
            or is_landing(number)
            or blocked_or_ahead(pr, at)
        ):
            continue
        hours = (at - pushed).total_seconds() / 3600
        found.append((number, f"#{number} {branch}: last push {hours:.0f} h ago: make land PR={number}"))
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


def sweep(at: datetime, timeout: float, run: Run = run_cmd, dry_run: bool = False) -> list[str]:
    try:
        prs = list_open(timeout, run)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as err:
        return [f"Unlanded PRs not read ({err}); make orient lists open PRs"]
    numbers = {pr["number"] for pr in prs if isinstance(pr.get("number"), int)}
    try:
        # why: a full page may leave open PRs out; a dry run leaves open.json as it is, since it can drop an alarm
        if len(prs) < LIST_LIMIT and not dry_run:
            pr_owner.write_json(
                pr_owner.owners_dir() / pr_owner.OPEN_FILE, {"at": at.isoformat(), "open": sorted(numbers)}
            )
    except OSError as err:
        return [f"Unlanded PRs not checked ({err})"]
    found = unlanded(prs, at)
    if not found:
        return []
    lines = ["Unlanded PRs (open, checks not failing, no land job; land each or hand it off):"]
    lines += [f"  {line}" for _, line in found]
    return lines + ([] if dry_run else raise_alarms(found, at))


def raise_alarms(found: list[tuple[int, str]], at: datetime) -> list[str]:
    notices = [
        owner_notify.Notice(
            "pr-unlanded",
            f"pr-unlanded:{n}",
            f"PR #{n} is open and passing with no session landing it: make land PR={n}",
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
    sw.add_argument("--dry-run", action="store_true", help="list them; write no open list, raise no alarm")
    a = ap.parse_args(argv)
    lines = sweep(pr_owner.now(), a.gh_timeout, dry_run=a.dry_run)
    print("\n".join(lines), end="\n" if lines else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
