"""Lane HK-L4 of wiki/projects/housekeeping-rest.md: a lane row plus ground truth gives its state; the map desc says how."""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

FRESH = timedelta(hours=1)
ETA_GRACE = timedelta(minutes=30)
OPEN, MERGED, DONE = "open", "merged", "done"
ENDED = (DONE, MERGED, "failed")
MERGED_NOTE = re.compile(r"merged #(\d+)", re.I)  # why: a hand note "merged #N" may end its lane (note_ends)


def note_ends(ev: Mapping[str, Any], own: Iterable[Pr] | None) -> bool:
    # why: "part 1 merged #1910" or a note naming another lane's PR ended lanes still at work (HK-L7)
    if own is None:
        return False  # why: GitHub not read: a note alone closes nothing
    own = tuple(own)
    named = {int(n) for n in MERGED_NOTE.findall(str(ev.get("text") or ""))}
    merged = any(pr.number in named and pr.state == "MERGED" for pr in own)
    return merged and not any(pr.state == "OPEN" for pr in own)


def gh_own(
    prs: Iterable[Mapping[str, Any]],
    key: tuple[str, str],
    branches: Mapping[str, tuple[str, str]],
    numbers: Collection[int],
    lane_of: Callable[[Mapping[str, Any]], tuple[str, str] | None],
) -> list[Pr]:
    # why: lanes.py and work.py hold gh pr list rows; a lane's own PRs are on its branches, logged for it or name it
    out = []
    for pr in prs:
        named = lane_of(pr) if pr.get("state") in ("OPEN", "MERGED") else None
        branch = str(pr.get("headRefName") or "")
        on = [k for k in (named, branches.get(branch)) if k is not None and same_lane(k, key)]
        if on or pr["number"] in numbers:
            out.append(Pr(pr["number"], str(pr.get("state") or ""), branch, named))
    return out


def ends(ev: Mapping[str, Any], own: Iterable[Pr] | None = None) -> bool:
    # why: the one end rule reconcile.py, lanes.py and work.py read, so the portal and orient agree with the reconciler
    kind, status = ev.get("kind"), str(ev.get("status") or "")
    return (
        (kind in ("lane", "worktree") and status in ENDED)
        or (kind == "merge" and not ev.get("lane_open"))
        or (kind == "note" and note_ends(ev, own))
    )


def clears_eta(ev: Mapping[str, Any]) -> bool:
    # why: reconcile.py writes a note with eta_cleared once an ETA is ETA_GRACE past and its session is gone
    return ev.get("kind") == "note" and bool(ev.get("eta_cleared")) and not ev.get("eta")


@dataclass(frozen=True)
class Row:
    project: str
    lane: str
    branches: tuple[str, ...] = ()
    worktree: str = ""
    prs: tuple[int, ...] = ()
    eta: str = ""
    eta_at: datetime | None = None
    last: datetime | None = None
    blocked: str = ""


@dataclass(frozen=True)
class Pr:
    number: int
    state: str
    branch: str = ""
    lane: tuple[str, str] | None = None


@dataclass(frozen=True)
class Tree:
    folder: str
    branch: str
    ahead: int | None = None
    dirty: bool = False
    locked: bool = False
    busy: bool = False
    session: bool = False
    born: datetime | None = None

    @property
    def live(self) -> bool:
        return self.locked or self.busy or self.session


@dataclass(frozen=True)
class Truth:
    now: datetime
    github: bool
    prs: tuple[Pr, ...] = ()
    tree: Tree | None = None


@dataclass(frozen=True)
class Verdict:
    state: str
    reason: str
    clear_eta: bool = False
    pr: int | None = None

    @property
    def closes(self) -> bool:
        return self.state != OPEN


def same_lane(a: tuple[str, str], b: tuple[str, str]) -> bool:
    return a[0] == b[0] and a[1].casefold() == b[1].casefold()


def row_prs(row: Row, prs: Iterable[Pr]) -> tuple[Pr, ...]:
    # why: by branch and number first; lane ids with hyphens were cut short before #2018 (U-growth, #2009)
    return tuple(
        pr
        for pr in prs
        if (pr.branch and pr.branch in row.branches)
        or pr.number in row.prs
        or (pr.lane is not None and same_lane(pr.lane, (row.project, row.lane)))
    )


