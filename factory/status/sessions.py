"""The Sessions table's data (wiki/projects/clear-session.md, lane C2): the latest context reading of each live Claude session.

Readings are the `context` events factory/agent/statusline_context.py appends. A session's name is its registry name
(~/.claude/sessions) or its tab title record (~/.cache/hart/titles); with neither it is the first 8 characters of its id."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import session_registry
import tab_title

STALE = timedelta(hours=2)  # why: an older reading is a dead or idle session
SHORT = 8  # why: the name of a session no registry or title record knows


def names(sessions: Path | None = None, titles: Path | None = None) -> dict[str, str]:
    """Session id (and every id before a /clear) to its name, the registry first."""
    out: dict[str, str] = {}
    folder = sessions or session_registry.sessions_dir()
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            sid, name = str(data.get("sessionId") or ""), str(data.get("name") or "").strip()
        except (OSError, ValueError, AttributeError):
            continue
        if sid and name:
            out[sid] = name
    folder = titles or tab_title.titles_dir()
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        rec = tab_title.read_record(f)
        if rec is not None and rec.session and rec.session not in out and (rec.name or rec.title):
            out[rec.session] = rec.name or rec.title
    return out


def build(
    evs: list[dict[str, Any]], now: datetime, known: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """One row per session with a reading under STALE old: {session, name, projects, context, at}, by name."""
    known = names() if known is None else known
    latest: dict[str, tuple[datetime, dict[str, Any]]] = {}
    for ev in evs:
        pct, sid = ev.get("context"), ev.get("session")
        if ev.get("kind") != "context" or type(pct) is not int or not 0 <= pct <= 100 or not isinstance(sid, str):
            continue
        try:
            when = datetime.fromisoformat(str(ev.get("at")))
        except ValueError:
            continue
        if sid and when.tzinfo and (sid not in latest or when >= latest[sid][0]):
            latest[sid] = (when, ev)
    cleared = {  # why: an id in a newer event's lineage was cleared into that session
        old
        for when, ev in latest.values()
        for old in ev.get("lineage") or ()
        if old in latest and latest[old][0] < when
    }
    rows = []
    for sid, (when, ev) in latest.items():
        if sid in cleared or now - when > STALE:
            continue
        ids = [sid, *(i for i in ev.get("lineage") or () if isinstance(i, str))]
        name = next((known[i] for i in ids if i in known), sid[:SHORT])
        projects = [p for p in ev.get("projects") or () if isinstance(p, str) and p]
        rows.append({"session": sid, "name": name, "projects": projects, "context": ev["context"], "at": ev["at"]})
    return sorted(rows, key=lambda r: (r["name"].casefold(), r["session"]))
