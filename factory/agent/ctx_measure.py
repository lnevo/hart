#!/usr/bin/env hart-python
"""Context measures for the D1214-7ad9 trial (wiki/projects/clear-session.md, 12-24 review)."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

BIG = 200_000
IDLE = timedelta(minutes=60)
PROJECTS = Path.home() / ".claude" / "projects" / "-Users-lnevo-hart"


def when(rec: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(rec.get("timestamp", "")).replace("Z", "+00:00"))
    except ValueError:
        return None


def records(path: Path, lo: datetime, hi: datetime) -> Iterator[tuple[datetime, dict]]:
    for line in path.open(encoding="utf-8", errors="ignore"):
        if '"usage"' not in line and "compact_boundary" not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        at = when(rec)
        if not rec.get("isSidechain") and at is not None and lo <= at < hi:
            yield at, rec


def scan(path: Path, lo: datetime, hi: datetime, days: dict[str, Counter]) -> None:
    seen: set[str] = set()
    last: datetime | None = None
    for at, rec in records(path, lo, hi):
        day = days[at.astimezone(lo.tzinfo).date().isoformat()]
        if rec.get("subtype") == "compact_boundary":
            day["compactions"] += 1
            continue
        msg = rec.get("message") or {}
        use, mid = msg.get("usage"), str(msg.get("id"))
        if not use or mid in seen:
            continue
        seen.add(mid)
        fresh, read, made = (
            use.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        )
        ctx = fresh + read + made
        if not ctx:
            continue
        weight = fresh + 0.1 * read + 1.25 * made  # why: input-equivalent cost of cache reads and writes
        day["turns"] += 1
        day["cost"] += weight
        day["tokens"] += ctx + use.get("output_tokens", 0)
        if ctx > BIG:
            day["big_turns"] += 1
            day["big_cost"] += weight
        if last is not None and at - last > IDLE and made > ctx / 2:
            day["cold"] += 1
        last = at


def report(t: Counter, days: int) -> list[str]:
    turns = max(t["turns"], 1)
    return [
        f"turns above 200k context: {100 * t['big_turns'] / turns:.0f}%",
        f"input cost above 200k: {100 * t['big_cost'] / max(t['cost'], 1):.0f}%",
        f"auto-compactions: {t['compactions']} ({t['compactions'] / days:.1f} a day)",
        f"mean input-equivalent tokens a turn: {t['cost'] / turns / 1000:.0f}k",
        f"total tokens a day: {t['tokens'] / days / 1e6:.1f}M",
        f"cold-cache rewrites after more than 60 min idle: {t['cold']}",
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--since", required=True, type=date.fromisoformat, help="first day, local")
    ap.add_argument("--until", required=True, type=date.fromisoformat, help="day after the last, local")
    ap.add_argument("--folder", type=Path, default=PROJECTS)
    ap.add_argument("--daily", action="store_true", help="one JSON line a day, for the Activity graphs")
    a = ap.parse_args()
    tz = datetime.now().astimezone().tzinfo
    lo = datetime.combine(a.since, datetime.min.time(), tz)
    hi = datetime.combine(a.until, datetime.min.time(), tz)
    days: dict[str, Counter] = defaultdict(Counter)
    for path in sorted(a.folder.glob("*.jsonl")):
        scan(path, lo, hi, days)
    if a.daily:
        for day in sorted(days):
            print(json.dumps({"day": day, **{k: round(v) for k, v in days[day].items()}}))
        return 0
    total: Counter = sum(days.values(), Counter())
    n = max((hi - lo).days, 1)
    print(f"window {a.since} to {a.until} ({n} days), {total['turns']} main turns")
    print("\n".join(report(total, n)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
