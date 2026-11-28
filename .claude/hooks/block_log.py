#!/usr/bin/env python3
"""One JSONL line per command a guard hook refused, for tools/agent/friction.py.

main_guard.py, edit_guard.py and subagent_guard.py call log_block when they exit 2. The line goes to
~/.cache/hart/hooks/blocks.jsonl (HART_BLOCK_LOG names another file) and holds the local time with its offset, the
hook, the rule and the session id:

    {"at": "2026-11-28T12:40:01-05:00", "hook": "main_guard", "rule": "push to main", "session": "0d10..."}

Only a call that Claude Code started is logged: its payload carries a session_id, and a test's payload does not, so
the guard tests leave the log alone. A log that cannot be written changes nothing: the block stands either way.
"""
from __future__ import annotations

import datetime
import json
import os
from collections.abc import Mapping

LOG_ENV = "HART_BLOCK_LOG"
DEFAULT_LOG = os.path.join("~", ".cache", "hart", "hooks", "blocks.jsonl")


def log_path() -> str:
    return os.path.expanduser(os.environ.get(LOG_ENV) or DEFAULT_LOG)


def log_block(payload: Mapping[str, object], hook: str, rule: str) -> bool:
    """Append the line for one block; True when it was written. A payload with no session_id writes nothing."""
    session = payload.get("session_id") if isinstance(payload, Mapping) else None
    if not session:
        return False
    line = {"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "hook": hook, "rule": rule, "session": str(session)}
    path = log_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except OSError:
        return False
    return True
