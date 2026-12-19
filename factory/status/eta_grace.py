"""The alert bell's overdue grace: the 75th percentile of how late finished lanes ran past their ETA, 10 to 60 minutes (www/admin/alert-bell.js)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

FLOOR = 10  # why: one minute late is not worth an alert; a short slip is normal
CEIL = 60
PERCENTILE = 0.75
MIN_LANES = 5  # why: with fewer finished lanes the history says little, so the grace stays at the floor
MAX_LATE_MIN = 24 * 60  # why: a lane left open for days is forgotten, not late
ENDED = ("merged", "done")


def lateness(evs: Iterable[dict[str, Any]], eta_time: Callable[[str, str], str]) -> list[float]:
    etas: dict[tuple[str, str], datetime] = {}
    done: set[tuple[str, str]] = set()
    out: list[float] = []
    for ev in sorted(evs, key=lambda e: str(e.get("at", ""))):
        key = (str(ev.get("project", "")), str(ev.get("lane", "")))
        if not key[1]:
            continue
        kind, at = ev.get("kind"), str(ev.get("at", ""))
        if kind == "note" and ev.get("eta") and at:
            got = eta_time(str(ev["eta"]), at)
            try:
                if got:
                    etas[key] = datetime.fromisoformat(got)
            except ValueError:
                continue
            done.discard(key)
        elif kind == "lane" and ev.get("status") in ENDED and key in etas and key not in done and at:
            try:
                late = (datetime.fromisoformat(at) - etas[key]).total_seconds() / 60
            except ValueError:
                continue
            done.add(key)
            if late <= MAX_LATE_MIN:
                out.append(max(0.0, late))
    return out


def percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    if not s:
        return 0.0
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def grace(late: list[float]) -> dict[str, Any]:
    raw = percentile(late, PERCENTILE) if len(late) >= MIN_LANES else 0.0
    return {
        "minutes": int(min(CEIL, max(FLOOR, round(raw)))),
        "p75": round(raw, 1),
        "lanes": len(late),
        "late": sum(1 for x in late if x > 0),
        "floor": FLOOR,
        "ceil": CEIL,
    }


def build(evs: Iterable[dict[str, Any]], eta_time: Callable[[str, str], str]) -> dict[str, Any]:
    return grace(lateness(evs, eta_time))
