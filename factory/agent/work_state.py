"""Lane states from the event log, for reconcile.py and the tests of the writers (wiki/projects/rerail.md, W3b step 4 removes it)."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(
    "factory/agent", "factory/repo", "factory/status", root=hartlib.root.find_root(__file__)
)  # why: build copy
import events  # noqa: E402
import lane_truth  # noqa: E402
from proposed import listed_lane, pr_lane  # noqa: E402

RECENT = timedelta(days=1)
ENDED = lane_truth.ENDED


State = Literal["running", "blocked", "open", "in review", "merged"]


@dataclass
class Lane:
    project: str
    id: str
    state: State = "running"
    prs: list[int] = field(default_factory=list)
    merged_at: str = ""
    eta: str = ""


def foreign(owner: tuple[str, str] | None, key: tuple[str, str], number: int) -> bool:
    # why: "W3 merged #2098" on W4's note names another lane's PR, which ends W3, not W4 (HK-L7). A PR counts as
    # another lane's only when it carries a distinct lane: not U-<pr> of unowned for an unowned lane (the per-PR row
    # of a PR with no Lane line, which review lanes such as T3 review) and not a parent whose id prefixes the lane's
    # (U-audit-S1 for its review lane U-audit-S1-2)
    if owner is None or owner == key:
        return False
    if owner == lane_key(events.UNOWNED, f"U-{number}"):
        return key[0] != events.UNOWNED
    return not (owner[0] == key[0] and key[1].startswith(f"{owner[1]}-"))


def event_links(
    evs: Iterable[dict[str, Any]], owners: dict[int, tuple[str, str]] | None = None
) -> list[tuple[tuple[str, str], int | None]]:
    # why: a review lane's notes (T3, U-audit-S1-2) name no PR the list ties to them; a lane event with a pr, a
    # "merged #N" note or a merge's lane_open ties the lane to that PR; None marks a lane_open of "unknown"
    out: list[tuple[tuple[str, str], int | None]] = []
    owners = owners or {}
    for ev in evs:
        slug, lane = events.eta_lane(ev)
        if not (slug and lane):
            continue
        key = lane_key(slug, lane)
        numbers: set[int | None] = {ev["pr"]} if isinstance(ev.get("pr"), int) else set()
        if ev.get("kind") == "note":
            named = {int(n) for n in lane_truth.MERGED_NOTE.findall(str(ev.get("text") or ""))}
            numbers |= {n for n in named if not foreign(owners.get(n), key, n)}
        if ev.get("kind") == "merge" and (still := str(ev.get("lane_open") or "")):
            numbers |= {int(n) for n in re.findall(r"#(\d+)", still)} or {None}
        out += [(key, n) for n in numbers]
    return out


def merge_events(evs: Iterable[dict[str, Any]]) -> tuple[dict[int, datetime], dict[int, tuple[str, str]]]:
    landed: dict[int, datetime] = {}  # why: a PR the saved list holds as open may have merged since
    owners: dict[int, tuple[str, str]] = {}  # why: the lane each PR carries, from its Lane line or its merge
    for ev in evs:
        if ev.get("kind") != "merge" or not isinstance(ev.get("pr"), int):
            continue
        slug, lane = events.eta_lane(ev)
        if slug and lane:
            owners[ev["pr"]] = lane_key(slug, lane)
        if (at := event_at(ev)) is not None:
            landed[ev["pr"]] = max(at, landed.get(ev["pr"], at))
    return landed, owners


def merged_lanes(prs: Iterable[dict[str, Any]], evs: Iterable[dict[str, Any]]) -> dict[tuple[str, str], datetime]:
    evs = list(evs)
    landed, owners = merge_events(evs)
    opened: set[tuple[str, str]] = set()
    out: dict[tuple[str, str], datetime] = {}
    when: dict[int, datetime | None] = {}  # why: each listed PR's merge time, None while open
    for pr in prs:
        try:
            key, number, state = lane_key(*pr["lane"]), pr["number"], pr["state"]
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        at = landed.get(number) if isinstance(number, int) else None
        if at is None and state == "MERGED" and (merged := gh_time(str(pr.get("merged_at")))) is not None:
            at = merged.astimezone()
        if isinstance(number, int):
            when[number] = at
            owners[number] = key
        if at is None:
            opened.add(key)
        else:
            out[key] = max(at, out.get(key, at))
    for key, number in event_links(evs, owners):
        # why: a PR neither merged today nor in the list counts as open, so an unknown PR keeps the ETA
        if (at := landed.get(number, when.get(number)) if number is not None else None) is None:
            opened.add(key)
        else:
            out[key] = max(at, out.get(key, at))
    return {k: at for k, at in out.items() if k not in opened}


def pr_lanes(prs: list[dict[str, Any]]) -> dict[tuple[str, str], Lane]:
    lanes: dict[tuple[str, str], Lane] = {}  # why: keyed by lane_key, so P-L28 and p-l28 are one lane
    for pr in sorted(prs, key=lambda p: p["number"]):
        named = listed_lane(pr)
        if not named:
            continue
        ln = lanes.setdefault(lane_key(*named), Lane(*named))
        ln.prs.append(pr["number"])
        if pr["state"] == "OPEN":
            ln.state = "open" if pr.get("isDraft") else "in review"
        elif ln.state not in ("open", "in review"):
            ln.state, ln.merged_at = "merged", str(pr.get("mergedAt") or "")
    return lanes


def event_key(ev: dict[str, Any], branches: dict[str, tuple[str, str]]) -> tuple[str, str] | None:
    lane = str(ev.get("lane") or "")
    named = (str(ev.get("project") or ""), lane if events.plain_lane(lane) else "")  # why: an old "S1b 2" is no lane
    branch = str(ev.get("branch") or "")
    kind = ev.get("kind")
    if all(named):
        key = lane_key(*named)
        if kind == "worktree" and branch:
            branches[branch] = key
        return key
    if kind in ("worktree", "lane") and branch in branches:
        return branches[branch]
    return None


def apply_lane_event(lanes: dict[tuple[str, str], Lane], key: tuple[str, str], ev: dict[str, Any]) -> None:
    named = (str(ev.get("project") or ""), str(ev.get("lane") or ""))
    status = str(ev.get("status") or "running")
    known = lanes.get(key)
    if known is not None and known.prs:
        return
    if status in ENDED:
        lanes.pop(key, None)
    elif status in ("running", "blocked") and all(named) and events.plain_lane(named[1]):
        lanes.setdefault(key, Lane(*named)).state = "blocked" if status == "blocked" else "running"


@dataclass
class LaneWalk:
    prs: list[dict[str, Any]]
    lanes: dict[tuple[str, str], Lane]
    etas: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)  # why: the ETA and its note's time
    branches: dict[str, tuple[str, str]] = field(default_factory=dict)  # why: the sweep logs a removal by branch only
    ended: set[tuple[str, str]] = field(default_factory=set)
    logged: dict[tuple[str, str], set[int]] = field(default_factory=dict)  # why: a lane's PR numbers

    def take(self, key: tuple[str, str], ev: dict[str, Any]) -> None:
        kind = ev.get("kind")
        if kind == "note" and ev.get("eta"):
            self.etas[key] = (str(ev["eta"]), str(ev["at"]))  # why: a note may come before the lane's first event
            # why: a lane workflow agent's harness worktree logs no make wt event; its build note starts the lane
            if key not in self.lanes and key not in self.ended and events.note_starts_lane(ev):
                self.lanes[key] = Lane(str(ev["project"]), str(ev["lane"]))
        if lane_truth.clears_eta(ev):
            self.etas.pop(key, None)
        if kind in ("worktree", "lane"):
            apply_lane_event(self.lanes, key, ev)
            if str(ev.get("status") or "") in ENDED:
                self.ended.add(key)
        self.logged.setdefault(key, set()).update([ev["pr"]] if isinstance(ev.get("pr"), int) else [])
        self.end(key, ev)

    def end(self, key: tuple[str, str], ev: dict[str, Any]) -> None:
        kind = ev.get("kind")
        own = lane_truth.gh_own(self.prs, key, self.branches, self.logged[key], pr_lane) if kind == "note" else None
        if kind in ("merge", "note") and lane_truth.ends(ev, own) and not (key in self.lanes and self.lanes[key].prs):
            # why: land.py's merge event or a note naming the lane's own merged PR ends a lane the PR list does not show
            self.lanes.pop(key, None)
            self.ended.add(key)


def lane_states(
    prs: list[dict[str, Any]], evs: list[dict[str, Any]], now: datetime | None = None
) -> dict[str, list[Lane]]:
    now = now or events.now()
    walk = LaneWalk(prs, pr_lanes(prs))
    timed = [(at, ev) for ev in evs if (at := event_at(ev)) is not None and now - at <= RECENT]
    for _, ev in sorted(timed, key=lambda t: t[0]):
        if (key := event_key(ev, walk.branches)) is not None:
            walk.take(key, ev)
    # why: a lane only a build note started ends by reconcile.py's lane event (lane_truth.judge), not at its ETA
    for key, (eta, _) in walk.etas.items():
        if key in walk.lanes:
            walk.lanes[key].eta = eta
    out: dict[str, list[Lane]] = {}
    for ln in walk.lanes.values():
        out.setdefault(ln.project, []).append(ln)
    return out


def lane_key(project: str, lane: str) -> tuple[str, str]:
    return project, lane.casefold()


def event_at(ev: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(ev.get("at"))).astimezone()
    except ValueError:
        return None


def gh_time(iso: str) -> datetime | None:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
