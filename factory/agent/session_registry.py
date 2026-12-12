"""Session registry reads for lead liveness and make takeover: wiki/projects/multi-lead.md, its retro."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


class RegistryError(Exception):
    pass


def sessions_dir() -> Path:
    return Path(os.environ.get("HART_SESSIONS_DIR") or Path.home() / ".claude" / "sessions")


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except PermissionError:  # why: before OSError; ProcessLookupError, an OSError, means no such process
        return True
    except (OSError, OverflowError, ValueError):
        return False
    return True


def running_sessions(folder: Path | None = None) -> dict[str, int] | None:
    # why: keyed by name and by session id, so a lead renamed after its takeover is found by its event's id
    folder = folder or sessions_dir()
    if not folder.is_dir():
        return None
    found = {}
    for f in folder.glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            pid, name, sid = int(data["pid"]), str(data.get("name") or ""), str(data.get("sessionId") or "")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if alive(pid):
            found.update({key: pid for key in (name, sid) if key})
    return found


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
