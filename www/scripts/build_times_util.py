"""Small pure helpers of the build-times feed (www/scripts/build_times_feed.py): times and numbers."""

from __future__ import annotations

from datetime import UTC, datetime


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
