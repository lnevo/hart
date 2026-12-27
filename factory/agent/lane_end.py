#!/usr/bin/env hart-python
"""Lane F4 of wiki/projects/process-followups.md: make lane-end ends a lane that has no PR to merge."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo", "factory/status", root=hartlib.root.find_root(__file__))
import events  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402
import lane_truth  # noqa: E402
import lanes  # noqa: E402
import orient  # noqa: E402

LOOKBACK = timedelta(days=14)  # why: the span lanes.report reads
UNOWNED_PREFIX = "U-"
PR_FIELDS = "number,title,state,isDraft,body,mergedAt,headRefName,createdAt,updatedAt"
NOT_CHECKED = "the lane's open PRs were not checked, nothing written"


class LaneEndError(Exception):
    pass


def worktree_lanes(root: Path) -> set[str]:
    folder = main_checkout(root) / ".claude" / "worktrees"
    return {f"{UNOWNED_PREFIX}{p.name}" for p in folder.iterdir() if p.is_dir()} if folder.is_dir() else set()


def event_lanes(slug: str, evs: Iterable[dict[str, Any]]) -> set[str]:
    out = set()
    for ev in evs:
        project, lane = events.eta_lane(ev)
        if project == slug and events.plain_lane(lane):
            out.add(lane)
    return out


def page_lanes(text: str) -> set[str]:
    # why: lanes.page_lane_ids casefolds; the refusal names each lane as the page spells it (S1b, not S1B)
    out: set[str] = set()
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = bool(lanes.LANES_HEADING.match(line))
        elif inside and (m := lanes.LANE_ROW.match(line)):
            out.add(m.group(1))
    return out


def known_lanes(slug: str, evs: list[dict[str, Any]], root: Path) -> dict[str, str]:
    # why: casefolded id to the spelling shown; a page's Lanes table, or unowned's worktree folders, plus logged lanes (T1)
    if slug == events.UNOWNED:
        found = worktree_lanes(root) | event_lanes(slug, evs)
    else:
        found = page_lanes(lanes.page_text(slug, root)) | event_lanes(slug, evs)
    return {ln.casefold(): ln for ln in sorted(found)}


def starts(ev: dict[str, Any]) -> bool:
    kind, status = ev.get("kind"), str(ev.get("status") or "running")
    return (kind in ("lane", "worktree") and status not in lane_truth.ENDED) or (kind == "note" and bool(ev.get("eta")))


def already_ended(slug: str, lane: str, evs: Iterable[dict[str, Any]]) -> bool:
    # why: the lane's last start or end event decides; a note with a new ETA after an end reopens it
    ended = False
    for ev in evs:
        project, name = events.eta_lane(ev)
        if project != slug or name.casefold() != lane.casefold():
            continue
        if lane_truth.ends(ev):
            ended = True
        elif starts(ev):
            ended = False
    return ended


def open_prs() -> list[dict[str, Any]]:
    done = subprocess.run(
        orient.gh_list("open", 1000, PR_FIELDS), cwd=lanes.ROOT, capture_output=True, text=True, timeout=30
    )
    if done.returncode != 0:
        said = (done.stderr or "").strip().splitlines()
        raise LaneEndError(f"gh pr list failed: {said[-1] if said else f'exit {done.returncode}'}; {NOT_CHECKED}")
    prs = orient.pr_json(done.stdout)
    if isinstance(prs, str):
        raise LaneEndError(f"{prs}; {NOT_CHECKED}")
    return prs


def refuse_open_pr(slug: str, lane: str, prs: list[dict[str, Any]]) -> None:
    # why: lanes.apply_lane_event ignores an end for a lane with a PR, so the lane would stay listed (#2206 review)
    found = lanes.pr_lanes(prs).get(lanes.lane_key(slug, lane))
    if found is not None and found.state in ("open", "in review"):
        numbers = ", ".join(f"#{n}" for n in found.prs)
        raise LaneEndError(f"{slug} {lane} has an open PR ({numbers}); make land ends it, or close the PR first")


class Sources(NamedTuple):
    # why: tests give a page root, an events folder and a PR list; None reads this checkout, events.py's folder, gh
    root: Path | None = None
    folder: Path | None = None
    prs: list[dict[str, Any]] | None = None


def end_lane(project: str, lane: str, note: str = "", src: Sources = Sources()) -> str:
    root, folder, prs = src.root or lanes.ROOT, src.folder, src.prs
    if folder is None and os.environ.get("HART_EVENTS_DIR") == "off":
        raise LaneEndError("HART_EVENTS_DIR=off turns the event log off; nothing written")
    lane = lane.strip()
    if not lane or not events.plain_lane(lane):
        raise LaneEndError(f"LANE={lane!r} is not a lane id: one word such as P-L16, F4 or U-<folder>")
    try:
        slug = lanes.require_project(project, root, unowned=True)
    except lanes.LaneError as err:
        raise LaneEndError(str(err)) from err
    evs = list(events.read(date.today() - LOOKBACK, folder))
    known = known_lanes(slug, evs, root)
    if lane.casefold() not in known:
        where = "its worktrees and logged lanes" if slug == events.UNOWNED else f"wiki/projects/{slug}.md"
        names = ", ".join(sorted(known.values(), key=str.casefold)) or "none"
        raise LaneEndError(f"{slug} has no lane {lane}; the lanes it knows ({where}): {names}")
    lane = known[lane.casefold()]
    if already_ended(slug, lane, evs):
        return f"{slug} {lane} has already ended; nothing written"
    refuse_open_pr(slug, lane, open_prs() if prs is None else prs)
    text = f"lane ended with no PR: {note.strip()}" if note.strip() else "lane ended with no PR"
    events.append("lane", text, project=slug, lane=lane, status=lane_truth.DONE, folder=folder)
    return f"ended {slug} {lane}: its ETA leaves the status portal"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("project", help="the wiki/projects page, no .md, or unowned")
    ap.add_argument("lane", help="the lane id, as in F4; for unowned, U-<worktree folder> or a logged lane id")
    ap.add_argument("--note", default="", help="why the lane ended (shown with the event)")
    args = ap.parse_args(argv)
    try:
        print(end_lane(args.project, args.lane, args.note))
    except LaneEndError as err:
        print(f"lane-end: {err}", file=sys.stderr)
        return 2
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as err:
        print(f"lane-end: nothing written: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
