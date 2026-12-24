#!/usr/bin/env hart-python
"""ETAs that keep themselves current: wiki/projects/process-reset.md, lane P-L42; rule R56 in wiki/rulings.toml."""

from __future__ import annotations

import argparse
import math
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", root=hartlib.root.find_root(__file__))
import events  # noqa: E402
import lanes  # noqa: E402

MOVE_BY = timedelta(minutes=30)  # why: the step to move a passed ETA by when no past run says how long one takes
MOVE_MIN = timedelta(minutes=5)
NUDGE_EVERY = timedelta(minutes=30)  # why: the owner's limit for the lead's reminder, per project
RULE = "the dashboard's ETAs are always current (R56)"
SAME_DAY = timedelta(hours=12)  # why: a bare HH:MM further off than this is a passed time read as tomorrow
LANE_START = re.compile(r"Lane(?::|[ \t]+" + lanes.ID + r"\b)")  # why: "Lane-based" or "Lane briefs" is prose
SOURCE = "eta-gate"  # why: factory/status/work.py keeps a lane's blocker through a note a tool posted


class EtaError(Exception):
    pass


def nudge_dir() -> Path:
    return Path(os.environ.get("HART_ETA_NUDGE_DIR") or Path.home() / ".cache" / "hart" / "eta-nudge")


def recent_events(now: datetime, folder: Path | None = None) -> list[dict[str, Any]]:
    return list(events.read((now - lanes.RECENT).date(), folder, kinds=("note", "lane", "merge", "coordinator")))


def lane_of(*bodies: str) -> tuple[str, str] | None:
    for body in bodies:
        if found := lanes.pr_lane({"body": body}):
            return found
    return None


def lane_line_problem(body: str) -> str:
    first = body.lstrip().split("\n", 1)[0]
    if not LANE_START.match(first) or lane_of(body):
        return ""
    return (
        f"the PR body starts {first[:60]!r}, a Lane line that names no project page, so its merge would not end the "
        "lane's ETA. Nothing was done: start the body 'Lane <id> of wiki/projects/<slug>.md', then run it again"
    )


def ready_gate(req: Any, view: Any, say: Callable[[str], None]) -> None:
    open_body = str(view.body) if view is not None and view.state == "OPEN" else ""
    # why: the guard cut (owner): make ready warns about the Lane line and goes on; a passed ETA moves (gate)
    problems = [lane_line_problem(req.body if not open_body or req.replace_body else open_body)]
    try:
        lines = gate(lane_of(req.body, open_body), req.eta, left=typical_left("ready"))
    except EtaError as err:
        lines, problems = [], [*problems, str(err)]
    for problem in filter(None, problems):
        say("make ready warning: " + re.sub(r"[Nn]othing was done", "make ready goes on", problem))
    for line in lines:
        say(line)


def resolve(eta: str, now: datetime, dated: bool = False) -> str:
    try:
        when = lanes.resolve_eta(eta, now)
    except lanes.LaneError as err:
        raise EtaError(f"{err}; nothing was done") from err
    due = lanes.eta_at(when, now.isoformat())
    at = datetime.fromisoformat(due) if due else None
    if at is None or at <= now:
        raise EtaError(f"ETA {when} is not ahead of {now:%H:%M}; nothing was done: give a later time or +Nm")
    bare = lanes.ETA.match(eta.strip())
    if bare and not (bare.group(1) or bare.group(2)) and at - now > SAME_DAY:
        raise EtaError(
            f"ETA {when} reads as {at:%a %H:%M}, more than {SAME_DAY.seconds // 3600} hours off; nothing was done: "
            'give a later time today, +Nm, "Thu 14:00" or "YYYY-MM-DD HH:MM"'
        )
    return f"{at:%Y-%m-%d %H:%M}" if dated else when


def typical_left(command: str, log: Path | None = None) -> timedelta:
    # why: what is left once make land (or make ready, then make land) runs: the median land and ready runs in the step-timings log
    hartlib.root.use("factory/pipeline", root=hartlib.root.find_root(__file__))
    import timing_rows  # why: here, not at the top: the prompt hook imports this module and never moves an ETA

    secs = sum(timing_rows.past("wait", log).get(step, 0.0) for step in ("land-queue", "land-ci"))
    if command == "ready":
        secs += sum(timing_rows.past("ready", log, common=0.5).values())  # why: a step most runs take
    if secs <= 0:
        return MOVE_BY
    return max(MOVE_MIN, timedelta(minutes=math.ceil(secs / 60)))


