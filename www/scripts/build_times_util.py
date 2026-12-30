from __future__ import annotations

import re
from datetime import UTC, datetime

DETAIL_COL = 10  # why: lane H2; the k=v detail of a make ready pr row and a land landed row (time_to_land.py)


# why: the job that runs check.sh: "checks", or one of the three shards of a run before 2026-12-30
SHARD = re.compile(r"check shard (\d+)/\d+|checks$")


def detail(cols: list[str]) -> dict[str, str]:
    text = cols[DETAIL_COL] if len(cols) > DETAIL_COL else ""
    return dict(p.split("=", 1) for p in text.split() if "=" in p)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def seconds_between(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    try:
        gap = (parse(end) - parse(start)).total_seconds()
    except ValueError:
        return None
    return int(gap) if gap > 0 else None


def number(cols: list[str], at: int) -> float | None:
    try:
        return float(cols[at]) if len(cols) > at and cols[at] != "" else None
    except ValueError:
        return None
