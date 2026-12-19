#!/usr/bin/env hart-python
# why: lane L3 of wiki/projects/budget-controls.md; the file, the fields and the pace line are in the pipeline map desc
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

PER_DAY = 12.0
KEEP = 20.0
WINDOWS = {"five_hour": "5h", "seven_day": "week"}
WEEK = timedelta(days=7)
STALE = timedelta(minutes=30)
FILE = "plan-usage.json"


def usage_path() -> Path:
    folder = Path(os.environ.get("HART_STATUSLINE_DIR") or Path.home() / ".cache" / "hart" / "statusline")
    return folder / FILE


def window(data: Any, key: str, now: datetime) -> dict[str, Any] | None:
    rate = data.get("rate_limits") if isinstance(data, dict) else None
    entry = rate.get(key) if isinstance(rate, dict) else None
    if not isinstance(entry, dict):
        return None
    pct, reset = entry.get("used_percentage"), entry.get("resets_at")
    if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(pct) or not 0 <= pct <= 100:
        return None
    if isinstance(reset, bool) or not isinstance(reset, (int, float)) or not math.isfinite(reset) or reset <= 0:
        return None
    return {"percent": pct, "resets_at": int(reset), "observed_at": int(now.timestamp())}


def load(path: Path) -> dict[str, Any]:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def save(path: Path, data: Any, session: Any, now: datetime) -> None:
    # why: every statusline refresh; a window the payload lacks keeps its last reading, with its own observed_at
    found = {k: w for k in WINDOWS if (w := window(data, k, now))}
    if not found:
        return
    out: dict[str, Any] = {k: v for k, v in load(path).items() if k in WINDOWS and isinstance(v, dict)}
    out |= found
    out["session"] = session if isinstance(session, str) and session.isascii() and len(session) <= 128 else "-"
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            json.dump(out, tmp)
            tmp.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def pace(reset: int, now: datetime) -> float:
    # why: 12% a day from the week start (reset minus 7 days), and never above the 100 - 20 that keeps 20% at the end
    days = (now.timestamp() - (reset - WEEK.total_seconds())) / 86400
    return min(PER_DAY * max(days, 0.0), 100.0 - KEEP)


def ago(seconds: float) -> str:
    minutes = max(int(seconds // 60), 0)
    return f"{minutes} min" if minutes < 120 else f"{minutes // 60} h"


def usage_line(saved: dict[str, Any], now: datetime) -> str:
    five, week = (w if isinstance(w := saved.get(k), dict) else None for k in WINDOWS)
    try:
        now_ts = now.timestamp()
        shown = [w for w in (five, week) if w]
        seen = min(w["observed_at"] for w in shown)
        # why: a kept window can be days old; each is stale on its own age or a passed reset
        old = {id(w) for w in shown if now_ts - w["observed_at"] > STALE.total_seconds() or w["resets_at"] <= now_ts}
        parts = []
        for label, w, fmt in (("5h", five, "%H:%M"), ("week", week, "%a %H:%M")):
            if w:
                reset = datetime.fromtimestamp(w["resets_at"], now.tzinfo).strftime(fmt)
                parts.append(f"{label} {w['percent']:g}% (resets {reset}){' STALE' if id(w) in old else ''}")
        age = now_ts - seen
        parts.append(f"seen {ago(age)} ago")
        if week and week["resets_at"] > now_ts:
            line, used = pace(week["resets_at"], now), week["percent"]
            over = f"OVER the line by {used - line:.1f} points" if used > line else f"under by {line - used:.1f} points"
            parts.append(f"pace: 12%/day line = {line:.1f}% by now, week {over}")
        if old:
            parts.append("STALE (a window older than 30 min; the next session refresh updates it)")
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return "plan: stale, the usage file is unreadable; it is rewritten at the next statusline refresh"
    return "plan: " + " · ".join(parts)


def main() -> int:
    saved = load(usage_path())
    if not saved:
        print("plan: stale, no session has reported yet (the statusline writes it on each refresh)")
        return 0
    print(usage_line(saved, datetime.now().astimezone()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
