"""Session registry reads for lead liveness and make takeover: archive/history/wiki/projects/multi-lead.md, process-followups F40."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

TITLES_ENV = "HART_TITLES_DIR"  # why: the tests point the title records at a temporary folder
PROJECTS_ENV = "HART_CLAUDE_PROJECTS"  # why: the tests point the transcript search at a temporary folder
SESSION_ID = re.compile(r"\A[A-Za-z0-9_-]{1,128}\Z")
CLEAR_DEPTH = 20  # why: a bound on the walk; a lead clears a few times a day
HEAD_LINES = 8  # why: the derived-from record is line 3 to 6 of a cleared session's transcript
LINE_BYTES = 65536  # why: a file-history snapshot line can be large; a cut line fails to parse and is skipped


class RegistryError(Exception):
    pass


class Record(NamedTuple):
    title: str
    session: str
    pid: int
    name: str
    at: str

    def ref(self) -> str:
        return self.session[:8]


class Session(NamedTuple):
    pid: int
    id: str
    name: str
    title: str
    entry: dict[str, Any]

    def ids(self) -> list[str]:
        return lineage(self.id)


def projects_dir() -> Path:
    return Path(os.environ.get(PROJECTS_ENV) or Path.home() / ".claude" / "projects")


def head_records(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        with path.open("rb") as f:
            for _ in range(HEAD_LINES):
                line = f.readline(LINE_BYTES)
                if not line:
                    break
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict):
                    out.append(rec)
    except OSError:
        return []
    return out


def cleared_from(session: str, base: Path | None = None) -> str:
    # why: a transcript a /clear starts opens with a derived-from record naming the old id, "via": "clear"
    if not SESSION_ID.match(session):
        return ""
    for path in sorted((base or projects_dir()).glob(f"*/{session}.jsonl")):
        for rec in head_records(path):
            if rec.get("type") != "derived-from" or rec.get("sessionId") != session:
                continue
            srcs = rec.get("sessions")
            for src in srcs if isinstance(srcs, list) else ():
                sid = src.get("id") if isinstance(src, dict) and src.get("via") == "clear" else None
                if isinstance(sid, str) and SESSION_ID.match(sid):
                    return sid
    return ""


def lineage(session: str, base: Path | None = None) -> list[str]:
    # why: a takeover logged under an id the session had before a /clear still names it
    if not session:
        return []
    chain = [session]
    while len(chain) <= CLEAR_DEPTH and (parent := cleared_from(chain[-1], base)) and parent not in chain:
        chain.append(parent)
    return chain


def sessions_dir() -> Path:
    return Path(os.environ.get("HART_SESSIONS_DIR") or Path.home() / ".claude" / "sessions")


def titles_dir(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get(TITLES_ENV) or Path.home() / ".cache" / "hart" / "titles")


def read_record(path: Path) -> Record | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Record(
            str(data["title"]),
            str(data.get("session") or ""),
            int(data["pid"]),
            str(data.get("name") or ""),
            str(data.get("at") or ""),
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def title_records(folder: Path | None = None) -> list[Record]:
    folder = folder or titles_dir()
    found = [read_record(f) for f in sorted(folder.glob("*.json"))] if folder.is_dir() else []
    return [r for r in found if r is not None]


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except PermissionError:  # why: before OSError; ProcessLookupError, an OSError, means no such process
        return True
    except (OSError, OverflowError, ValueError):
        return False
    return True


def sessions(folder: Path | None = None, titles: Path | None = None, strict: bool = False) -> list[Session] | None:
    """Every session in the registry, running or not; None when the registry cannot be read."""
    folder = folder or sessions_dir()
    if not folder.is_dir():
        return None
    try:
        listing = sorted(f for f in folder.iterdir() if f.name.endswith(".json"))
    except OSError:
        return None if strict else []
    named = {r.pid: r.title for r in title_records(titles)}  # why: the pid stays through a /clear, the session id not
    found = []
    for f in listing:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            pid, name, sid = int(data["pid"]), str(data.get("name") or ""), str(data.get("sessionId") or "")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            if strict:
                return None
            continue
        found.append(Session(pid, sid, name.strip(), named.get(pid, ""), data))
    return found


def running_sessions(folder: Path | None = None, strict: bool = False) -> dict[str, int] | None:
    # why: keyed by name and by session id, so a lead renamed after its takeover is found by its event's id
    found = sessions(folder, strict=strict)
    if found is None:
        return None
    # why: and by the ids it had before each /clear, so a takeover logged under one finds it (F40)
    return {key: s.pid for s in found if alive(s.pid) for key in (s.name, *s.ids()) if key}


def find(
    session_id: str, env: Mapping[str, str] | None = None, folder: Path | None = None, titles: Path | None = None
) -> Session:
    """The session a hook runs in, with pid 0 when the registry does not know it."""
    env = os.environ if env is None else env
    pid, titles = env.get("CLAUDE_PID", ""), titles or titles_dir(env)
    found = sessions(folder, titles) or []
    # why: the name lives in the registry under the pid through a /clear; the session id there may still be the old one
    mine = [s for s in found if str(s.pid) == pid] or [s for s in found if session_id and s.id == session_id]
    own = read_record(titles / f"{pid}.json") if pid.isdigit() and not mine else None
    return mine[0] if mine else Session(0, "", "", own.title if own else "", {})


def own_entry(folder: Path | None = None) -> dict[str, Any]:
    pid = os.environ.get("CLAUDE_PID", "")
    if not pid.isdigit():
        raise RegistryError("CLAUDE_PID is not set, so the session's name is unknown; give NAME=<session name>")
    try:
        data = json.loads(((folder or sessions_dir()) / f"{pid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise RegistryError(f"session {pid} not in the registry ({err}); give NAME=<session name>") from err
    if not isinstance(data, dict):
        raise RegistryError(f"session {pid} not in the registry (not a JSON object); give NAME=<session name>")
    return data


def own_name(folder: Path | None = None) -> str:
    name = own_entry(folder).get("name")
    if not isinstance(name, str) or not name.strip():
        raise RegistryError(f"session {os.environ['CLAUDE_PID']} has no name in the registry; give NAME=<session name>")
    return name.strip()


def session_of(name: str, folder: Path | None = None) -> str:
    # why: the registry gives this session's id only, so NAME=<another session> logs no id and is matched by name
    try:
        entry = own_entry(folder)
        mine = own_name(folder)
    except RegistryError:
        return ""
    sid = entry.get("sessionId")
    return sid.strip() if mine == name and isinstance(sid, str) else ""
