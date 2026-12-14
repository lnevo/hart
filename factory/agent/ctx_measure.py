#!/usr/bin/env hart-python
"""Context measures for the D1214-7ad9 trial (wiki/projects/clear-session.md, 12-24 review)."""

from __future__ import annotations

import argparse
import json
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--since", required=True, type=date.fromisoformat, help="first day, local")
    ap.add_argument("--until", required=True, type=date.fromisoformat, help="day after the last, local")
    ap.add_argument("--folder", type=Path, default=PROJECTS)
    a = ap.parse_args()
    tz = datetime.now().astimezone().tzinfo
    lo = datetime.combine(a.since, datetime.min.time(), tz)
    hi = datetime.combine(a.until, datetime.min.time(), tz)
    turns = big = compacts = cold = 0
    cost = big_cost = tokens = 0.0
    for path in sorted(a.folder.glob("*.jsonl")):
        seen: set[str] = set()
        last: datetime | None = None
        for line in path.open(encoding="utf-8", errors="ignore"):
            if '"usage"' not in line and "compact_boundary" not in line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            at = when(rec)
            if rec.get("isSidechain") or at is None or not lo <= at < hi:
                continue
            if rec.get("subtype") == "compact_boundary":
                compacts += 1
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
            turns, cost, tokens = turns + 1, cost + weight, tokens + ctx + use.get("output_tokens", 0)
            if ctx > BIG:
                big, big_cost = big + 1, big_cost + weight
            if last is not None and at - last > IDLE and made > ctx / 2:
                cold += 1
            last = at
    days = max((hi - lo).days, 1)
    print(f"window {a.since} to {a.until} ({days} days), {turns} main turns")
    print(f"turns above 200k context: {100 * big / max(turns, 1):.0f}%")
    print(f"input cost above 200k: {100 * big_cost / max(cost, 1):.0f}%")
    print(f"auto-compactions: {compacts} ({compacts / days:.1f} a day)")
    print(f"mean input-equivalent tokens a turn: {cost / max(turns, 1) / 1000:.0f}k")
    print(f"total tokens a day: {tokens / days / 1e6:.1f}M")
    print(f"cold-cache rewrites after more than 60 min idle: {cold}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
