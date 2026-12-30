"""The one hand-over order near the context limit, and the small file helpers other scripts import."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

HANDOFF = 70  # why: ladder.md: the one step; below it a session hears nothing about its context
REARM = (
    10  # why: the step is said again only after the reading fell this far under it, so a 70-69-70 wobble stays quiet
)
FRESH = timedelta(minutes=30)
SESSION = re.compile(r"\A[A-Za-z0-9_-]{1,128}\Z")


def base_dir() -> Path:
    return Path(os.environ.get("HART_CACHE") or Path.home() / ".cache" / "hart")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_dict(path: Path) -> dict[str, Any]:
    data = read_json(path)
    return data if isinstance(data, dict) else {}


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def parse_at(text: Any) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return at if at.tzinfo else None


def reading(session: str, now: datetime, base: Path | None = None) -> int | None:
    # why: a reading nobody rewrote for FRESH belongs to a session that stopped, so no gauge
    if not SESSION.match(session):
        return None
    entry = read_dict((base or base_dir()) / "statusline" / f"{session}.json").get("*")
    if not isinstance(entry, dict) or not isinstance(entry.get("pct"), int):
        return None
    at = parse_at(entry.get("at"))
    return entry["pct"] if at and now - at <= FRESH else None


def handover_order(session: str, now: datetime, base: Path | None = None) -> str:
    base = base or base_dir()
    pct = reading(session, now, base)
    if pct is None:
        return ""
    path = base / "context-monitor" / f"{session}.json"
    told = read_dict(path).get("told") is True
    if pct < HANDOFF:
        if told and pct <= HANDOFF - REARM:  # why: a compact kept the session id; the next climb is told again
            write_text_atomic(path, json.dumps({"told": False}))
        return ""
    if told:
        return ""
    write_text_atomic(path, json.dumps({"told": True}))
    return (
        f"Context is {pct}% ({HANDOFF}% or more): finish the step in hand, launch nothing new, stop what runs, then "
        "write the handover and run make clear-self HANDOVER=<file> TASKS=closed as the last action of the turn "
        "(.claude/skills/session-lifecycle/ladder.md)."
    )
