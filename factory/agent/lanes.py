#!/usr/bin/env hart-python
"""Lane status from PR Lane lines, lead hand-off and lane ETAs (wiki/projects/process-reset.md, P-L28, P-L42)."""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NamedTuple

import work_state  # why: first, since it puts hartlib, factory/repo and factory/status on sys.path (a build copy too)
import events
from lane_eta import ETA, WEEKDAYS, eta_at, eta_ok  # noqa: F401
import lane_truth
from lead_takeover import Takeover, is_main_checkout, set_coordinator_line, takeover  # noqa: F401
import orient_pages  # noqa: F401
import project_idle
import proposed
import session_registry
import tab_title
from session_registry import alive, running_sessions, session_of, sessions_dir  # noqa: F401
from work_state import ARCHIVED, ENDED, GH_TIMEOUT, ID, LANE_ROW, LANES_HEADING, MERGED_LIMIT, OPEN_LIMIT  # noqa: F401
from work_state import PROJECTS, RECENT, ROOT, Coordinator, Lane, LaneError, active, apply_lane_event  # noqa: F401
from work_state import cached_prs, coordinator, coordinator_events, done_slugs, gh_list, is_lead  # noqa: F401
from work_state import lane_key, lane_prs, lane_states, lead_running, limit_notes, merged_lanes  # noqa: F401
from work_state import page_coordinator, page_lane_ids, page_text, pr_lane, pr_lanes, project_page  # noqa: F401
from work_state import pull_requests, read_prs, save_prs, slugs  # noqa: F401

LANE_ID = events.LANE_ID
RELATIVE = re.compile(r"^\+(\d{1,4})m$")
NO_ETA = ("open", "running")


class Snapshot(NamedTuple):
    pages: dict[str, str]
    prs: list[dict[str, Any]] | str
    evs: list[dict[str, Any]]
    running: dict[str, int] | None
    now: datetime | None = None


class Note(NamedTuple):
    text: str
    project: str = ""
    lane: str = ""
    eta: str = ""
    blocker: str = ""
    what: str = ""
    context: str = ""
    prio: str = ""


def parse_context(raw: str) -> int | None:
    text = raw.strip()
    if not text:
        return None
    if not text.isdigit() or not 0 <= int(text) <= 100:
        raise LaneError(f"CONTEXT={raw!r} is not a percent: a whole number from 0 to 100")
    return int(text)


def parse_prio(raw: str) -> int | None:
    text = raw.strip()
    if not text:
        return None
    if not text.isdigit() or int(text) < 1:
        raise LaneError(f"PRIO={raw!r} is not a rank: a whole number from 1 (first)")
    return int(text)


def require_project(name: str, root: Path = ROOT, unowned: bool = False) -> str:
    slug = events.project_slug(name.strip()) if name.strip() else ""
    known = slugs(root)
    if slug in known or (unowned and slug == events.UNOWNED):  # why: a note or ETA on one-off work, which has no page
        return str(slug)
    raise LaneError(f"no project page {PROJECTS}/{slug or '<empty>'}.md; the projects are: {', '.join(known)}")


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


def lead_title(slug: str, name: str = "") -> str:
    # why: the Lead line holds the tab title the owner reads (D1214-7363); a named session keeps its name
    pid = os.environ.get("CLAUDE_PID", "")
    if pid.isdigit():
        name = name.strip() or tab_title.registry_name(int(pid))
        if not name:
            rec = next((r for r in tab_title.live_records() if r.pid == int(pid)), None)
            name = rec.name.strip() if rec else ""
    if name:
        return tab_title.clean(name)
    title = f"{slug} lead"  # why: a session with no name gets "<slug> lead", numbered when another session holds it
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
    eta = f" (ETA {ln.eta})" if ln.eta and ln.state not in ENDED else ""
    return f"{ln.id} {ln.state}" + (f" #{ln.prs[-1]}" if ln.prs else "") + eta


