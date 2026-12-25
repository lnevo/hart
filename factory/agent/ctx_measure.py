#!/usr/bin/env hart-python
"""Context measures for the D1214-7ad9 trial (wiki/projects/clear-session.md, 12-24 review)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta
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
