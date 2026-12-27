#!/usr/bin/env hart-python
"""Lane status from the job records, and the lead hand-off (wiki/projects/process-reset.md, P-L28, P-L42)."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NamedTuple

import project_pages  # why: first, since it puts hartlib, factory/repo and factory/status on sys.path (a build copy too)
import events
import github_prs
import job_lanes
from lead_takeover import Takeover, set_coordinator_line, takeover  # noqa: F401
import project_idle
from project_pages import PROJECTS, ROOT, Coordinator, LaneError, coordinator  # noqa: F401
from project_pages import coordinator_events, lead_running, page_lane_ids, require_project  # noqa: F401
import proposed
import session_registry
import tab_title
from session_registry import running_sessions, session_of
from work_model import DAYS, Lane

RECENT = timedelta(days=1)
ENDED = ("done", "merged", "failed")
NO_ETA = ("open", "running")


class Snapshot(NamedTuple):
    pages: dict[str, str]
    prs: list[dict[str, Any]] | None
    evs: list[dict[str, Any]]
    running: dict[str, int] | None
    now: datetime | None = None
    jobs: job_lanes.Jobs = job_lanes.Jobs([])


def own_name(folder: Path | None = None) -> str:
    try:
        return session_registry.own_name(folder)
    except session_registry.RegistryError as err:
        raise LaneError(str(err)) from err


def lead_name(given: str, slug: str, folder: Path | None = None) -> str:
    # why: the desk addresses a lead by the name on the Lead line, so NAME must be this session's when it is known
    given = given.strip()
    try:
        own = own_name(folder)
    except LaneError:
        if given:
            return given
        raise
    if given and given != own:
        raise LaneError(
            f"NAME={given} is not this session's name, {own}; the Lead line must hold the name the desk addresses: "
            f"run make takeover PROJECT={slug} without NAME"
        )
    return own


def lead_title(slug: str, name: str) -> str:
    # why: the Lead line holds the tab title the owner reads (D1214-7363); a named session keeps its name, numbered if held
    pid = os.environ.get("CLAUDE_PID", "")
    title = tab_title.clean(name) or f"{slug} lead"  # why: "<slug> lead" only for a session with no name
    return tab_title.free_title(title, int(pid), tab_title.live_records()) if pid.isdigit() else title


def retitle(title: str) -> list[str]:
    try:
        tab_title.claim(title)
    except (tab_title.TitleTaken, OSError) as err:
        return [f"  tab title record not written: {err}"]
    tab_title.set_title(title)  # why: the tab is for the owner, who should never have to rename it
    return []


def lane_word(ln: Lane) -> str:
    # why: an ended lane's last ETA reads as a stuck lane (D1214-a67b); only a lane still open shows one
    told = [f"ETA {ln.eta}" if ln.eta else "", ln.blocker] if ln.status not in ENDED else []
    more = "; ".join(t for t in told if t)
    return f"{ln.id} {ln.status}" + (f" #{ln.prs[-1]}" if ln.prs else "") + (f" ({more})" if more else "")


def status_lines(snap: Snapshot, limit: int | None = None) -> list[str]:
    pages, prs, evs, running, now, jobs = snap
    now = now or events.now()
    states = job_lanes.by_page(jobs, prs or [], pages, now)
    out = ["Lanes: GitHub not read; the job records as last written"] if prs is None else []
    warnings: list[str] = []
    for slug, text in sorted(pages.items()):
        lanes = states.get(slug, [])
        today = [ln for ln in lanes if ln.status == "merged" and _recent(ln.updated, now)]
        shown = [ln for ln in lanes if ln.status != "merged"] + ([] if limit is not None else today)
        words = [lane_word(ln) for ln in shown] + ([f"{len(today)} merged in the last day"] if limit and today else [])
        if words:
            out.append(f"  {slug}: " + "; ".join(words))
        live = [ln for ln in lanes if ln.status != "merged"]
        coord = coordinator(slug, text, evs)
        fix = f"make takeover PROJECT={slug}"
        held = project_idle.kind(text) != "active"  # why: takeover takes active pages only
        if live and coord is None and not held:
            warnings.append(f"  warning: {slug} has {len(live)} open lane(s) and no Lead line; {fix}")
        elif live and coord is not None and not held and running is not None and not lead_running(coord, running):
            warnings.append(f"  warning: {slug}'s lead {coord.name} is no longer running; {fix}")
        unstarted = page_lane_ids(text) - {ln.id.casefold() for ln in lanes}
        merged = len(lanes) if prs is not None and lanes and not live and not unstarted else 0
        warnings += project_idle.close_lines(slug, text, merged, last_activity(slug, lanes, evs), now)
        for ln in lanes:
            if ln.status in NO_ETA and not held and not ln.eta:
                warnings.append(
                    f"  warning: {slug} {ln.id} is {ln.status} with no ETA; in its worktree, "
                    f'make job-start PROJECT={slug} LANE={ln.id} WHAT="..."'
                )
    if limit is not None and 1 + len(out) + len(warnings) > limit:
        room, total = max(0, limit - 2), len(out) + len(warnings)  # why: the heading and the "and N more" line count
        warnings = warnings[:room]
        kept = out[: room - len(warnings)]
        out = [*kept, f"  and {total - len(kept) - len(warnings)} more: python3 factory/agent/lanes.py status"]
    body = out + warnings
    return ["Lanes (from the job records):", *body] if body else []


# why: statusline_context.py posts the lead's context % as a project note while the session is in use; not a lane event
READING_SOURCES = ("statusline",)


def last_activity(slug: str, lanes: list[Lane], evs: list[dict[str, Any]]) -> datetime:
    times = [
        at
        for ev in evs
        if ev.get("project") == slug
        and ev.get("kind") in events.LANE_KINDS
        and ev.get("source") not in READING_SOURCES
        and (at := event_at(ev))
    ]
    times += [at for ln in lanes if (at := gh_time(ln.updated)) is not None]
    return max(times, default=datetime.min.replace(tzinfo=timezone.utc))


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


def _recent(iso: str, now: datetime) -> bool:
    return (at := gh_time(iso)) is not None and now - at <= RECENT


def report(short: bool = False) -> list[str]:
    evs = [
        ev for ev in events.read(date.today() - timedelta(days=14)) if ev.get("kind") != "coordinator"
    ] + coordinator_events()
    now, pages = events.now(), project_pages.all_pages()
    # why: the session start (--short) waits for no network: the records, and the PRs the portal saved if they are new
    found = github_prs.cached(now) if short else github_prs.latest(now, DAYS, str(ROOT))
    shown = project_idle.open_pages(pages, pages.__getitem__)  # why: in progress and watching pages are open too
    out = status_lines(
        Snapshot(shown, found, evs, running_sessions(), now, job_lanes.read(ROOT)), 10 if short else None
    )
    return out if short else out + proposed.orient_lines(proposed.topics(found or [], pages, now))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("known", help="exit 0 when NAME is a project page or unowned").add_argument("name")
    t = sub.add_parser("takeover", help="become the project's lead")
    t.add_argument("project")
    t.add_argument("--name", default="", help="the session name; must be this session's when the registry knows it")
    s = sub.add_parser("status", help="lane states and warnings")
    s.add_argument("--short", action="store_true", help="at most 10 lines (the session-start hook)")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "known":
            require_project(args.name, unowned=True)  # why: make wt PROJECT=unowned starts a one-off lane
            return 0
        if args.cmd == "takeover":
            slug = require_project(args.project)
            name = lead_name(args.name, slug)
            title = lead_title(slug, name)
            lines = takeover(Takeover(slug, name, session=session_of(name), title=title))
            lines += retitle(title)
        else:
            lines = report(args.short)
    except LaneError as err:
        print(f"lanes: {err}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
