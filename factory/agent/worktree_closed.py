"""The worktree sweep's rule for a worktree whose PR closed unmerged; the sweep in wiki/AGENTS_GIT.md."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from git_cmd import git_try
from github_prs import PrListError, pr_list

GH_TIMEOUT = 60
GIT_TIMEOUT = 60
PR_LIMIT = 1000


def closed_by_branch(main: str, limit: int = PR_LIMIT) -> dict[str, list[dict]] | None:
    try:
        prs = pr_list(
            *("--state", "closed", "--search", "is:unmerged", "--limit", str(limit)),
            fields="headRefName,headRefOid,number,closedAt,state",
            cwd=main,
            timeout=GH_TIMEOUT,
        )
    except PrListError:
        return None
    grouped: dict[str, list[dict]] = {}
    try:
        for pr in prs:
            if pr["state"] == "CLOSED":  # why: gh's closed state also lists merged PRs
                grouped.setdefault(pr["headRefName"], []).append(pr)
    except (ValueError, KeyError, TypeError):
        return None
    return grouped


def ok(done: subprocess.CompletedProcess[str] | None) -> bool:
    return done is not None and done.returncode == 0


def origin_refs(main: str, branch: str, number: int) -> dict[str, str] | None:
    done = git_try(
        "ls-remote", "origin", f"refs/heads/{branch}", f"refs/pull/{number}/head", cwd=main, timeout=GIT_TIMEOUT
    )
    if done is None or done.returncode != 0:
        return None
    return {name: oid for oid, _, name in (l.partition("\t") for l in done.stdout.splitlines()) if name}


def from_pr(main: str, pr_head: str | None, head: str) -> bool:
    return bool(pr_head) and ok(
        git_try("merge-base", "--is-ancestor", str(pr_head), head, cwd=main, timeout=GIT_TIMEOUT)
    )


def on_a_remote(main: str, head: str, pull_head: str | None) -> bool:
    # why: GitHub keeps a closed PR's head as refs/pull/<N>/head after its branch is deleted
    if pull_head and (
        head == pull_head or ok(git_try("merge-base", "--is-ancestor", head, pull_head, cwd=main, timeout=GIT_TIMEOUT))
    ):
        return True
    done = git_try("rev-list", "-n1", head, "--not", "--remotes", cwd=main, timeout=GIT_TIMEOUT)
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
