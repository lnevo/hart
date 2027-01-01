#!/usr/bin/env hart-python
"""The session-start list of open agent PRs that no live session has: ready to land, or what each waits on."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterable, Mapping
from datetime import timedelta
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import decisions  # noqa: E402
import events  # noqa: E402
import job_record  # noqa: E402
import session_registry  # noqa: E402
from pr_owner import FAILING, Run, landing, run_cmd  # noqa: E402

SWEEP_GH_TIMEOUT = 8
BRANCH_PREFIXES = ("agent/claude/", "worktree-agent-")
LIST_FIELDS = "number,title,headRefName,isCrossRepository,mergeable,autoMergeRequest,statusCheckRollup,body,labels"
LIST_LIMIT = 100
OTHER, OWN, NOBODY = "other", "own", "nobody"


class Facts(NamedTuple):
    """What this machine knows: the running sessions' ids and names, the starting session's own, and the records."""

    others: frozenset[str]
    own: frozenset[str]
    leads: list[job_record.Lead]
    jobs: list[dict[str, Any]]
    questions: list[decisions.Waiting]


def facts() -> Facts:
    found = session_registry.sessions()
    if found is None:
        raise RuntimeError("the session registry cannot be read")
    keys: dict[bool, set[str]] = {True: set(), False: set()}
    for s in found:
        if session_registry.alive(s.pid):
            keys[str(s.pid) == os.environ.get("CLAUDE_PID")] |= {k for k in (s.name, *s.ids()) if k}
    since = (events.now() - timedelta(days=decisions.LOOKBACK_DAYS)).date()
    asked = decisions.questions(events.read(since, kinds=("ask", "answer")), lambda _text: False)
    jobs = [j for j in job_record.read_all()[0] if j["state"] in job_record.OPEN]
    return Facts(frozenset(keys[False]), frozenset(keys[True]), job_record.leads(), jobs, asked)


def lane_of(pr: Mapping[str, Any], jobs: Iterable[Mapping[str, Any]]) -> tuple[str, str]:
    project, lane = job_record.pr_lane(dict(pr))
    return (project, lane) if project else next(((j["project"], j["lane"]) for j in jobs if j["project"]), ("", ""))


def pr_jobs(pr: Mapping[str, Any], jobs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    branch = job_record.link(str(pr["headRefName"]))
    return [j for j in jobs if j["pr"] == pr["number"] or (not j["pr"] and job_record.link(j["branch"]) == branch)]


def holder(pr: Mapping[str, Any], known: Facts) -> str:
    """OTHER: a job or lead record of the PR names another live session. OWN: only this one. NOBODY: an orphan."""
    jobs = pr_jobs(pr, known.jobs)
    project = lane_of(pr, jobs)[0]
    leads = [x for x in known.leads if x.project == project]

    def has(ids: frozenset[str]) -> bool:
        return any(j["who"].get("session") in ids for j in jobs) or any(x.of(ids, ids) for x in leads)

    return OTHER if has(known.others) else OWN if has(known.own) else NOBODY


def open_question(pr: Mapping[str, Any], known: Facts) -> str:
    project, lane = lane_of(pr, pr_jobs(pr, known.jobs))
    for q in known.questions:
        links = q["card"].get("links") or []
        same = bool(project) and project != events.UNOWNED and q["project"] == project
        if (
            f"pr:{pr['number']}" in links
            or (project and f"project:{project}" in links)
            or (same and not q["lane"])
            or (lane and q["project"] == project and q["lane"].lower() == lane.lower())
        ):
            return q["id"]
    return ""


def check_wait(rollup: Any) -> str:
    runs = [r for r in rollup or [] if isinstance(r, Mapping)]
    checks = [r for r in runs if r.get("name") == "check"]
    newest = max(checks, key=lambda r: str(r.get("completedAt") or r.get("startedAt") or ""), default={})
    if newest.get("conclusion") == "SUCCESS":
        return ""
    if newest.get("conclusion") not in FAILING:
        return "its check, not finished yet"
    red = {str(r.get("name")) for r in runs if r.get("conclusion") in FAILING and r.get("name") != "check"}
    return f"a red check ({', '.join(sorted(red)) or 'check'})"


def waits_on(pr: Mapping[str, Any], known: Facts) -> str:
    """What keeps the PR from landing; empty when it is ready."""
    reasons = [check_wait(pr.get("statusCheckRollup"))]
    if pr.get("mergeable") == "CONFLICTING":
        reasons.append("a merge conflict with main")
    if question := open_question(pr, known):
        reasons.append(f"owner question {question}")
    if any(label.get("name") == "hold" for label in pr.get("labels") or []):
        reasons.append("its hold label")
    reasons += [job_record.blocked_why(j) for j in pr_jobs(pr, known.jobs) if j["blocked_on"].get("why")]
    return "; ".join(r for r in reasons if r)


def lines(prs: Iterable[Mapping[str, Any]], known: Facts) -> list[str]:
    ready, waiting = [], []
    for pr in prs:
        number = pr["number"]
        if pr.get("isCrossRepository") or not str(pr["headRefName"]).startswith(BRANCH_PREFIXES) or landing(number):
            continue
        if (who := holder(pr, known)) == OTHER:
            continue
        name = f"#{number} {' '.join(str(pr['title']).split())}"
        if why := waits_on(pr, known):
            waiting.append(f"{'Yours' if who == OWN else 'Nobody has it'}, not ready: {name}: waits on {why}")
        elif not pr.get("autoMergeRequest"):
            said = "Yours and ready" if who == OWN else "Ready and nobody is landing it"
            ready.append(f"{said}: {name}: make land PR={number}")
    head = ["Open PRs no other session has (one with no work of its own takes them):"] if ready or waiting else []
    return head + [f"  {line}" for line in ready + waiting]


def list_open(timeout: float, run: Run = run_cmd) -> list[dict[str, Any]]:
    args = ["gh", "pr", "list", "--state", "open", "--limit", str(LIST_LIMIT), "--json", LIST_FIELDS]
    done = run(args, timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or f"exit {done.returncode}")
    prs = json.loads(done.stdout or "null")
    if not isinstance(prs, list):
        raise RuntimeError("gh pr list gave no list")
    return prs


def sweep(timeout: float, run: Run = run_cmd) -> list[str]:
    try:
        return lines(list_open(timeout, run), facts())
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as err:
        return [f"Unlanded PRs not read ({err}); make orient lists open PRs"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="list the open agent PRs that no live session has")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sw = sub.add_parser("sweep", help="one line per PR: ready with its command, or what it waits on")
    sw.add_argument("--gh-timeout", type=float, default=SWEEP_GH_TIMEOUT)
    a = ap.parse_args(argv)
    found = sweep(a.gh_timeout)
    print("\n".join(found), end="\n" if found else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
