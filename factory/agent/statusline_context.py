#!/usr/bin/env hart-python
"""Claude Code statusline line plus each lead's context % for the portal: lane F32 of wiki/projects/process-followups.md."""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TextIO

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status", root=hartlib.root.find_root(__file__))
import events  # noqa: E402
import model_pools  # noqa: E402
import plan_usage  # noqa: E402
import session_registry  # noqa: E402
import session_spend  # noqa: E402

UNREADABLE = "statusline: no data"
STEP = 5  # why: the owner's throttle: a new reading only when it moved this many points
EVERY = timedelta(minutes=10)  # why: or when this long passed since the last one
SOURCE = "statusline"  # why: factory/status/work.py keeps a lane's blocker through a note a tool posted
TEXT = "lead context"  # why: the text the leads' own make note CONTEXT= readings carry
MARK = b'"coordinator"'
ANY = "*"  # why: the state key of the session's own reading, beside one key per led project
SESSION = re.compile(r"\A[A-Za-z0-9_-]{1,128}\Z")


@dataclass(frozen=True)
class Reading:
    pct: int
    at: datetime


def rounded(value: Any) -> int | None:
    # why: jq's round is half away from zero; Python's round() rounds half to even
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return int(math.floor(abs(value) + 0.5)) * (-1 if value < 0 else 1)


def field(data: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def status_line(data: dict[str, Any]) -> str:
    parts: list[str] = []
    model = field(data, "model", "display_name")
    if model is not None and model is not False:
        parts.append(str(model))
    folder = field(data, "workspace", "current_dir")
    folder = folder if folder is not None and folder is not False else data.get("cwd")
    if isinstance(folder, str):
        parts.append(folder.split("/")[-1])
    for label, keys in (
        ("ctx", ("context_window", "used_percentage")),
        ("5h", ("rate_limits", "five_hour", "used_percentage")),
        ("7d", ("rate_limits", "seven_day", "used_percentage")),
        ("spend", ("rate_limits", "spend_limit", "used_percentage")),
    ):
        pct = rounded(field(data, *keys))
        if pct is not None:
            parts.append(f"{label} {pct}%")
    return " | ".join(parts)


def state_dir() -> Path:
    return model_pools.stamp_path().parent


def coordinator_events(folder: Path) -> list[dict[str, Any]]:
    # why: events.read parses line by line in Python; a byte search per day file keeps the whole log under 10 ms
    out: list[dict[str, Any]] = []
    for day in sorted(folder.glob("*.jsonl")) if folder.is_dir() else ():
        data = day.read_bytes()
        if MARK not in data:
            continue
        for line in data.splitlines():
            if MARK not in line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if isinstance(ev, dict) and ev.get("kind") == "coordinator":
                out.append(ev)
    return out


def led_projects(session: str, evs: list[dict[str, Any]], ids: list[str] | None = None) -> dict[str, datetime]:
    # why: ids are the session's lineage (session_registry.lineage); the latest takeover of a project still wins
    mine = set(ids or [session])
    latest: dict[str, tuple[datetime, str]] = {}
    for ev in evs:
        project = ev.get("project")
        try:
            at = datetime.fromisoformat(str(ev.get("at")))
        except ValueError:
            continue
        if not isinstance(project, str) or not project or at.tzinfo is None:
            continue
        if project not in latest or at >= latest[project][0]:
            latest[project] = (at, str(ev.get("session") or ""))
    return {p: at for p, (at, sid) in latest.items() if sid in mine}


def load_state(path: Path) -> dict[str, Reading]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, Reading] = {}
    for project, entry in raw.items() if isinstance(raw, dict) else ():
        try:
            out[project] = Reading(int(entry["pct"]), datetime.fromisoformat(entry["at"]))
        except (TypeError, KeyError, ValueError):
            continue
    return out


def save_state(path: Path, state: dict[str, Reading]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({p: {"pct": r.pct, "at": r.at.isoformat()} for p, r in state.items()}), encoding="utf-8")
    os.replace(tmp, path)


def due(last: Reading | None, pct: int, now: datetime, took_at: datetime) -> bool:
    if (
        last is None or last.at < took_at
    ):  # why: a takeover clears the portal's reading (factory/status/lead_context.py)
        return True
    return abs(pct - last.pct) >= STEP or now - last.at >= EVERY


def record(data: dict[str, Any], now: datetime) -> list[str]:
    session, pct = data.get("session_id"), rounded(field(data, "context_window", "used_percentage"))
    if not isinstance(session, str) or not SESSION.match(session) or pct is None or not 0 <= pct <= 100:
        return []
    if os.environ.get("HART_EVENTS_DIR") == "off":
        return []
    evs = coordinator_events(events.events_dir())
    ids = session_registry.lineage(session)
    led = led_projects(session, evs, ids) if evs else {}
    path = state_dir() / f"{session}.json"
    state = load_state(path)
    wrote = []
    for project, took_at in sorted(led.items()):
        if due(state.get(project), pct, now, took_at):
            events.append("note", TEXT, at=now, project=project, context=pct, source=SOURCE)
            state[project] = Reading(pct, now)
            wrote.append(project)
    if due(
        state.get(ANY), pct, now, datetime.min.replace(tzinfo=now.tzinfo)
    ):  # why: every session, lead or not; the desk and one-offs post nothing else
        model = field(data, "model", "display_name")
        events.append(
            "context",
            "",
            at=now,
            session=session,
            lineage=ids[1:],
            projects=sorted(led),
            context=pct,
            model=model if isinstance(model, str) else None,
        )
        state[ANY] = Reading(pct, now)
    if wrote or state.get(ANY) == Reading(pct, now):
        save_state(path, {p: r for p, r in state.items() if p in led or p == ANY})
    return wrote


def main(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
    try:
        data = json.loads(stdin.read())
    except (OSError, ValueError, UnicodeDecodeError):
        data = None
    if not isinstance(data, dict):
        print(UNREADABLE, file=stdout)
        return 0
    try:
        print(status_line(data), file=stdout)
        stdout.flush()
    except (OSError, ValueError, TypeError):
        return 0
    now = datetime.now().astimezone().replace(microsecond=0)
    if os.environ.get("HART_EVENTS_DIR") != "off":
        try:
            weekly = ("rate_limits", "seven_day")
            model_pools.capture(
                model_pools.stamp_path(),
                field(data, *weekly, "used_percentage"),
                field(data, *weekly, "resets_at"),
                now,
            )
        except OSError:
            pass
        with contextlib.suppress(
            Exception
        ):  # why: make capacity reads this file; the statusline never fails on writing it
            plan_usage.save(plan_usage.usage_path(), data, data.get("session_id"), now)
        with contextlib.suppress(Exception):  # why: the spend record is a side effect; the statusline never fails on it
            session_spend.record(data, now)
    try:
        record(data, now)
    except Exception:  # noqa: BLE001  # why: the portal reading is a side effect; the statusline never fails on it
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