def row_tree(row: Row, trees: Iterable[Tree]) -> Tree | None:
    return next((t for t in trees if (row.worktree and t.folder == row.worktree) or t.branch in row.branches), None)


def names_place(row: Row) -> bool:
    return bool(row.worktree or row.branches)


def hours(span: timedelta) -> str:
    return f"{span.total_seconds() / 3600:g} h"


def tree_carrier(tree: Tree, now: datetime) -> str:
    if tree.locked:
        return f"worktree {tree.folder} holds a live lock"
    if tree.busy:
        return f"a live process runs in worktree {tree.folder}"
    if tree.session:
        return f"a live session works in worktree {tree.folder}"
    if tree.dirty:
        return f"worktree {tree.folder} has uncommitted changes"
    if tree.ahead is None:
        return f"commits ahead of main in worktree {tree.folder} not read"
    if tree.ahead > 0:
        return f"worktree {tree.folder} is {tree.ahead} commit(s) ahead of main"
    if tree.born is None or now - tree.born < FRESH:
        return f"worktree {tree.folder} is under {hours(FRESH)} old"
    return ""


def merged_carrier(tree: Tree, merged_branches: Iterable[str], now: datetime) -> str:
    # why: a squash merge leaves the merged branch ahead of main; only a live or dirty tree there carries the lane
    if tree.branch and tree.branch in merged_branches:
        return tree_carrier(tree, now) if tree.live or tree.dirty else ""
    return tree_carrier(tree, now)


def place_verdict(row: Row, truth: Truth) -> Verdict:
    # why: a blocked lane waits on someone else; no PR or worktree is owed while it waits
    if row.blocked:
        return Verdict(OPEN, f"lane blocked: {row.blocked}")
    closed = [pr.number for pr in truth.prs if pr.state == "CLOSED"]
    if truth.tree is not None:
        why = tree_carrier(truth.tree, truth.now)
        if why:
            return Verdict(OPEN, why)
        gone = f"PR #{closed[-1]} closed unmerged" if closed else "no PR"
        return Verdict(DONE, f"{gone}; worktree {truth.tree.folder} clean, nothing ahead of main, no live session")
    if closed:
        return Verdict(DONE, f"PR #{closed[-1]} closed unmerged, no worktree", pr=closed[-1])
    # why: a row that names no worktree or branch (a coordinator's lane event) has no session to look at
    if not names_place(row) and row.eta_at is not None and row.eta_at > truth.now:
        return Verdict(OPEN, f"ETA {row.eta} ahead")
    if row.last is not None and truth.now - row.last < FRESH:
        return Verdict(OPEN, f"last event under {hours(FRESH)} ago")
    if names_place(row):
        return Verdict(DONE, "no PR, the worktree is gone")
    return Verdict(DONE, "no PR, worktree or ETA ahead")


def session_gone(row: Row, tree: Tree | None) -> bool:
    if tree is not None:
        return not tree.live
    return names_place(row)


def judge(row: Row, truth: Truth) -> Verdict:
    if not truth.github:
        return Verdict(OPEN, "GitHub not read: nothing closes")
    opened = [pr.number for pr in truth.prs if pr.state == "OPEN"]
    merged = [pr.number for pr in truth.prs if pr.state == "MERGED"]
    if opened:
        verdict = Verdict(OPEN, f"PR #{opened[-1]} open", pr=opened[-1])
    elif merged:
        branches = [pr.branch for pr in truth.prs if pr.state == "MERGED"]
        why = merged_carrier(truth.tree, branches, truth.now) if truth.tree is not None else ""
        if not why:
            return Verdict(MERGED, f"PR #{merged[-1]} merged", pr=merged[-1])
        verdict = Verdict(OPEN, f"PR #{merged[-1]} merged but {why}")
    else:
        verdict = place_verdict(row, truth)
    if verdict.closes:
        return verdict
    late = row.eta_at is not None and truth.now - row.eta_at > ETA_GRACE
    if late and session_gone(row, truth.tree):
        return Verdict(OPEN, verdict.reason, clear_eta=True, pr=verdict.pr)
    return verdict