def status_lines(snap: Snapshot, limit: int | None = None) -> list[str]:
    pages, prs, evs, running, now = snap
    now = now or events.now()
    states = lane_states(prs if isinstance(prs, list) else [], evs, now)
    out = [f"Lanes: PRs not read ({prs}); lanes from events only"] if isinstance(prs, str) else limit_notes(prs)
    warnings: list[str] = []
    for slug, text in sorted(pages.items()):
        lanes = states.get(slug, [])
        today = [ln for ln in lanes if ln.state == "merged" and _recent(ln.merged_at, now)]
        shown = [ln for ln in lanes if ln.state != "merged"] + ([] if limit is not None else today)
        words = [lane_word(ln) for ln in shown] + ([f"{len(today)} merged in the last day"] if limit and today else [])
        if words:
            out.append(f"  {slug}: " + "; ".join(words))
        live = [ln for ln in lanes if ln.state != "merged"]
        coord = coordinator(slug, text, evs)
        fix = f"make takeover PROJECT={slug}"
        held = project_idle.kind(text) != "active"  # why: takeover and make note take active pages only
        if live and coord is None and not held:
            warnings.append(f"  warning: {slug} has {len(live)} open lane(s) and no Lead line; {fix}")
        elif live and coord is not None and not held and running is not None and not lead_running(coord, running):
            warnings.append(f"  warning: {slug}'s lead {coord.name} is no longer running; {fix}")
        unstarted = page_lane_ids(text) - {lane_key(slug, ln.id)[1] for ln in lanes}
        merged = len(lanes) if lanes and not live and not unstarted else 0
        warnings += project_idle.close_lines(slug, text, merged, last_activity(slug, lanes, evs), now)
        for ln in lanes:
            if ln.state in NO_ETA and not held and not ln.eta:
                warnings.append(
                    f'  warning: {slug} {ln.id} is {ln.state} with no ETA; make note PROJECT={slug} LANE="{ln.id}" '
                    "ETA=HH:MM"
                )
    if limit is not None and 1 + len(out) + len(warnings) > limit:
        room, total = max(0, limit - 2), len(out) + len(warnings)  # why: the heading and the "and N more" line count
        warnings = warnings[:room]
        kept = out[: room - len(warnings)]
        out = [*kept, f"  and {total - len(kept) - len(warnings)} more: make orient"]
    body = out + warnings
    return ["Lanes (from the PRs' Lane lines):", *body] if body else []


# why: statusline_context.py posts the lead's context % as a project note while the session is in use; not a lane event
READING_SOURCES = ("statusline",)


def last_activity(slug: str, lanes: list[Lane], evs: list[dict[str, Any]]) -> datetime:
    times = [
        at
        for ev in evs
        if ev.get("project") == slug
        and ev.get("kind") in events.LANE_KINDS
        and ev.get("source") not in READING_SOURCES
        and (at := work_state.event_at(ev))
    ]
    times += [at for ln in lanes if (at := work_state.gh_time(ln.merged_at)) is not None]
    return max(times, default=datetime.min.replace(tzinfo=timezone.utc))


def _recent(iso: str, now: datetime) -> bool:
    return (at := work_state.gh_time(iso)) is not None and now - at <= RECENT


def report(short: bool = False, prs: list[dict[str, Any]] | str | None = None) -> list[str]:
    recent = events.read(date.today() - timedelta(days=14))
    evs = [ev for ev in recent if ev.get("kind") != "coordinator"] + coordinator_events()
    found = pull_requests() if prs is None else prs
    if prs is None:
        save_prs(found)
    pages = project_idle.open_pages(slugs(), page_text)  # why: in progress and watching pages are open too
    out = status_lines(Snapshot(pages, found, evs, running_sessions()), limit=10 if short else None)
    if short or isinstance(found, str):
        return out
    return out + proposed.orient_lines(proposed.topics(found, work_state.all_pages(), events.now()))


def resolve_eta(eta: str, now: datetime | None = None) -> str:
    text = eta.strip()
    if m := RELATIVE.match(text):
        now = now or events.now()
        t = now + timedelta(minutes=int(m.group(1)))
        return f"{t:%H:%M}" if t.date() == now.date() else f"{t:%Y-%m-%d %H:%M}"
    if not eta_ok(text):
        raise LaneError(f'ETA {text!r} is not HH:MM, +Nm (minutes from now), "Thu 14:00" or "YYYY-MM-DD HH:MM"')
    return text


