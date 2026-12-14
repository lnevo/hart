from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import session_registry

CONTROL = re.compile(r"[\x00-\x1f\x7f]")
DONE_TITLE = "done - clear me"
NEW_TITLE = "new session"
SHARED = (DONE_TITLE, NEW_TITLE)  # why: several sessions may wait to be cleared at once
DONE_REMINDER = "Before clearing: list your background tasks and stop or hand off by name every one still running."
RESTART_NOTE = (
    "A session started before CLAUDE_CODE_DISABLE_TERMINAL_TITLE was set loses its tab title to Claude Code's own: "
    "it needs /exit and a restart (/clear is not enough)."
)
TITLES_ENV = "HART_TITLES_DIR"  # why: the tests point the records at a temporary folder


class TitleTaken(Exception):
    pass


class Record(NamedTuple):
    title: str
    session: str
    pid: int
    name: str
    at: str

    def ref(self) -> str:
        return self.session[:8]


def session_tty(env: Mapping[str, str] | None = None) -> str:
    pid = (os.environ if env is None else env).get("CLAUDE_PID", "").strip()
    if not pid.isdigit():
        return ""
    try:
        out = subprocess.run(["ps", "-o", "tty=", "-p", pid], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    tty = out.strip()
    return "" if not tty or tty.startswith("?") else f"/dev/{tty}"


def clean(title: str) -> str:
    return CONTROL.sub(" ", title).strip()[:80]


def sequence(title: str) -> str:
    return f"\033]1;{clean(title)}\007"


def set_title(title: str, env: Mapping[str, str] | None = None) -> bool:
    tty = session_tty(env)
    if not tty or not title.strip():
        return False
    try:
        with open(tty, "w", encoding="utf-8") as out:
            out.write(sequence(title))
    except OSError:
        return False
    return True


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


def registry_name(pid: int, registry: Path | None = None) -> str:
    try:
        data = json.loads(((registry or session_registry.sessions_dir()) / f"{pid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    name = data.get("name") if isinstance(data, dict) else None
    return name.strip() if isinstance(name, str) else ""


def live_records(folder: Path | None = None, registry: Path | None = None) -> list[Record]:
    # why: a record whose pid is gone is stale; it is removed so a later session may take the title
    out = []
    folder = folder or titles_dir()
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        rec = read_record(path)
        if rec is None or not session_registry.alive(rec.pid):
            with contextlib.suppress(OSError):  # why: a read; a record left in place is still skipped
                path.unlink(missing_ok=True)
            continue
        out.append(rec._replace(name=registry_name(rec.pid, registry) or rec.name))  # why: /rename after make tab
    return out


def held_by(title: str, pid: int, records: list[Record]) -> Record | None:
    key = title.casefold()
    if key in SHARED:
        return None
    return next((r for r in records if r.pid != pid and r.title.casefold() == key), None)


def free_title(title: str, pid: int, records: list[Record]) -> str:
    n, found = 1, clean(title)
    while held_by(found, pid, records):
        n += 1
        found = f"{clean(title)} {n}"
    return found


def claim(title: str, env: Mapping[str, str] | None = None, registry: Path | None = None) -> Record | None:
    env = os.environ if env is None else env
    pid_text, title = env.get("CLAUDE_PID", "").strip(), clean(title)
    if not pid_text.isdigit() or not title:
        return None
    folder, pid = titles_dir(env), int(pid_text)
    records = live_records(folder, registry)
    if other := held_by(title, pid, records):
        who = other.name or "unnamed"
        raise TitleTaken(
            f'"{title}" is the tab title of another running session, {who} [{other.ref()}] (pid {other.pid}); '
            f'pick another, e.g. make tab TITLE="{free_title(title, pid, records)}"'
        )
    session = env.get("CLAUDE_CODE_SESSION_ID", "")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    rec = Record(title, session, pid, registry_name(pid, registry), now)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f".{pid}.tmp"
    tmp.write_text(json.dumps(rec._asdict()), encoding="utf-8")
    os.replace(tmp, folder / f"{pid}.json")
    return rec


def forget(env: Mapping[str, str] | None = None) -> None:
    env = os.environ if env is None else env
    pid = env.get("CLAUDE_PID", "").strip()
    if pid.isdigit():
        (titles_dir(env) / f"{pid}.json").unlink(missing_ok=True)


def find(key: str, records: list[Record]) -> Record | None:
    return next((r for r in records if key and key in (r.title, r.name, r.session)), None)


def label(key: str, address: bool = False, records: list[Record] | None = None) -> str:
    rec = find(key, live_records() if records is None else records)
    if rec is None:
        return key
    return f"{rec.title} [{rec.ref()}]" if address and rec.session else rec.title


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=f"set this session's tab title, the name the owner reads; one title per running session. {RESTART_NOTE}"
    )
    ap.add_argument("title")
    args = ap.parse_args(argv)
    try:
        claim(args.title)
    except TitleTaken as err:
        print(f"make tab: {err}", file=sys.stderr)
        return 1
    except OSError as err:
        print(f"make tab: the title record was not written ({err}); the tab is set", file=sys.stderr)
    if args.title == DONE_TITLE:
        print(DONE_REMINDER)
    set_title(args.title)
    return 0


if __name__ == "__main__":
    sys.exit(main())
