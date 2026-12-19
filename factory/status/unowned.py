from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

import events

ID = events.UNOWNED
TITLE = "Unowned"
GOAL = (
    "Agent work no project page takes: one-off requests, audits, reviews and fixes. "
    "Shown while any of it is open; review one with the lane workflow (lane U-<pr>)."
)
# why: the sweep's rule (factory/agent/worktrees.py): only agent/* is agent work; harness worktrees add their own two
AGENT_BRANCHES = ("agent/", "worktree-agent-", "worktree-wf_")
OPEN = ("queued", "running", "remote", "review", "ci", "blocked")
STALE_DAYS = 2  # why: an open lane with no sign of life for this long no longer keeps its wave open (waves.lane_span)
Run = Callable[..., Any]


@dataclass(frozen=True)
class Tree:
    folder: str
    branch: str
    started: str = ""  # why: when the folder was made; a harness worktree logs no make wt event
    active: str = ""  # why: the newest commit time on its branch; a worktree still being committed to is alive


class LaneLike(Protocol):
    id: str
    status: str
    what: str
    text: str
    branch: str
    prs: list[int]
    eta_cleared: bool
    started: str
    updated: str
    carried: bool


class ProjectLike(Protocol):
    id: str
    title: str
    status: str
    page: str
    goal: str
    coordinator: str
    claims: list[str]
    questions: list[str]
    waits: str
    lanes: Any
    started: str
    ended: str
    day: str
    timeline: list[dict[str, Any]]


def agent_branch(branch: str) -> bool:
    return branch.startswith(AGENT_BRANCHES)


def born(path: str) -> str:
    try:
        st = os.stat(path)
    except OSError:
        return ""
    at = getattr(st, "st_birthtime", st.st_ctime)  # why: macOS keeps the creation time; elsewhere the inode change
    return datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds")


