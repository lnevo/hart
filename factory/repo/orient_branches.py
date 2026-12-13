"""Orient's pushed lane branches with no local worktree (wiki/projects/loose-ends.md, LE-16)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import NamedTuple, Protocol

from orient_overlap import BASE, ahead_counts

REMOTE = "refs/remotes/origin/agent/claude/"
FORMAT = "%(refname:lstrip=3) %(objectname) %(committerdate:unix)"  # why: lstrip=3 leaves agent/claude/<topic>
LIMIT = 10  # why: the section stays short; older branches are one "and N more" line
HEAD = "Lane branches with no worktree"
RULE = f"pushed, commits not on {BASE}"


class TreeLike(Protocol):
    branch: str | None
    ahead: int | None


class Branch(NamedTuple):
    name: str
    ahead: int
    last: datetime


def lone_branches(git_out: Callable[..., str], checked_out: Iterable[str | None]) -> list[Branch]:
    held = {b for b in checked_out if b}
    refs = []
    for line in git_out("for-each-ref", f"--format={FORMAT}", REMOTE).splitlines():
        name, sha, stamp = line.split()
        if name not in held:
            refs.append((name, sha, datetime.fromtimestamp(int(stamp))))
    ahead = ahead_counts(sorted({sha for _, sha, _ in refs}), git_out, BASE) if refs else {}
    found = [Branch(name, ahead[sha], last) for name, sha, last in refs if ahead.get(sha, 0) > 0]
    return sorted(found, key=lambda b: b.last, reverse=True)


def branch_lines(branches: list[Branch], prs: dict[str, int] | None, limit: int = LIMIT) -> list[str]:
    if not branches:
        return []
    out = [f"{HEAD} ({len(branches)}; {RULE}):"]
    for b in branches[:limit]:
        bits = [b.name, f"{b.ahead} ahead", f"last commit {b.last:%Y-%m-%d %H:%M}"]
        if prs is not None:  # why: None in --short and when gh failed, so no PR is claimed missing
            bits.append(f"PR #{prs[b.name]}" if b.name in prs else "no open PR")
        out.append("  " + ", ".join(bits))
    if len(branches) > limit:
        out.append(f"  and {len(branches) - limit} more, older: git branch -r --list 'origin/agent/claude/*'")
    return out


def lone_section(
    git_out: Callable[..., str], trees: list[TreeLike], prs: list[dict] | str | None, error: type[Exception]
) -> list[str]:
    if any(t.ahead is None for t in trees):  # why: with no origin/main nothing can be counted ahead
        return []
    try:
        found = lone_branches(git_out, [t.branch for t in trees])
    except (error, ValueError) as err:
        return [f"{HEAD}: not read ({err})"]
    by_branch = {p["headRefName"]: p["number"] for p in prs} if isinstance(prs, list) else None
    return branch_lines(found, by_branch)
