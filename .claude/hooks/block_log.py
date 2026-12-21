#!/usr/bin/env hart-python
"""The guard hooks' refusal message and block log, for factory/agent/friction.py.

main_guard.py, edit_guard.py and subagent_guard.py refuse through `refuse`: each hook's RULES table maps a rule id to
a Rule (why it blocks, the command to run instead). The message is `BLOCKED [id] <command>`, the why, `Do instead:
...` and VARIANT; a second block on the same rule in the same session within REPEAT_WINDOW seconds leads with a
line saying to stop. The log line goes to ~/.cache/hart/hooks/blocks.jsonl (HART_BLOCK_LOG names another file) and
holds the local time with its offset, the hook, the rule id, the session id and the command's first COMMAND_CHARS
characters with secrets redacted.

Only a call Claude Code started (a session_id) is logged; the file is appended to, never trimmed. A rule blocks only
when guards.toml has a row for its id; an unlisted id prints one line and passes; an unreadable registry blocks.
went_on: the next Bash call allowed within WENT_ON_WINDOW s of a block adds a row to went_on.jsonl.
"""

from __future__ import annotations

import datetime
import functools
import json
import os
import re
import sys
import tomllib
from collections.abc import Callable, Mapping
from typing import NamedTuple

LOG_ENV = "HART_BLOCK_LOG"
DEFAULT_LOG = os.path.join("~", ".cache", "hart", "hooks", "blocks.jsonl")
REGISTRY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "guards.toml")
WENT_ON_NAME = "went_on.jsonl"
WENT_ON_WINDOW = 300
WENT_ON_TAIL = 65536
COMMAND_CHARS = 1000
SHOWN_CHARS = 120
REPEAT_WINDOW = 600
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
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except Exception:  # noqa: BLE001 - a broken log must never turn a block into an allow
        return False
    return True


@functools.cache
def registry(path: str = REGISTRY) -> Mapping[str, Mapping[str, object]]:
    with open(path, "rb") as f:
        rows = tomllib.load(f).get("guard", [])
    return {str(row["id"]): row for row in rows}


def went_on_path() -> str:
    return os.path.join(os.path.dirname(log_path()), WENT_ON_NAME)


def act_keys(text: str) -> set[tuple[str, str]]:
    # why: went on means the same act ran after all (program and first operand), not just any next call such as ls
    import acts  # noqa: PLC0415 - why: only a session with a fresh block parses here

    keys = set()
    for cmd in acts.commands(text):
        rest = [w for w in cmd.words[1:] if not w.startswith("-")]
        if acts.program(cmd):
            keys.add((acts.program(cmd), rest[0] if rest else ""))
    return keys


def went_on(payload: object, command: str) -> bool:
    # why: the same command is skipped: a hook running beside main_guard may block the call main_guard allows
    try:
        session = session_of(payload)
        if not session:
            return False
        now = datetime.datetime.now().astimezone()
        last = next((r for r in reversed(tail_rows(log_path(), WENT_ON_TAIL)) if r.get("session") == session), None)
        if not last or last.get("command") == redact(command)[:COMMAND_CHARS]:
            return False
        age = age_of(last, now)
        if age is None or not 0 <= age <= WENT_ON_WINDOW:
            return False
        if not act_keys(str(last.get("command") or "")) & act_keys(command):
            return False
        path = went_on_path()
        if any(r.get("session") == session and r.get("block_at") == last["at"] for r in tail_rows(path, WENT_ON_TAIL)):
            return False
        row = {"at": now.isoformat(timespec="seconds"), "session": session, "after": last.get("rule"),
               "hook": last.get("hook"), "block_at": last["at"]}  # fmt: skip
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:  # noqa: BLE001 - why: a report row never changes what the hook decided
        return False
    return True


def listed(rule_id: str, hook: str) -> bool:
    # why: an unreadable registry counts as listed, so refuse blocks (fails closed)
    try:
        if rule_id in registry():
            return True
    except Exception:  # noqa: BLE001
        return True
    print(f"{hook}: rule {rule_id} has no row in .claude/hooks/guards.toml, so it does not block", file=sys.stderr)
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