def move(found: lanes.ProjectEtas, lid: str, now: datetime, folder: Path | None, left: timedelta) -> list[str]:
    # why: a passed ETA never stops work; it moves forward and the dashboard shows the new one (R56)
    slug, shown = found.project, found.shown(now)
    # why: unowned is one-off work with no lead, so its head ETA belongs to no lane: a one-off moves only its own
    # why: lane's ETA (each one-off land re-posted a lane-less unowned ETA that passed again minutes later)
    head = slug != events.UNOWNED
    late = [e for e in found.late(now) if (head and not e.lane) or e.lane.casefold() == lid.casefold()]
    # why: the project's head is this lane's ETA when the project shows it; else the project's own ETA moves
    mine = shown is not None and shown.lane.casefold() == lid.casefold()
    moved: dict[str, str] = {}
    for e in late:
        moved.setdefault(e.lane or (shown.lane if mine and shown else ""), e.eta)
    if not moved:
        return []
    new = lanes.resolve_eta(f"+{math.ceil(left.total_seconds() / 60)}m", now)
    out = []
    for lane, old in moved.items():
        who = f"{slug} {lane}" if lane else slug
        try:
            events.append("note", f"ETA {new}", at=now, folder=folder, project=slug, lane=lane, eta=new, source=SOURCE)
        except OSError as err:
            out.append(f"{who}: ETA {old} has passed and was not moved ({err}); the command goes on")
            continue
        out.append(f"{who}: ETA moved {old} -> {new}")
    return ["; ".join(out)]


def gate(
    lane: tuple[str, str] | None,
    eta: str,
    now: datetime | None = None,
    folder: Path | None = None,
    prs: list[dict[str, Any]] | None = None,
    left: timedelta = MOVE_BY,
) -> list[str]:
    now = now or events.now()
    if eta.strip():
        when = resolve(eta, now)
        if lane is None:
            return [f"ETA {when} not posted: the PR body has no Lane line"]
        try:
            events.append(
                "note", f"ETA {when}", at=now, folder=folder, project=lane[0], lane=lane[1], eta=when, source=SOURCE
            )
        except OSError as err:
            return [f"ETA {when} not posted ({err})"]
        return [f"{lane[0]} {lane[1]}: ETA {when} posted"]
    if lane is None:
        return []
    slug, lid = lane
    evs = recent_events(now, folder)
    found = lanes.open_etas(evs, now, merged(evs, prs)).get(events.project_slug(slug))
    return move(found, lid, now, folder, left) if found else []


def merged(evs: list[dict[str, Any]], prs: list[dict[str, Any]] | None = None) -> dict[tuple[str, str], datetime]:
    # why: no network here (the prompt hook, orient --short): the PR list lanes.py last read plus today's merge events
    return lanes.merged_lanes(lanes.cached_prs() if prs is None else prs, evs)


def late_lines(
    now: datetime | None = None,
    evs: Iterable[dict[str, Any]] | None = None,
    prs: list[dict[str, Any]] | None = None,
    done: Iterable[str] | None = None,
) -> list[str]:
    now = now or events.now()
    read = recent_events(now) if evs is None else list(evs)
    # why: a done project's ETA is over (lane S-L17); with no evs given the live pages are read, else done names them
    finished = set(lanes.done_slugs() if done is None and evs is None else done or ())
    found = lanes.open_etas(read, now, merged(read, prs))
    return [
        f"warning: {line}"
        for p in sorted(found.values(), key=lambda p: p.project)
        if p.project not in finished and (line := lanes.late_line(p, now))
    ]


class Coordination(NamedTuple):
    pages: Mapping[str, str]
    evs: Iterable[dict[str, Any]]
    coordinator_evs: list[dict[str, Any]]
    prs: list[dict[str, Any]] | None = None


def nudge_lines(name: str, seen: Coordination, now: datetime, folder: Path, session: str = "") -> list[str]:
    pages, evs, coordinator_evs, prs = seen
    out = []
    read = list(evs)
    for slug, p in sorted(lanes.open_etas(read, now, merged(read, prs)).items()):
        who = lanes.coordinator(slug, pages[slug], coordinator_evs) if slug in pages else None
        line = lanes.late_line(p, now) if who is not None and lanes.is_lead(who, name, session) else ""
        stamp = folder / f"{slug}.last"
        try:
            if not line or now.timestamp() - stamp.stat().st_mtime < NUDGE_EVERY.total_seconds():
                continue
        except FileNotFoundError:
            pass
        folder.mkdir(parents=True, exist_ok=True)
        stamp.touch()
        os.utime(stamp, (now.timestamp(), now.timestamp()))
        out.append(line)
    if not out:
        return []
    return [f"ETA reminder: you coordinate these and {RULE}; post the new ETA now:", *(f"  {x}" for x in out)]


def nudge() -> int:
    try:
        name = lanes.own_name()
    except lanes.LaneError:
        return 0  # why: a session with no name in the registry coordinates nothing
    now = events.now()
    seen = Coordination(lanes.active(), recent_events(now), lanes.coordinator_events())
    lines = nudge_lines(name, seen, now, nudge_dir(), lanes.session_of(name))
    print("\n".join(lines), end="\n" if lines else "")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("cmd", choices=("nudge", "late"), help="nudge: the hook; late: the orient lines")
    args = ap.parse_args(argv)
    if args.cmd == "nudge":
        return nudge()
    print("\n".join(late_lines()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
