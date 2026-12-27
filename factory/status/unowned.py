from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

import events

ID = events.UNOWNED
# why: the sweep's rule (factory/agent/worktrees.py): only agent/* is agent work; harness worktrees add their own two
AGENT_BRANCHES = ("agent/", "worktree-agent-", "worktree-wf_")
OPEN = ("queued", "running", "remote", "review", "ci", "blocked")


def agent_branch(branch: str) -> bool:
    return branch.startswith(AGENT_BRANCHES)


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
        ours = pr.get("state") == "OPEN" and not pr.get("isCrossRepository")  # why: a fork's PR puts no project here
        named = lane_of(dict(pr)) if ours else None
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
