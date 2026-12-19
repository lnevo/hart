"""Lane F31 of wiki/projects/process-followups.md: Unowned and Dependabot work as waves."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

import close_rules
import owners
import unowned
from work_projects import TRUNK

OPEN = unowned.OPEN
BATCH_RUNS = ("running", "remote", "review", "ci", "blocked")  # why: the batch lane states only an event sets
Span = tuple[datetime, datetime | None, Any]  # why: (start, end or None while open, the lane or PR)


@dataclasses.dataclass
class Wave:
    items: list[Any]
    start: datetime
    end: datetime | None  # why: None while any lane is open
    day: date
    n: int
    topic: str = ""  # why: a one-off group's topic (split_unowned)


def group(spans: Iterable[Span], now: datetime) -> list[Wave]:
    # why: F31: overlapping spans are one wave; a span starting after the last one ended opens the next
    waves: list[Wave] = []
    for start, end, item in sorted(spans, key=lambda s: s[0]):
        w = waves[-1] if waves else None
        if w is not None and (w.end is None or start < w.end):
            w.items.append(item)
            w.end = None if w.end is None or end is None else max(w.end, end)
        else:
            day = start.astimezone(now.tzinfo).date()
            n = 1 + sum(1 for x in waves if x.day == day)
            waves.append(Wave([item], start, end, day, n))
    return waves


def title(name: str, w: Wave) -> str:
    return f"{name} · {w.day.day} {w.day:%b} #{w.n}"


def wave_id(kind: str, w: Wave) -> str:
    return f"{kind}-{w.day.isoformat()}-{w.n}"


def lane_span(ln: Any, now: datetime) -> tuple[datetime, datetime | None]:
    start = unowned.when(ln.started) or unowned.when(ln.updated) or now
    if ln.status in OPEN:
        last = max(start, unowned.when(ln.updated) or start)
        # why: an open lane untouched for STALE_DAYS no longer holds its wave open; the wave ends at its last sign of life
        return (start, last) if now - last > timedelta(days=unowned.STALE_DAYS) else (start, None)
    return start, max(start, unowned.when(ln.updated) or start)


def stamp(at: datetime | None) -> str:
    return at.astimezone().isoformat(timespec="seconds") if at is not None else ""


def inside(ev: Mapping[str, Any], w: Wave, now: datetime) -> bool:
    at = unowned.when(str(ev.get("at", "")))
    return at is not None and w.start <= at <= (w.end or now)


def timelines(
    evs: list[dict[str, Any]], waves: list[Wave], names: Callable[[Wave], set[str]], now: datetime
) -> list[list[dict[str, Any]]]:
    # why: an event naming a lane goes with that lane's wave; one naming no lane of any wave goes by its time
    keys = [names(w) for w in waves]
    every = set().union(*keys) if keys else set()
    out: list[list[dict[str, Any]]] = [[] for _ in waves]
    for ev in evs:
        named = {str(ev.get("lane", "")).casefold(), str(ev.get("branch", "")), f"#{ev.get('pr', '')}"} & every
        if named:
            for i in range(len(waves)):
                if keys[i] & named:
                    out[i].append(ev)
            continue
        # why: open groups overlap in time; a note naming no lane goes to the latest-started group holding it
        hits = [i for i, w in enumerate(waves) if inside(ev, w, now)]
        if hits:
            out[max(hits, key=lambda i: waves[i].start)].append(ev)
    return out


def lane_names(lanes: Iterable[Any]) -> set[str]:
    # why: trunk is shared by many lanes; as a key it would copy its events into every group
    return {
        k for ln in lanes for k in (ln.id.casefold(), ln.branch, *(f"#{n}" for n in ln.prs)) if k and k not in TRUNK
    }


def place(projects: list[Any], kind: str, made: list[Any]) -> None:
    # why: the open wave takes the old project's place in the list; closed waves follow at the end, newest first
    at = next((i for i, p in enumerate(projects) if p.id == kind), len(projects))
    projects[:] = [p for p in projects if p.id != kind]
    projects[at:at] = [p for p in made if p.status == "running"]
    projects.extend(sorted((p for p in made if p.status != "running"), key=lambda p: p.started, reverse=True))


def topic_groups(lanes: list[Any], topics: Mapping[str, str], now: datetime) -> list[Wave]:
    # why: one-off lanes group by topic, not by time; each group is one Wave whose n is its position
    # why: topics that slug the same share one id, so they share one group
    by: dict[str, list[Any]] = {}
    shown: dict[str, str] = {}
    for ln in lanes:
        topic = topics.get(ln.id) or ln.what or ln.branch or ln.id
        slug = owners.topic_slug(topic)
        by.setdefault(slug, []).append(ln)
        shown[slug] = min(shown.get(slug, topic), topic)
    out = []
    for i, (slug, items) in enumerate(sorted(by.items()), 1):
        topic = shown[slug]
        spans = [lane_span(ln, now) for ln in items]
        start = min(s for s, _ in spans)
        end = None if any(e is None for _, e in spans) else max(e for _, e in spans if e is not None)
        out.append(Wave(items, start, end, start.astimezone(now.tzinfo).date(), i, topic))
    return out


def split_unowned(projects: list[Any], now: datetime, topics: Mapping[str, str] | None = None) -> None:
    p = next((x for x in projects if x.id == unowned.ID), None)
    if p is None:
        return
    waves = topic_groups(p.lanes, topics or {}, now)
    made = []
    for w, evs in zip(waves, timelines(p.timeline, waves, lambda w: lane_names(w.items), now), strict=True):
        for ln in w.items:
            started = unowned.local_day(ln.started, now)
            ln.carried = started is not None and started != w.day  # why: projects.js names the day it started
        running = w.end is None
        made.append(dataclasses.replace(
            p, id=f"one-off-{owners.topic_slug(w.topic)}", title=f"one-off: {w.topic}", status="running" if running else "done",
            page="", goal=unowned.GOAL, coordinator="", claims=[], questions=[], waits="",
            started=stamp(w.start), ended="" if running else stamp(w.end), lanes=list(w.items), timeline=evs,
            day=w.day.isoformat(), wave=unowned.ID,
            lead_context=p.lead_context if running else None, lead_context_at=p.lead_context_at if running else "",
        ))  # fmt: skip
    place(projects, unowned.ID, made)


def pr_span(pr: Mapping[str, Any]) -> tuple[datetime, datetime | None] | None:
    start = unowned.when(str(pr.get("createdAt") or ""))
    if start is None:
        return None
    if pr.get("state") == "OPEN":
        return start, None
    end = unowned.when(str(pr.get("mergedAt") or pr.get("closedAt") or pr.get("updatedAt") or ""))
    return start, max(start, end or start)


def pr_names(w: Wave) -> set[str]:
    return {f"#{pr['number']}" for pr in w.items}


def split_dependabot(
    projects: list[Any],
    prs: list[dict[str, Any]],
    now: datetime,
    new_project: Callable[..., Any],
    new_lane: Callable[..., Any],
) -> None:
    # why: the batch run's events go to the wave they fall in; its last lane state carries the open wave
    old = next((x for x in projects if x.id == close_rules.DEPENDABOT_ID), None)
    logged = next((x for x in old.lanes if x.id == close_rules.DEPENDABOT_LANE), None) if old else None
    spans = [(*s, pr) for pr in prs if str(pr.get("headRefName", "")).startswith(close_rules.DEPENDABOT_BRANCH)
             if (s := pr_span(pr))]  # fmt: skip
    waves = group(spans, now)
    made = []
    for w, evs in zip(waves, timelines(old.timeline if old else [], waves, pr_names, now), strict=True):
        running = w.end is None
        p = new_project(wave_id(close_rules.DEPENDABOT_ID, w), title("Dependabot", w), "running" if running else "done",
                        close_rules.DEPENDABOT_PAGE)  # fmt: skip
        p.goal, p.started, p.ended, p.timeline = close_rules.DEPENDABOT_WHAT, stamp(w.start), stamp(w.end), evs
        p.day, p.wave = w.day.isoformat(), close_rules.DEPENDABOT_ID
        ln = new_lane(close_rules.DEPENDABOT_LANE, what=close_rules.DEPENDABOT_WHAT, started=stamp(w.start))
        ln.prs = sorted(int(pr["number"]) for pr in w.items)
        if running:
            batch_state(ln, logged, w, now)
        else:
            merged = any(pr.get("state") == "MERGED" for pr in w.items)
            ln.status, ln.updated = "merged" if merged else "done", stamp(w.end)
        p.lanes = [ln]
        made.append(p)
    place(projects, close_rules.DEPENDABOT_ID, made)


def batch_state(ln: Any, logged: Any, w: Wave, now: datetime) -> None:
    # why: a batch run's lane event (dependabot_batch.py LOG=1) carries the open wave once it is at or after its start
    b = close_rules.dependabot([], now)
    fresh = logged is not None and (at := unowned.when(logged.updated)) is not None and at >= w.start
    if fresh and logged.status in BATCH_RUNS:
        ln.status, ln.updated, ln.blocker = logged.status, logged.updated, logged.blocker
        ln.eta, ln.eta_at = (logged.eta, logged.eta_at) if logged.eta_at else (b.eta, b.eta_at)
    else:  # why: open PRs wait for the next Monday batch
        ln.status, ln.eta, ln.eta_at = "queued", b.eta, b.eta_at