def newest_commit(path: str, run: Run = subprocess.run) -> str:
    try:
        out = run(["git", "-C", path, "log", "-1", "--format=%cI"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.strip()


def parse_trees(
    porcelain: str, stamp: Callable[[str], str] = lambda _path: "", active: Callable[[str], str] = lambda _path: ""
) -> list[Tree]:
    out = []
    for block in porcelain.strip().split("\n\n")[1:]:  # why: the first entry is the main checkout
        fields = dict(line.split(" ", 1) for line in block.splitlines() if " " in line)
        if "prunable" in fields:  # why: its folder is gone (deleted by hand); git keeps the entry until a prune
            continue
        branch = fields.get("branch", "").removeprefix("refs/heads/")
        if branch:  # why: a detached worktree names no branch to match a PR or event against
            path = fields.get("worktree", "").rstrip("/")
            out.append(Tree(os.path.basename(path), branch, stamp(path), active(path)))
    return out


def live_trees(repo: Path, run: Run = subprocess.run) -> list[Tree] | None:
    try:
        out = run(
            ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_trees(out, born, newest_commit)


def named_places(evs: Iterable[Mapping[str, Any]]) -> set[str]:
    # why: a lane workflow agent's build note names its project and its harness worktree folder, but no branch
    return {str(e[k]) for e in evs if e.get("project") for k in ("branch", "worktree") if e.get(k)}


def claim(
    branch_lane: dict[str, tuple[str, str]],
    prs: Iterable[Mapping[str, Any]],
    evs: Iterable[Mapping[str, Any]],
    trees: Iterable[Tree] | None,
    lane_line: Callable[[dict[str, Any]], tuple[str, str] | None],
) -> dict[str, Tree]:
    evs = list(evs)
    named = named_places(evs)
    for pr in prs:
        branch, lane = str(pr.get("headRefName", "")), f"U-{pr.get('number')}"
        if not agent_branch(branch) or branch in branch_lane or branch in named:
            continue
        # why: F31: a merged or closed one-off PR stays a lane, so its closed wave keeps it; any PR's Lane line counts
        if lane_line({**pr, "state": "OPEN"}) is None:
            branch_lane[branch] = (ID, lane)
    live: dict[str, Tree] = {}  # why: by lane id, for finish() to fill the lanes no event or PR describes
    for t in trees or ():
        if not agent_branch(t.branch) or t.folder in named or t.branch in named:
            continue
        key = branch_lane.setdefault(t.branch, (ID, f"U-{t.folder}"))
        if key[0] == ID:
            live[key[1]] = t
    return live


def split_moved(
    live: Mapping[str, Tree], branch_lane: Mapping[str, tuple[str, str]]
) -> tuple[dict[str, Tree], dict[tuple[str, str], Tree]]:
    # why: owners.assign moves a worktree's branch to a project after claim(); split live into the still-unowned
    # lanes and the moved ones, keyed by (project, lane)
    stay: dict[str, Tree] = {}
    moved: dict[tuple[str, str], Tree] = {}
    for lid, t in live.items():
        key = branch_lane.get(t.branch, (ID, lid))
        if key[0] == ID:
            stay[lid] = t
        else:
            moved[key] = t
    return stay, moved


def fill_moved(projects: Iterable[Any], moved: Mapping[tuple[str, str], Tree]) -> None:
    # why: a moved worktree lane keeps its branch and runs, as finish() does for an unowned one
    for (pid, lid), tree in moved.items():
        ln = next((x for p in projects if p.id == pid for x in p.lanes if x.id == lid), None)
        if ln is None:
            continue
        if ln.status == "queued":
            ln.status = "running"
        ln.branch = ln.branch or tree.branch
        ln.started = ln.started or tree.started
        ln.text = ln.text or f"worktree {tree.folder}, no PR yet"


def lane_what(ln: LaneLike, titles: Mapping[int, str]) -> str:
    title = next((titles[n] for n in reversed(ln.prs) if titles.get(n)), "")
    return ln.what or title or ln.text or ln.branch or ln.id


def one_word(ln: LaneLike, merged: set[int], open_prs: set[int], alive: Mapping[str, str] | None = None) -> str:
    # why: one word for a merged PR's lane; a sweep's "removed <worktree>" note said done; a live worktree still works
    done = (
        ln.status == "done" and set(ln.prs) & merged and not set(ln.prs) & open_prs and ln.branch not in (alive or {})
    )
    return "merged" if done else ln.status


def open_updated(prs: Iterable[Mapping[str, Any]]) -> dict[int, str]:
    # why: an open PR is alive while GitHub shows activity on it (waves.lane_span)
    return {
        int(pr["number"]): str(pr.get("updatedAt") or "") for pr in prs if "number" in pr and pr.get("state") == "OPEN"
    }


def finish(
    projects: list[Any],
    live: Mapping[str, Tree],
    prs: Iterable[Mapping[str, Any]],
    new_project: Callable[..., ProjectLike],
    new_lane: Callable[..., LaneLike],
) -> None:
    p = next((x for x in projects if x.id == ID), None)
    if p is None and live:
        p = new_project(ID, TITLE, "running", "")
        projects.append(p)
    if p is None:
        return
    for lid, tree in live.items():
        ln = next((x for x in p.lanes if x.id == lid), None)
        if ln is None:
            ln = new_lane(lid, status="running")
            p.lanes.append(ln)
        if ln.status == "queued":  # why: a live worktree with no open or merged PR is work under way
            ln.status = "running"
        ln.branch = ln.branch or tree.branch
        ln.started = ln.started or tree.started
        ln.text = ln.text or f"worktree {tree.folder}, no PR yet"
    prs = list(prs)
    titles = {int(pr["number"]): str(pr.get("title", "")) for pr in prs if "number" in pr}
    shut = {
        int(pr["number"]): str(pr.get("closedAt") or "") for pr in prs if "number" in pr and pr.get("state") == "CLOSED"
    }
    for ln in p.lanes:
        ln.what = lane_what(ln, titles)
        if ln.prs and set(ln.prs) <= shut.keys():
            ln.updated = latest([ln.updated, *(shut[n] for n in ln.prs)])  # why: its wave ends when it closed
            # why: a PR closed unmerged ends its lane unless a live worktree still works on it (#1630, F31)
            if ln.status in OPEN and ln.id not in live:
                ln.status = "done"
        elif ln.status == "queued" and not ln.prs and not ln.branch and ln.eta_cleared:
            # why: a note-only lane whose ETA was cleared has nothing left to carry it (U-growth, #2009)
            ln.status = "done"


def life(projects: Iterable[Any], prs: Iterable[Mapping[str, Any]], trees: Iterable[Tree]) -> None:
    # why: F31: a lane with recent commits on its worktree branch or an open PR updated on GitHub is not stale
    p = next((x for x in projects if x.id == ID), None)
    if p is None:
        return
    prs = list(prs)
    alive = {t.branch: t.active for t in trees}  # why: every worktree with a branch, named by an event or not
    seen = open_updated(prs)
    merged = {int(pr["number"]) for pr in prs if "number" in pr and pr.get("state") == "MERGED"}
    open_prs = set(seen)
    for ln in p.lanes:
        ln.status = one_word(ln, merged, open_prs, alive)
        ln.updated = latest([ln.updated, alive.get(ln.branch, ""), *(seen[n] for n in ln.prs if n in seen)])


def local_day(ts: str, now: datetime) -> date | None:
    # why: the Mac's local date; a lane's day is never the UTC date
    at = when(ts) if ts else None
    return at.astimezone(now.tzinfo).date() if at is not None else None


def name_lane(
    branch_lane: dict[str, tuple[str, str]], branch: str, named: tuple[str, str], pages: Mapping[str, str]
) -> None:
    # why: rule 5 of F7b: a body edited to a page lane leaves Unowned; any other stored lane stays
    if named[0] in pages and branch_lane.get(branch, ("", ""))[0] == ID:
        branch_lane[branch] = named
    branch_lane.setdefault(branch, named)


def pr_pages(
    prs: Iterable[Mapping[str, Any]],
    known: Mapping[str, str],
    lane_of: Callable[[dict[str, Any]], tuple[str, str] | None],
    read: Callable[[str, str], str],
) -> dict[str, str]:
    # why: lane F13: an open PR's Lane line naming a page only that PR adds files its lanes there, not under Unowned
    out: dict[str, str] = {}
    for pr in prs:
        named = lane_of(dict(pr)) if pr.get("state") == "OPEN" else None
        slug = named[0] if named else ""
        if not slug or slug == ID or slug in known or slug in out:
            continue
        if text := read(f"wiki/projects/{slug}.md", str(pr.get("headRefOid") or "")):
            out[slug] = text
    return out


def moved(
    ev: Mapping[str, Any],
    by_branch: tuple[str, str] | None,
    pr_branch: Mapping[int, str],
    branch_lane: Mapping[str, tuple[str, str]],
    homes: Mapping[str, tuple[str, str]] | None = None,
) -> tuple[str, str] | None:
    # why: rule 5 of F7b: a PR body Lane line naming a known page beats a stored project=unowned event
    if ev.get("project") != ID:
        return None
    lane = str(ev.get("lane", ""))
    number = lane[2:] if lane.upper().startswith("U-") else ""
    if by_branch is None and number.isdigit():  # why: a review note names its lane U-<pr>, and no branch
        by_branch = branch_lane.get(pr_branch.get(int(number), ""))
    if by_branch is None and homes:  # why: a one-off given an owner at build time (owners.py) keeps its notes
        by_branch = homes.get(lane)
    return by_branch if by_branch is not None and by_branch[0] != ID else None


def when(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts).astimezone()  # why: aware, so times with and without an offset compare
    except (TypeError, ValueError):
        return None


def latest(times: Iterable[str]) -> str:
    found = [at for ts in times if ts and (at := when(ts)) is not None]
    return max(found).isoformat(timespec="seconds") if found else ""


def label_proposed(projects: Iterable[Any], labels: Mapping[int, str]) -> None:
    # why: D1214-d939: an Unowned lane shows its proposed topic, "proposed: <topic>" or "stale proposed: <topic>"
    for p in projects:
        if p.id != ID and getattr(p, "wave", "") != ID:
            continue
        for ln in p.lanes:
            label = next((labels[n] for n in reversed(ln.prs) if n in labels), "")
            if label and not ln.what.startswith(label):
                ln.what = f"{label} · {ln.what}" if ln.what else label
