"""What GitHub says of a worktree's branch, for the worktree sweep (ship_tidy.py): its open, merged and closed PRs."""

from __future__ import annotations

import json
import math
import subprocess
import time
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from ship_base import ShipError, gh

GH_TIMEOUT = 10  # why: each tree costs up to two gh calls, and the hook stops the sweep at 45 s
PER_BRANCH = 30
FIELDS = "nodes { number state mergedAt closedAt headRefOid } pageInfo { hasNextPage }"


class Tree(NamedTuple):
    path: Path
    branch: str
    head: str
    lock: str = ""
    hold: str = ""  # why: the merge time of a tree with changes, which is moved aside and never deleted
    deadline: float = math.inf
    prs: tuple[dict, ...] | None = None  # why: the sweep's one list call; None asks GitHub for this tree alone


def left(tree: Tree, most: float = 120) -> float:
    return max(1.0, min(most, tree.deadline - time.monotonic()))


def whole(answer: dict) -> bool:
    """Whether the list call gave every PR of the branch, each with the fields the checks read."""
    return answer["pageInfo"]["hasNextPage"] is False and all(
        type(p["number"]) is int
        and p["state"] in ("OPEN", "CLOSED", "MERGED")
        and bool(p["headRefOid"])
        and (p["state"] != "MERGED" or bool(p["mergedAt"]))
        for p in answer["nodes"]
    )


def by_branch(main: Path, branches: Iterable[str], timeout: float) -> dict[str, tuple[dict, ...]]:
    """The PRs of each branch, in one call; a branch it could not read whole is left out, so it is asked alone."""
    names = sorted(set(branches))
    asks = (
        f"b{i}: pullRequests(first: {PER_BRANCH}, headRefName: {json.dumps(n)}) {{ {FIELDS} }}"
        for i, n in enumerate(names)
    )
    query = (
        f"query($owner: String!, $repo: String!) {{ repository(owner: $owner, name: $repo) {{ {' '.join(asks)} }} }}"
    )
    how = ("-F", "owner={owner}", "-F", "repo={repo}", "-f", f"query={query}")
    if not names:
        return {}
    try:
        done = gh(main, "api", "graphql", *how, check=False, timeout=timeout)
        answers = json.loads(done.stdout if done.returncode == 0 else "")["data"]["repository"]
        read = {name: answers[f"b{i}"] for i, name in enumerate(names)}
        return {name: tuple(answer["nodes"]) for name, answer in read.items() if whole(answer)}
    except (OSError, ValueError, KeyError, TypeError, ShipError):
        return {}


def ask(main: Path, tree: Tree, state: str, fields: str) -> list[dict]:
    """The branch's PRs in that state; ValueError when GitHub's answer cannot be read."""
    if not tree.branch:
        return []  # why: detached; gh would list every branch's PRs
    if tree.prs is not None:
        return [p for p in tree.prs if state in ("all", p["state"].lower())]
    how = ("--head", tree.branch, "--state", state, "--json", fields)
    try:
        done = gh(main, "pr", "list", *how, check=False, timeout=left(tree, GH_TIMEOUT))
    except OSError as exc:
        raise ShipError(f"gh did not run ({exc})") from exc
    listed = json.loads(done.stdout if done.returncode == 0 else "")
    if not isinstance(listed, list):
        raise ValueError("gh pr list gave no list")
    return listed


def open_pr(main: Path, tree: Tree) -> str:
    try:
        return ", ".join(f"#{p['number']}" for p in ask(main, tree, "open", "number"))
    except ValueError:
        return "unreadable"


def merged_at(main: Path, tree: Tree, fetch: bool = True, state: str = "merged") -> str:
    """When the PR that holds the worktree's HEAD merged, or closed unmerged with `state` closed; else empty."""
    when = f"{state}At"
    try:
        listed = [
            p
            for p in ask(main, tree, state, f"{when},headRefOid,state")
            if p.get("state") != "MERGED" or state == "merged"
        ]
    except ValueError as exc:
        raise ShipError("cannot tell if its PR merged (gh pr list failed)") from exc
    # why: a new worktree that reuses an old topic is not merged; only a PR whose head is this HEAD or holds it is
    verdicts = [holds(main, str(p.get("headRefOid") or ""), tree, fetch) if tree.head else False for p in listed]
    own = [p for p, v in zip(listed, verdicts) if v]
    if not own and None in verdicts:
        raise ShipError("PR head not local")
    return (max(str(p.get(when) or "") for p in own) or "unknown") if own else ""


def holds(main: Path, pr_head: str, tree: Tree, fetch: bool = True) -> bool | None:
    """Whether the PR head is the tree's or holds it; None when git cannot tell (even after a fetch of the PR head)."""
    if not pr_head:
        return False
    if pr_head == tree.head:
        return True

    def ask_git(*args: str) -> int:
        return subprocess.run(["git", *args], cwd=main, capture_output=True, timeout=left(tree, GH_TIMEOUT)).returncode

    ancestor = ("merge-base", "--is-ancestor", tree.head, pr_head)
    try:
        code = ask_git(*ancestor)
        if code == 128 and fetch:  # why: git cannot read the commit: this clone never fetched the PR's branch
            ask_git("fetch", "-q", "origin", pr_head)
            code = ask_git(*ancestor)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ShipError(f"cannot tell if its PR merged ({exc})") from exc
    return None if code == 128 else code == 0
