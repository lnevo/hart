"""The worktree sweep's rule for a worktree whose PR closed unmerged; the sweep in wiki/AGENTS_GIT.md."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

GH_TIMEOUT = 60
GIT_TIMEOUT = 60
PR_LIMIT = 1000


def closed_by_branch(main: str, limit: int = PR_LIMIT) -> dict[str, list[dict]] | None:
    try:
        done = subprocess.run(
            ["gh", "pr", "list", "--state", "closed", "--search", "is:unmerged", "--limit", str(limit), "--json"]
            + ["headRefName,headRefOid,number,closedAt,state"],
            cwd=main,
            capture_output=True,
            text=True,
            timeout=GH_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    grouped: dict[str, list[dict]] = {}
    try:
        prs = json.loads(done.stdout or "[]")
        if not isinstance(prs, list):
            return None
        for pr in prs:
            if pr["state"] == "CLOSED":  # why: gh's closed state also lists merged PRs
                grouped.setdefault(pr["headRefName"], []).append(pr)
    except (ValueError, KeyError, TypeError):
        return None
    return grouped


def git(main: str, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(["git", "-C", main, *args], capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None


def ok(done: subprocess.CompletedProcess[str] | None) -> bool:
    return done is not None and done.returncode == 0


def origin_refs(main: str, branch: str, number: int) -> dict[str, str] | None:
    done = git(main, "ls-remote", "origin", f"refs/heads/{branch}", f"refs/pull/{number}/head")
    if done is None or done.returncode != 0:
        return None
    return {name: oid for oid, _, name in (l.partition("\t") for l in done.stdout.splitlines()) if name}


def from_pr(main: str, pr_head: str | None, head: str) -> bool:
    return bool(pr_head) and ok(git(main, "merge-base", "--is-ancestor", str(pr_head), head))


def on_a_remote(main: str, head: str, pull_head: str | None) -> bool:
    # why: GitHub keeps a closed PR's head as refs/pull/<N>/head after its branch is deleted
    if pull_head and (head == pull_head or ok(git(main, "merge-base", "--is-ancestor", head, pull_head))):
        return True
    done = git(main, "rev-list", "-n1", head, "--not", "--remotes")
    return done is not None and done.returncode == 0 and not done.stdout.strip()


@dataclass(frozen=True)
class Verdict:
    when: datetime | None = None
    why: str = ""
    wait: bool = False
    code: str = "closed"  # why: the --json entry's reason; worktree_rules.no_pr gives its own


NONE = Verdict()


class Probe(Protocol):
    def on_base(self) -> bool: ...

    def stopped(self) -> bool: ...

    def dirty(self) -> bool: ...


def judge(
    main: str,
    branch: str | None,
    head: str,
    probe: Probe,
    closed: Callable[[], dict[str, list[dict]] | None],
    opened: Callable[[], frozenset[str] | None],
) -> Verdict:
    if not branch:
        return NONE
    prs = (closed() or {}).get(branch)
    if not prs:
        return NONE
    live = opened()
    if live is not None and branch in live:
        return NONE
    pr = max(prs, key=lambda p: p["closedAt"])
    if probe.on_base() and not from_pr(main, pr.get("headRefOid"), head):
        return NONE  # why: a new worktree that reuses an old topic name starts from main; the idle rule judges it
    tag = f"its PR #{pr['number']} closed unmerged"
    if live is None:
        return Verdict(why=f"{tag}; GitHub did not say whether the branch has an open PR", wait=True)
    if probe.stopped():
        return Verdict(why=f"{tag}, and a rebase, bisect or merge is stopped part way in it")
    if probe.dirty():
        return Verdict(why=f"{tag}, and it has uncommitted or untracked changes")
    return remote_verdict(main, branch, head, pr, tag)


def remote_verdict(main: str, branch: str, head: str, pr: dict, tag: str) -> Verdict:
    refs = origin_refs(main, branch, pr["number"])
    if refs is None:
        return Verdict(why=f"{tag}; origin could not be read", wait=True)
    if f"refs/heads/{branch}" in refs:
        return Verdict(why=f"{tag}, and its branch is still on origin: delete it there or reopen the PR")
    if not on_a_remote(main, head, refs.get(f"refs/pull/{pr['number']}/head")):
        return Verdict(why=f"{tag}, and it has commits on no remote")
    return Verdict(datetime.fromisoformat(pr["closedAt"].replace("Z", "+00:00")), f"{tag}, its remote branch gone")
