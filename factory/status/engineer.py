"""The cloud Engineer's row for Running today: its context line in PR #2780's state section (headquarters lane T3)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

PR = 2780  # why: the Engineer's only state home; its body has a "## Engineer state" section
NAME = "Engineer"
STALE = timedelta(hours=2)  # why: same age as sessions.STALE; an older reading is a dead or idle session
ZONES = {"UTC": 0, "Z": 0, "EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7}
# Format: "Context: 52% at 2026-12-19 12:40 EST" and, optionally, " model opus 4.7" after it
LINE = re.compile(
    r"^\s*(?:[-*]\s*)?Context:\s*(\d{1,3})%\s+at\s+(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)\s*([A-Za-z]{1,3}|[+-]\d\d:?\d\d)"
    r"(?:\s*[,;]?\s*model\s+(.+?))?\s*$",
    re.M,
)


def zone(text: str) -> timezone | None:
    if text.upper() in ZONES:
        return timezone(timedelta(hours=ZONES[text.upper()]))
    m = re.fullmatch(r"([+-])(\d\d):?(\d\d)", text)
    if not m:
        return None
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
    tz = zone(m[4])
    pct = int(m[1])
    if tz is None or pct > 100:
        return []
    try:
        when = datetime.fromisoformat(f"{m[2]}T{m[3]}").replace(tzinfo=tz)
    except ValueError:
        return []
    fresh = now - when <= STALE
    return [
        {
            "session": "engineer",
            "name": NAME,
            "model": (m[5] or "").strip(),
            "projects": [],
            "context": pct if fresh else None,  # why: a stale reading lists the row with no number, as sessions.build does
            "at": when.isoformat(),
        }
    ]


def from_prs(prs: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    for pr in prs:
        if pr.get("number") == PR:
            return rows(pr.get("body") if isinstance(pr.get("body"), str) else None, now)
    return []
