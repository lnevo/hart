"""The Sessions table's rows: archive/history/wiki/projects/clear-session.md, lane C2."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import session_registry

STALE = timedelta(hours=2)  # why: an older reading is a dead or idle session
SHORT_NAME = re.compile(r"\Ahart-[0-9a-z]+\Z")
UNTITLED = "untitled"  # why: the name of a session no registry or title record knows; never a bare id
LIVE = object()  # why: build's default reads the registry; None means no registry here, so the age alone decides


def names(sessions: Path | None = None, titles: Path | None = None) -> dict[str, str]:
    # why: the make tab title, else a hart-xx registry name; the registry's automatic summary is never shown publicly
    # why: under every id the session had, so a job or a reading from before a /clear still finds it
    found = session_registry.sessions(sessions, titles) or ()
    shown = ((s, s.title or (s.name if SHORT_NAME.match(s.name) else "")) for s in found)
    out = {sid: name for s, name in shown if name for sid in s.ids()}
    return out | {r.session: r.title for r in session_registry.title_records(titles) if r.session and r.title}


def build(
    evs: list[dict[str, Any]], now: datetime, known: dict[str, str] | None = None, live: Any = LIVE
) -> list[dict[str, Any]]:
    known = names() if known is None else known
    live = session_registry.running_sessions() if live is LIVE else live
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
    rows: list[dict[str, Any]] = []
    seen: set[int] = set()  # why: by process, so a session that was cleared is listed once
    for sid, (when, ev) in sorted(latest.items(), key=lambda e: e[1][0], reverse=True):
        ids = [sid, *(i for i in ev.get("lineage") or () if isinstance(i, str))]
        pid = next((live[i] for i in ids if i in live), None) if live is not None else None
        if sid in cleared or now - when > STALE or (live is not None and (pid is None or pid in seen)):
            continue  # why: a closed session's process is gone from the registry (desk, 14:05)
        name = next((known[i] for i in ids if i in known), UNTITLED)
        projects = [p for p in ev.get("projects") or () if isinstance(p, str) and p]
        model = ev.get("model") if isinstance(ev.get("model"), str) else ""
        rows.append(
            {
                "session": sid,
                "name": name,
                "model": model,
                "projects": projects,
                "context": ev["context"],
                "at": ev["at"],
            }
        )
        if pid is not None:
            seen.add(pid)
    for sid, name in known.items():  # why: a running session with no fresh reading is listed, with context null
        if live is not None and sid in live and live[sid] not in seen and name != UNTITLED:
            seen.add(live[sid])
            rows.append({"session": sid, "name": name, "model": "", "projects": [], "context": None, "at": ""})
    return sorted(rows, key=lambda r: (r["name"].casefold(), r["session"]))
