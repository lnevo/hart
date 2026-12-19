from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo
from typing import Any

PR = 2780  # why: the Engineer's only state home; its body has a "## Engineer state" section
NAME = "Engineer"
STALE = timedelta(hours=2)  # why: same age as sessions.STALE; an older reading is a dead or idle session
NEW_YORK = ZoneInfo("America/New_York")
# why: the line is "Context: 52% at 2026-12-19 12:40 EST", then optionally ", model opus 4.7"
LINE = re.compile(
    r"^\s*(?:[-*]\s*)?Context:\s*(\d{1,3})%\s+at\s+(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)\s*([A-Za-z]{1,3}|[+-]\d\d:?\d\d)"
    r"(?:\s*[,;]?\s*model\s+(.+?))?\s*$",
    re.M,
)


def zone(text: str, local: datetime) -> tzinfo | None:
    # why: only UTC, New York time (EST or EDT, which must match the date) and a numeric offset are read; other names are refused
    if text.upper() in ("UTC", "Z"):
        return UTC
    if text.upper() in ("EST", "EDT"):
        east = local.replace(tzinfo=NEW_YORK)
        return NEW_YORK if east.tzname() == text.upper() else None
    m = re.fullmatch(r"([+-])(\d\d):?(\d\d)", text)
    if not m:
        return None
    if int(m[2]) >= 24 or int(m[3]) >= 60:
        return None  # why: timezone() raises past 24 hours; an impossible offset is refused like an unknown name
    delta = timedelta(hours=int(m[2]), minutes=int(m[3]))
    return timezone(-delta if m[1] == "-" else delta)


def section(body: str) -> str:
    m = re.search(r"^##\s+Engineer state\s*$(.*?)(?=^##\s|\Z)", body, re.M | re.S)
    return m[1] if m else ""


def rows(body: str | None, now: datetime) -> list[dict[str, Any]]:
    # why: a missing body, section or line is no row and no error; the last line in the section is the newest
    found = list(LINE.finditer(section(body or "")))
    if not found:
        return []
    m = found[-1]
    pct = int(m[1])
    try:
        local = datetime.fromisoformat(f"{m[2]}T{m[3]}")
    except ValueError:
        return []
    tz = zone(m[4], local)
    if tz is None or pct > 100:
        return []
    when = local.replace(tzinfo=tz)
    fresh = now - when <= STALE  # why: a stale reading keeps the row with no number, as sessions.build does
    return [
        {
            "session": "engineer",
            "name": NAME,
            "model": (m[5] or "").strip(),
            "projects": [],
            "context": pct if fresh else None,
            "at": when.isoformat(),
        }
    ]


def from_prs(prs: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    for pr in prs:
        if pr.get("number") == PR:
            return rows(pr.get("body") if isinstance(pr.get("body"), str) else None, now)
    return []