class Eta(NamedTuple):
    lane: str
    eta: str
    at: datetime


@dataclass
class ProjectEtas:
    project: str
    own: Eta | None = None
    lanes: dict[str, Eta] = field(default_factory=dict)

    def shown(self, now: datetime) -> Eta | None:
        if self.own is not None and self.own.at >= now:
            return self.own
        return max(self.lanes.values(), key=lambda e: e.at, default=self.own)

    def late(self, now: datetime) -> list[Eta]:
        shown = self.shown(now)
        head = [Eta("", shown.eta, shown.at)] if shown is not None and shown.at < now else []
        return head + sorted((e for e in self.lanes.values() if e.at < now), key=lambda e: e.lane)


def open_etas(
    evs: Iterable[dict[str, Any]], now: datetime | None = None, merged: Mapping[tuple[str, str], datetime] | None = None
) -> dict[str, ProjectEtas]:
    now = now or events.now()
    out: dict[str, ProjectEtas] = {}
    gone = merged or {}
    noted_at: dict[tuple[str, str], datetime] = {}
    timed = [(at, ev) for ev in evs if (at := work_state.event_at(ev)) is not None and now - at <= RECENT]
    for at, ev in sorted(timed, key=lambda t: t[0]):
        slug, lane = events.eta_lane(ev)
        if not slug:
            continue
        p, key = out.setdefault(slug, ProjectEtas(slug)), lane.casefold()
        if ev.get("kind") == "coordinator":
            p.own = None  # why: a takeover ends the last lead's project ETA; the new one posts its own
        elif ev.get("kind") == "project" and ev.get("status") == "done":
            p.own = None  # why: make close-project ends every ETA of the project, its lanes' too (lane S-L17)
            p.lanes.clear()
        elif ev.get("kind") == "note" and ev.get("eta") and (when := eta_at(str(ev["eta"]), str(ev["at"]))):
            noted = Eta(lane, str(ev["eta"]), datetime.fromisoformat(when))
            if lane:
                p.lanes[key] = noted
                noted_at[lane_key(slug, key)] = at
            else:
                p.own = noted
        elif lane and (lane_truth.ends(ev) or lane_truth.clears_eta(ev)):
            p.lanes.pop(key, None)  # why: lane_truth.ends, the rule reconcile.py closes lanes by
    for slug, p in out.items():
        # why: a note after the lane's last merge (a follow-up half) keeps its ETA
        for key in [k for k in p.lanes if (lk := lane_key(slug, k)) in gone and noted_at[lk] <= gone[lk]]:
            del p.lanes[key]
    return {slug: p for slug, p in out.items() if p.own is not None or p.lanes}


def late_line(p: ProjectEtas, now: datetime) -> str:
    shown = p.shown(now)
    # why: when the project shows a lane's ETA, the head is that lane's, listed and fixed as the lane
    late = [e for e in p.late(now) if e.lane or (shown is not None and not shown.lane)]
    if not late:
        return ""
    what = ", ".join(f"{e.lane or 'project'} {e.eta}" for e in late)
    lanes = [e.lane for e in late if e.lane]
    if not lanes:  # why: the lead's own ETA; a takeover ends it (open_etas)
        return f'{p.project}: ETA passed ({what}); make note PROJECT={p.project} ETA=+30m TEXT="..."'
    if len(lanes) > 1:
        fix = f'make note PROJECT={p.project} LANE="{" ".join(lanes)}" ETA=+30m'
    else:
        fix = f'make note PROJECT={p.project} LANE={lanes[0]} ETA=+30m TEXT="..."'
    # why: a merged lane is dropped before this line unless its PR body's first line names no project page
    page = "unowned" if p.project == events.UNOWNED else f"wiki/projects/{p.project}.md"  # why: unowned has no page
    merged = f'a lane whose PR merged needs no ETA: start that PR body "Lane <id> of {page}"'
    return f"{p.project}: ETA passed ({what}); {fix}; {merged}"


