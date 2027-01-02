"""Lane ETA text: whether it parses and the time it names (archive/history/wiki/projects/process-followups.md, F19b; moved from lanes.py)."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

ETA = re.compile(r"^(?:([A-Za-z]{3,9}) |(\d{4}-\d{2}-\d{2})[ T])?(\d{1,2}):?(\d{2})$")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def eta_ok(eta: str) -> bool:
    m = ETA.match(eta.strip())
    if not m or int(m.group(3)) > 23 or int(m.group(4)) > 59:
        return False
    if m.group(1) and not any(m.group(1).lower() in (d, d[:3]) for d in WEEKDAYS):
        return False
    try:
        return not m.group(2) or bool(date.fromisoformat(m.group(2)))
    except ValueError:
        return False


def eta_at(eta: str, given: str) -> str:
    text = str(eta or "").strip()
    if not eta_ok(text):
        return ""
    m = ETA.match(text)
    if m is None:
        return ""
    hour, minute = int(m.group(3)), int(m.group(4))
    if m.group(2):
        return datetime.fromisoformat(f"{m.group(2)}T{hour:02d}:{minute:02d}").astimezone().isoformat("T", "seconds")
    start = datetime.fromisoformat(given).astimezone().replace(tzinfo=None) - timedelta(hours=1)
    t = start.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if m.group(1):
        day = next(i for i, name in enumerate(WEEKDAYS) if m.group(1).lower() in (name, name[:3]))
        t += timedelta(days=(day - t.weekday()) % 7)
        t += timedelta(days=7) if t < start else timedelta()
    elif t < start:
        t += timedelta(days=1)
    return t.astimezone().isoformat(timespec="seconds")
