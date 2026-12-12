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
Run = Callable[..., Any]


@dataclass(frozen=True)
class Tree:
    folder: str
    branch: str
    started: str = ""  # why: when the folder was made; a harness worktree logs no make wt event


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


def parse_trees(porcelain: str, stamp: Callable[[str], str] = lambda _path: "") -> list[Tree]:
    out = []
    for block in porcelain.strip().split("\n\n")[1:]:  # why: the first entry is the main checkout
        fields = dict(line.split(" ", 1) for line in block.splitlines() if " " in line)
        if "prunable" in fields:  # why: its folder is gone (deleted by hand); git keeps the entry until a prune
            continue
        branch = fields.get("branch", "").removeprefix("refs/heads/")
        if branch:  # why: a detached worktree names no branch to match a PR or event against
            path = fields.get("worktree", "").rstrip("/")
            out.append(Tree(os.path.basename(path), branch, stamp(path)))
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
    return parse_trees(out, born)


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
    noted = {str(e.get("lane", "")).casefold() for e in evs if e.get("project") == ID}
    for pr in prs:
        branch, lane = str(pr.get("headRefName", "")), f"U-{pr.get('number')}"
        if not agent_branch(branch) or branch in branch_lane or branch in named:
            continue
        # why: a merged or closed one-off PR ends the lane its review notes started; others stay out of the list
        if (pr.get("state") == "OPEN" or lane.casefold() in noted) and lane_line(dict(pr)) is None:
            branch_lane[branch] = (ID, lane)
    live: dict[str, Tree] = {}  # why: by lane id, for finish() to fill the lanes no event or PR describes
    for t in trees or ():
        if not agent_branch(t.branch) or t.folder in named or t.branch in named:
            continue
        key = branch_lane.setdefault(t.branch, (ID, f"U-{t.folder}"))
        if key[0] == ID:
            live[key[1]] = t
    return live


def lane_what(ln: LaneLike, titles: Mapping[int, str]) -> str:
    title = next((titles[n] for n in reversed(ln.prs) if titles.get(n)), "")
    return ln.what or title or ln.text or ln.branch or ln.id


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
    shut = {int(pr["number"]) for pr in prs if "number" in pr and pr.get("state") == "CLOSED"}
    for ln in p.lanes:
        ln.what = lane_what(ln, titles)
        if ln.status == "queued" and ln.prs and set(ln.prs) <= shut:
            ln.status = "done"  # why: a one-off PR closed unmerged ends its lane; work.apply_lane_prs leaves it queued
        elif ln.status == "queued" and not ln.prs and not ln.branch and ln.eta_cleared:
            # why: a note-only lane whose ETA was cleared has nothing left to carry it (U-growth, #2009)
            ln.status = "done"


def settle(projects: list[Any], now: datetime) -> None:
    # why: decision 3: running while a lane is open; done with that episode's lanes until the local day ends
    # why: a day view (F7b of wiki/projects/process-followups.md): only lanes open now or ended today show
    p = next((x for x in projects if x.id == ID), None)
    if p is None:
        return
    lanes = [ln for ln in p.lanes if shown(ln, now)]
    if any(ln.status in OPEN for ln in lanes):
        p.status = "running"  # why: the next carrier reopens it (reconcile.py writes the project event too)
    elif closed_today(p, now) and (lanes := [ln for ln in episode_lanes(p) if shown(ln, now)]):
        p.status = "done"
    else:
        projects.remove(p)  # why: decision 3 of wiki/projects/housekeeping-rest.md: hidden after the day it closed
        return
    today = now.date()
    for ln in lanes:
        start = local_day(ln.started, now)
        ln.carried = start is not None and start < today
    p.lanes, p.timeline = lanes, day_timeline(p.timeline, lanes, now)
    p.started = min((ln.started for ln in lanes if ln.started), default="") or next(
        (str(e["at"]) for e in p.timeline), p.started
    )
    p.day = today.isoformat()
    p.title, p.page, p.goal = f"{TITLE} {p.day}", "", GOAL
    p.coordinator, p.claims, p.questions, p.waits = "", [], [], ""


def local_day(ts: str, now: datetime) -> date | None:
    # why: the Mac's local date, as closed_today; a lane's day is never the UTC date
    at = when(ts) if ts else None
    return at.astimezone(now.tzinfo).date() if at is not None else None


def shown(ln: LaneLike, now: datetime) -> bool:
    # why: an ended lane stays with its day: shown while its end (or, with none, its start) is today
    return ln.status in OPEN or now.date() in (local_day(ln.updated, now), local_day(ln.started, now))


def day_timeline(evs: list[dict[str, Any]], lanes: list[Any], now: datetime) -> list[dict[str, Any]]:
    ids = {ln.id.casefold() for ln in lanes}
    branches = {ln.branch for ln in lanes if ln.branch}
    prs = {n for ln in lanes for n in ln.prs}
    return [
        e
        for e in evs
        if local_day(str(e.get("at", "")), now) == now.date()
        or str(e.get("lane", "")).casefold() in ids
        or e.get("branch") in branches
        or e.get("pr") in prs
    ]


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
    pages: Mapping[str, str],
    pr_branch: Mapping[int, str],
    branch_lane: Mapping[str, tuple[str, str]],
) -> tuple[str, str] | None:
    # why: rule 5 of F7b: a PR body Lane line naming a known page beats a stored project=unowned event
    if ev.get("project") != ID:
        return None
    lane = str(ev.get("lane", ""))
    number = lane[2:] if lane.upper().startswith("U-") else ""
    if by_branch is None and number.isdigit():  # why: a review note names its lane U-<pr>, and no branch
        by_branch = branch_lane.get(pr_branch.get(int(number), ""))
    return by_branch if by_branch is not None and by_branch[0] in pages else None


def when(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts).astimezone()  # why: aware, so times with and without an offset compare
    except (TypeError, ValueError):
        return None


def closed_today(p: Any, now: datetime) -> bool:
    # why: reconcile.py writes "project unowned status=done" when the last lane loses its carrier
    ended = when(p.ended) if p.status == "done" else None
    return ended is not None and ended.astimezone(now.tzinfo).date() == now.date()


def episode_lanes(p: Any) -> list[Any]:
    # why: the lanes since the project last opened, the episode that closed; earlier ones are history
    opened = [
        at for e in p.timeline if e.get("kind") == "project" and e.get("status") == "running" if (at := when(e["at"]))
    ]
    start = max(opened, default=None)
    return [ln for ln in p.lanes if start is None or ((at := when(ln.updated)) is not None and at >= start)]
