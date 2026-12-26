#!/usr/bin/env hart-python
"""The guard hooks' refusal message and block log; factory/status/work.py reads the log for the portal.

main_guard.py, edit_guard.py and subagent_guard.py refuse through `refuse`: each hook's RULES table maps a rule id to
a Rule (why it blocks, the command to run instead). The message is `BLOCKED [id] <command>`, the why, `Do instead:
...` and VARIANT; a second block on the same rule in the same session within REPEAT_WINDOW seconds leads with a
line saying to stop. The log line goes to ~/.cache/hart/hooks/blocks.jsonl (HART_BLOCK_LOG names another file) and
holds the local time with its offset, the hook, the rule id, the session id and the command's first COMMAND_CHARS
characters with secrets redacted.

Only a call Claude Code started (a session_id) is logged. A session start (worktree_sweep.py) calls `prune`, which drops
the rows older than KEEP_DAYS; no append waits for it and none is lost (`append`). A rule blocks only when guards.json
has a row for its id; an unlisted id prints one line and passes; an unreadable registry blocks.
"""

from __future__ import annotations

import datetime
import functools
import json
import os
import re
import sys
import tempfile
from collections.abc import Callable, Mapping
from typing import NamedTuple

LOG_ENV = "HART_BLOCK_LOG"
DEFAULT_LOG = os.path.join("~", ".cache", "hart", "hooks", "blocks.jsonl")
REGISTRY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "guards.json")
COMMAND_CHARS = 1000
SHOWN_CHARS = 120
REPEAT_WINDOW = 600
KEEP_DAYS = 30
TAIL_BYTES = 262144  # why: a row holds up to COMMAND_CHARS of command; the tail must reach back REPEAT_WINDOW
VARIANT = "A variant of this command is blocked the same way."
NO_WORKAROUND = (
    "If this blocks legitimate work, report it and stop; never rebuild the command or wrap it in a script to get "
    "around a guard."
)
SECRET = re.compile(
    r"gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)"
    r"|(?i:bearer)\s+\S+|(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"
    r"|(?i:--(?:token|password|secret|api-key))\s+\S+"
    r"|(?i:(?:token|secret|passw(?:or)?d|api[_-]?key|credential)s?\w*)\s*[=:]\s*['\"]?[^\s'\"]+",
    re.S,
)


class Rule(NamedTuple):
    why: str
    instead: str


class Guard(NamedTuple):
    hook: str
    rules: Mapping[str, Rule]


def log_path() -> str:
    return os.path.expanduser(os.environ.get(LOG_ENV) or DEFAULT_LOG)


def redact(text: str) -> str:
    return SECRET.sub("[redacted]", text)


def tail_rows(path: str, size: int) -> list[dict]:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - size))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def age_of(row: Mapping[str, object], now: datetime.datetime) -> float | None:
    try:
        return (now - datetime.datetime.fromisoformat(str(row["at"]))).total_seconds()
    except (ValueError, TypeError, KeyError):
        return None


def append(path: str, rows: bytes) -> None:
    # why: prune replaces the file, then carries over what the old one got meanwhile; a row that may have come after
    # why: that is written again to the new file, so a row can stand twice but is never lost
    while True:
        with open(path, "ab") as f:
            f.write(rows)
            f.flush()
            if os.path.samestat(os.fstat(f.fileno()), os.stat(path)):
                return


def age_in(line: bytes, now: datetime.datetime) -> float | None:
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return age_of(row, now) if isinstance(row, dict) else None