def post_etas(slug: str, lanes: list[str], eta: str) -> list[str]:
    eta = resolve_eta(eta)
    if not lanes:
        raise LaneError('name the lanes: LANE="P-L1 P-L2"')
    bad = [ln for ln in lanes if not LANE_ID.match(ln)]
    if bad:
        raise LaneError(f"not a lane id: {', '.join(bad)}")
    for ln in lanes:
        events.append("note", f"ETA {eta.strip()}", project=slug, lane=ln, eta=eta.strip())
    return [f"{slug} {ln}: ETA {eta.strip()}" for ln in lanes]


def post_note(note: Note) -> list[str]:
    text, project, lane, eta, blocker, what, context_raw, prio_raw = note
    context, prio = parse_context(context_raw), parse_prio(prio_raw)
    if context is None and prio is None and not (text.strip() or eta.strip() or blocker.strip()):
        raise LaneError('give TEXT="...", ETA=, BLOCKED=, CONTEXT=NN or PRIO=N')
    if prio is not None and not (project.strip() and lane.strip() and len(lane.split()) == 1):
        raise LaneError("PRIO needs PROJECT= and one LANE=: the desk ranks a lane")
    lane = lane.strip()
    if len(lane.split()) > 1:  # why: LANE="P-L1 P-L2" is one planning ETA for several lanes
        if not eta.strip() or text.strip() or blocker.strip() or what.strip() or context is not None:
            raise LaneError('several lanes in LANE="P-L1 P-L2" take only ETA=')
        if not project.strip():
            raise LaneError("ETA needs PROJECT=<wiki/projects page>: an ETA with no project shows nowhere")
        return post_etas(require_project(project, unowned=True), lane.split(), eta)
    if eta.strip() and not project.strip():
        raise LaneError("ETA needs PROJECT=<wiki/projects page>: an ETA with no project shows nowhere")
    if context is not None and not project.strip():
        raise LaneError("CONTEXT needs PROJECT=<wiki/projects page>: a context reading with no project shows nowhere")
    if lane and not LANE_ID.match(lane):
        raise LaneError(f"LANE={lane!r} is not a lane id: one word such as P-L16, G7 or S1b, no spaces")
    slug = require_project(project, unowned=True) if project.strip() else ""
    when = resolve_eta(eta) if eta.strip() else ""
    where = events.lane_worktree() if lane else ""  # why: events.note_starts_lane reads it
    try:
        events.append(
            "note",
            text,
            project=slug,
            lane=lane,
            eta=when,
            blocker=blocker,
            what=what.strip(),
            worktree=where,
            context=context,
            prio=prio,
        )
    except OSError as err:  # why: the log is a record, never a reason for the calling tool to fail
        return [f"note not written: {err}"]
    tail = ", ".join(
        x
        for x in (
            f"ETA {when}" if when else "",
            f"context {context}%" if context is not None else "",
            f"PRIO {prio}" if prio is not None else "",
        )
        if x
    )
    return [f"noted{f' {slug}' if slug else ''}{f' {lane}' if lane else ''}: {tail}"] if tail else []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("known", help="exit 0 when NAME is a project page or unowned").add_argument("name")
    t = sub.add_parser("takeover", help="become the project's lead")
    t.add_argument("project")
    t.add_argument("--name", default="", help="the session name; must be this session's when the registry knows it")
    n = sub.add_parser("note", help="make note: an ETA (HH:MM or +Nm), a blocker or a ruling on the portal")
    n.add_argument("text", nargs="?", default="")
    for name in ("project", "lane", "eta", "blocker", "what", "context", "prio"):
        n.add_argument(f"--{name}", default="")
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
        elif args.cmd == "note":
            lines = post_note(
                Note(args.text, args.project, args.lane, args.eta, args.blocker, args.what, args.context, args.prio)
            )
        else:
            lines = report(args.short)
    except LaneError as err:
        print(f"lanes: {err}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
