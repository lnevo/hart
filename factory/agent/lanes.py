#!/usr/bin/env hart-python
"""Lane status from the job records, and the lead hand-off (wiki/projects/process-reset.md, P-L28, P-L42)."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NamedTuple

import project_pages  # why: first, since it puts hartlib, factory/repo and factory/status on sys.path (a build copy too)
import events
import github_prs
import job_lanes
from job_record import OPEN, JobError, Lead, leads, read_all
from lead_takeover import takeover
import project_idle
from project_pages import PROJECTS as PROJECTS, ROOT, LaneError, page_lane_ids, require_project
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
    leads: Sequence[Lead] = ()


def own_name(folder: Path | None = None) -> str:
    try:
        return session_registry.own_name(folder)
    except session_registry.RegistryError as err:
        raise LaneError(str(err)) from err


def lead_name(given: str, slug: str, folder: Path | None = None) -> str:
    # why: other sessions address a lead by the name in its record, so NAME must be this session's when it is known
    given = given.strip()
    try:
        own = own_name(folder)
    except LaneError:
        if given:
            return given
        raise
    if given and given != own:
        raise LaneError(
            f"NAME={given} is not this session's name, {own}; a lead's record holds the name other sessions address: "
            f"run make takeover PROJECT={slug} without NAME"
        )
    return own


def lead_title(slug: str, name: str) -> str:
    # why: the lead's record holds the tab title the owner reads (D1214-7363); a named session keeps its name, numbered if held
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
    pages, prs, evs, running, now, jobs, every_lead = snap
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
        led = [x for x in every_lead if x.project == slug]
        fix = f"make takeover PROJECT={slug}"
        held = project_idle.kind(text) != "active"  # why: takeover takes active pages only
        if live and not led and not held:
            warnings.append(f"  warning: {slug} has {len(live)} open lane(s) and no lead; {fix}")
        for gone in [x for x in led if live and not held and running is not None and not x.of(running, running)]:
            part = f' PART="{gone.part}"' if gone.part else ""
            warnings.append(f"  warning: {slug}'s lead {gone.words(gone.name)} is no longer running; {fix}{part}")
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
    times += [at for ln in lanes if (at := proposed.gh_time(ln.updated)) is not None]
    return max(times, default=datetime.min.replace(tzinfo=timezone.utc))


def event_at(ev: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(ev.get("at"))).astimezone()
    except ValueError:
        return None


def _recent(iso: str, now: datetime) -> bool:
    return (at := proposed.gh_time(iso)) is not None and now - at <= RECENT


def own_projects(session: str) -> set[str]:
    """The projects the session leads, or has an open job of."""
    me = session_registry.find(session)
    ids = {i for i in (me.id, *session_registry.lineage(session or me.id)) if i}
    names = {n for n in (me.name, me.title) if n}
    led = {x.project for x in leads() if x.of(ids, names)}
    return led or {j["project"] for j in read_all()[0] if j["state"] in OPEN and j["who"].get("session") in ids} - {""}


def start_lines(snap: Snapshot, own: set[str]) -> list[str]:
    """The session start's lines: the session's own projects, or one line of counts when it has none."""
    pages = {slug: text for slug, text in snap.pages.items() if slug in own}
    if pages:
        return status_lines(snap._replace(pages=pages), 10)
    now = snap.now or events.now()
    states = job_lanes.by_page(snap.jobs, snap.prs or [], snap.pages, now)
    live = sum(ln.status != "merged" for slug in snap.pages for ln in states.get(slug, []))
    led = len({x.project for x in snap.leads} & snap.pages.keys())
    return [f"Projects: {len(snap.pages)} open, {led} with a lead, {live} open lane(s); make orient names the leads"]


def report(short: bool = False, session: str = "") -> list[str]:
    evs = list(events.read(date.today() - timedelta(days=14)))
    now, pages = events.now(), project_pages.all_pages()
    # why: the session start (--short) waits for no network: the records, and the PRs the portal saved if they are new
    found = github_prs.cached(now) if short else github_prs.latest(now, DAYS, str(ROOT))
    shown = project_idle.open_pages(pages, pages.__getitem__)  # why: in progress and watching pages are open too
    snap = Snapshot(shown, found, evs, running_sessions(), now, job_lanes.read(ROOT), leads())
    if short:
        return start_lines(snap, own_projects(session))
    return status_lines(snap) + proposed.orient_lines(proposed.topics(found or [], pages, now))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("takeover", help="become the project's lead")
    t.add_argument("project")
    t.add_argument("--name", default="", help="the session name; must be this session's when the registry knows it")
    t.add_argument("--part", default="", help="the part of the project it leads, when others lead the rest")
    s = sub.add_parser("status", help="lane states and warnings")
    s.add_argument(
        "--short", action="store_true", help="the session's own projects, at most 10 lines (the session-start hook)"
    )
    s.add_argument("--session", default="", help="the session id --short is for")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "takeover":
            slug = require_project(args.project)
            name = lead_name(args.name, slug)
            title = lead_title(slug, name)
            part = " ".join(args.part.split())
            lines = takeover(Lead(slug, title, events.now().isoformat(), session_of(name), part))
            lines += retitle(title)
        else:
            lines = report(args.short, args.session)
    except (LaneError, JobError, OSError) as err:
        print(f"lanes: {err}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
