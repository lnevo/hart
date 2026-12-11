"""A recent figure beside each windowed v2 report-card measure: wiki/projects/process-followups.md, lane F11."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import agent_outcomes as ao
import friction
import report_cards_v2_measures as m2

LAST = 20
MIN = 5
HOURS = 24
LOOKBACK_DAYS = 20
# why: scoring never reads these; a record keeps them under "recent", beside "measures", which is all the scorer sees
KEYS = (
    "lane_first_time_share",
    "findings_confirmed_share",
    "refused_per_100_lands",
    "main_red_days",
    "false_block_share",
    "turn_limit_stops",
    "general_purpose_share",
    "stops_per_100_launches",
    "reverts_per_100_merges",
)
Figure = dict[str, Any] | None


class Sample(NamedTuple):
    at: str
    weight: int
    data: Any


def in_last_day(at: str, now: datetime) -> bool:
    # why: a source that dates by day cannot tell the hour, so a day sample counts when its day touches the 24 hours
    if len(at) == 10:
        return at >= (now - timedelta(hours=HOURS)).astimezone().date().isoformat()
    return datetime.fromisoformat(at.replace("Z", "+00:00")) >= now - timedelta(hours=HOURS)


def choose(samples: Iterable[Sample], now: datetime) -> tuple[list[Sample], str]:
    # why: the samples of the last 24 hours or the newest LAST, whichever counts more; the 24 hours on a tie
    ordered = sorted(samples, key=lambda s: s.at)
    day = [s for s in ordered if in_last_day(s.at, now)]
    tail: list[Sample] = []
    for s in reversed(ordered):
        if sum(t.weight for t in tail) >= LAST:
            break
        tail.append(s)
    tail.reverse()
    if sum(s.weight for s in day) >= sum(s.weight for s in tail):
        return day, f"{HOURS} hours"
    return tail, f"last {LAST}"


def figure(samples: Iterable[Sample], now: datetime, value: Callable[[list[Sample]], float]) -> Figure:
    got, basis = choose(samples, now)
    n = sum(s.weight for s in got)
    return {"value": value(got), "samples": n, "basis": basis} if n >= MIN else None


def share(hit: Callable[[Sample], int], whole: Callable[[Sample], int] = lambda s: s.weight) -> Callable:
    return lambda got: sum(hit(s) for s in got) / max(sum(whole(s) for s in got), 1)


def per_100(hit: Callable[[Sample], bool]) -> Callable:
    return lambda got: 100 * sum(1 for s in got if hit(s)) / max(len(got), 1)


def utc(stamp: str) -> str:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def lanes(prs: Sequence[Mapping[str, Any]], since: str, now: datetime) -> Figure:
    reland = set(ao.land_outcomes(prs, since)["relanded_prs"])
    got = [
        Sample(utc(p["closedAt"]), 1, (bool(p.get("mergedAt")), p["number"] in reland))
        for _lane, p in ao.lane_closed(prs, since)
    ]
    # why: land_outcomes counts a first time as merged and not a re-land
    return figure(got, now, lambda g: sum(1 for s in g if s.data[0] and not s.data[1]) / max(len(g), 1))


def findings(prs: Sequence[Mapping[str, Any]], since: str, now: datetime) -> Figure:
    got = [
        Sample(utc(p["mergedAt"]), found, (found, ok))
        for p, found, ok in ao.review_lines(prs, since)
        if ok is not None and found
    ]
    return figure(got, now, share(lambda s: s.data[1], lambda s: s.data[0]))


def from_events(events: Iterable[friction.Event], today: date, now: datetime) -> dict[str, Figure]:
    events = list(friction.unique(events))
    by = {k: [Sample(e.day, 1, e) for e in events if e.kind == k] for k in ("block", "land", "turn limit")}
    red = {s.at for s in by["land"] if s.data.what == "main red"}
    days = [Sample((today - timedelta(days=n)).isoformat(), 1, None) for n in range(LOOKBACK_DAYS)]

    def stopped(got: list[Sample]) -> int:
        return sum(1 for s in by["turn limit"] if s.at in {d.at for d in got})

    return {
        "refused_per_100_lands": figure(by["land"], now, per_100(lambda s: s.data.what == "refused")),
        "false_block_share": figure(by["block"], now, share(lambda s: int(s.data.sort == "false"))),
        # why: these count days, so the last 20 days always hold more than the last 24 hours
        "main_red_days": figure(days, now, lambda g: len(red & {s.at for s in g})),
        "turn_limit_stops": figure(days, now, stopped),
    }


def from_launches(rows: Sequence[Sequence[str]], stops: Sequence[Sample], now: datetime) -> dict[str, Figure]:
    got = [Sample(day, 1, kind) for day, kind in rows]
    chosen, basis = choose(got, now)
    out: dict[str, Figure] = {
        "general_purpose_share": figure(got, now, share(lambda s: int(s.data == "general-purpose")))
    }
    if len(chosen) < MIN:
        return {**out, "stops_per_100_launches": None}
    first = min(s.at for s in chosen)
    count = sum(1 for s in stops if s.at >= first)
    return {
        **out,
        "stops_per_100_launches": {"value": 100 * count / len(chosen), "samples": len(chosen), "basis": basis},
    }


def from_git(merged: Sequence[str], reverted: Sequence[str], now: datetime) -> Figure:
    got = [Sample(utc(at), 1, None) for at in merged]
    chosen, basis = choose(got, now)
    if len(chosen) < MIN:
        return None
    # why: the window counts merges and reverts over one span, so the reverts are those since the oldest merge chosen
    first = min(s.at for s in chosen)
    count = sum(1 for at in reverted if utc(at) >= first)
    return {"value": 100 * count / len(chosen), "samples": len(chosen), "basis": basis}


def git_times(root: Path, since: date) -> tuple[list[str], list[str]]:
    base = ["git", "log", "origin/main", f"--since={since.isoformat()}", "--format=%cI"]
    return m2.run([*base, "--merges"], root).split(), m2.run([*base, "--grep=^Revert"], root).split()


def not_measured(keys: Iterable[str], why: object) -> dict[str, Figure]:
    for key in keys:
        print(f"recent {key}: not measured: {why}", file=sys.stderr)
    return dict.fromkeys(keys)


def collect(root: Path, today: date | None = None, now: datetime | None = None) -> dict[str, Figure]:
    today, now = today or date.today(), now or datetime.now(UTC)
    start = today - timedelta(days=LOOKBACK_DAYS - 1)
    out: dict[str, Figure] = {}
    try:
        prs = ao.gh_prs(start.isoformat())
        out["lane_first_time_share"] = lanes(prs, start.isoformat(), now)
        out["findings_confirmed_share"] = findings(prs, start.isoformat(), now)
    except ao.OutcomeError as err:
        out |= not_measured(("lane_first_time_share", "findings_confirmed_share"), err)
    try:
        folders = friction.transcript_folders()
        path = Path(friction.block_log_path())
        by_session, _unsorted = friction.read_sorted(folders, start)
        events = [
            *friction.read_blocks(path, by_session).events,
            *friction.read_lands(friction.LOG_DIR).events,
            *friction.read_turn_limits(folders, start).events,
        ]
        out |= from_events(events, today, now)
        stops = [Sample(e.day, 1, e) for e in friction.unique(events) if e.kind == "turn limit"]
    except friction.FrictionError as err:
        out |= not_measured(("refused_per_100_lands", "false_block_share", "main_red_days", "turn_limit_stops"), err)
        stops = []
    try:
        raw = m2.run(
            [sys.executable, m2.in_tree(root, "factory/repo/agent_launch_count.py"), "--json", "--dated"]
            + ["--since", start.isoformat(), "--until", today.isoformat()],
            root,
        )
        out |= from_launches(json.loads(raw)["launches"], stops, now)
    except (ValueError, KeyError) as err:
        out |= not_measured(("general_purpose_share", "stops_per_100_launches"), f"launch count gave no list ({err})")
    out["reverts_per_100_merges"] = from_git(*git_times(root, start), now)
    return {k: out.get(k) for k in KEYS}