def prune(now: datetime.datetime | None = None) -> int:
    """Drop the rows older than KEEP_DAYS and return how many went; a row that cannot be dated stays. The first dated
    row is the oldest, so a log with nothing to drop costs one line's read. One prune runs at a time."""
    now = now or datetime.datetime.now().astimezone()
    path = os.path.realpath(log_path())
    if not os.path.isfile(path):
        return 0
    with open(path, "rb") as f:
        try:
            import fcntl  # why: native Windows has no fcntl; the log is not trimmed there

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (ImportError, OSError):
            return 0
        oldest = next((age for line in f if (age := age_in(line, now)) is not None), 0)
        if oldest <= KEEP_DAYS * 86400 or not os.path.samestat(os.fstat(f.fileno()), os.stat(path)):
            return 0
        f.seek(0)
        rows = f.read().splitlines(keepends=True)
        kept = [row for row in rows if (age_in(row, now) or 0) <= KEEP_DAYS * 86400]
        handle, new = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".blocks-")
        try:
            with open(handle, "wb") as out:
                out.writelines(kept)
            os.chmod(new, os.fstat(f.fileno()).st_mode & 0o777)
            os.replace(new, path)
        except BaseException:
            os.unlink(new)
            raise
        if late := f.read():
            append(path, late)
    return len(rows) - len(kept)


def last_block_age(session: str, hook: str, rule: str, now: datetime.datetime) -> int | None:
    for row in reversed(tail_rows(log_path(), TAIL_BYTES)):
        if (row.get("session"), row.get("hook"), row.get("rule")) != (session, hook, rule):
            continue
        age = age_of(row, now)
        if age is None:
            continue
        return int(age) if 0 <= age <= REPEAT_WINDOW else None
    return None


def message(rule_id: str, command: str, why: str, instead: str, repeat: int | None = None) -> str:
    shown = redact(" ".join(command.split()))[:SHOWN_CHARS]
    lines = (
        [f"Second block on this rule in {repeat} s. Stop and run the Do instead line."] if repeat is not None else []
    )
    lines += [f"BLOCKED [{rule_id}] {shown}", why, f"Do instead: {instead}", VARIANT, NO_WORKAROUND]
    return "\n".join(lines)


def session_of(payload: object) -> str:
    session = payload.get("session_id") if isinstance(payload, Mapping) else None
    return str(session) if session else ""


def log_block(payload: object, hook: str, rule: Callable[[], str], command: str = "") -> bool:
    """Append the line for one block, naming it by `rule()`; True when it was written. A payload with no session_id
    writes nothing. Never raises: the hook returns 2 after it whatever happens here."""
    try:
        session = session_of(payload)
        if not session:
            return False
        line = {
            "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "hook": hook,
            "rule": rule(),
            "session": session,
            "command": redact(command)[:COMMAND_CHARS],
        }
        path = log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        append(path, (json.dumps(line) + "\n").encode())
    except Exception:  # noqa: BLE001 - a broken log must never turn a block into an allow
        return False
    return True


@functools.cache
def registry(path: str = REGISTRY) -> Mapping[str, Mapping[str, object]]:
    with open(path, "rb") as f:
        rows = json.load(f).get("guard", [])
    return {str(row["id"]): row for row in rows}


def listed(rule_id: str, hook: str) -> bool:
    # why: an unreadable registry counts as listed, so refuse blocks (fails closed)
    try:
        if rule_id in registry():
            return True
    except Exception:  # noqa: BLE001
        return True
    print(f"{hook}: rule {rule_id} has no row in .claude/hooks/guards.json, so it does not block", file=sys.stderr)
    return False


def refuse(payload: object, guard: Guard, rule_id: str, command: str, why: str = "") -> int:
    if not listed(rule_id, guard.hook):
        return 0
    try:
        rule = guard.rules[rule_id]
        session = session_of(payload)
        repeat = last_block_age(session, guard.hook, rule_id, datetime.datetime.now().astimezone()) if session else None
        text = message(rule_id, command, why or rule.why, rule.instead, repeat)
    except Exception as err:  # noqa: BLE001 - a broken message must still block
        text = f"BLOCKED [{rule_id}] {redact(command)[:SHOWN_CHARS]}\n{why or err!r}\n{VARIANT}\n{NO_WORKAROUND}"
    print(text, file=sys.stderr)
    log_block(payload, guard.hook, lambda: rule_id, command)
    return 2
