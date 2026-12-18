#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

import session_registry

POLL = 15.0  # why: a stat of one file every 15 s costs nothing and wakes the session within a quarter minute
NON_KEY = re.compile(r"[^a-z0-9]+")
AGAIN = "Handle it, then start `make inbox-wait ROLE={key}` again as a background shell."


def inbox_dir(base: Path | None = None) -> Path:
    return (base or Path(os.environ.get("HART_CACHE") or Path.home() / ".cache" / "hart")) / "inbox"


def slug(name: str) -> str:
    # why: the one place a session or role name becomes an inbox file name; never raises, so an odd name cannot stop a run
    return NON_KEY.sub("-", str(name).lower()).strip("-")[:64].strip("-") or "unnamed"


def check_key(key: str) -> str:
    return slug(key)


def append(key: str, line: str, base: Path | None = None) -> None:
    folder = inbox_dir(base)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / check_key(key)).open("a", encoding="utf-8") as out:
        out.write(" ".join(line.split()) + "\n")


def lines_of(key: str, base: Path | None = None) -> list[str]:
    try:
        return (inbox_dir(base) / check_key(key)).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def read_count(key: str, base: Path | None = None) -> int:
    try:
        return int((inbox_dir(base) / f"{check_key(key)}.read").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def unread(key: str, base: Path | None = None) -> list[str]:
    return lines_of(key, base)[read_count(key, base) :]


def take(key: str, base: Path | None = None) -> list[str]:
    # why: the count of lines read, not the file size, so a line appended during the read stays unread
    lines = lines_of(key, base)
    seen = read_count(key, base)
    (inbox_dir(base) / f"{check_key(key)}.read").write_text(str(len(lines)), encoding="utf-8")
    return lines[seen:]


def waiter_path(key: str, base: Path | None = None) -> Path:
    return inbox_dir(base) / f"{check_key(key)}.waiting"


def waiting(key: str, base: Path | None = None, alive: Callable[[int], bool] | None = None) -> bool:
    try:
        pid = int(waiter_path(key, base).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    return (alive or session_registry.alive)(pid)


def wait(
    key: str,
    base: Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
    polls: int | None = None,
) -> list[str]:
    path = waiter_path(key, base)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(os.getpid()), encoding="utf-8")
    try:
        left = polls
        while not unread(key, base):
            if left is not None:
                left -= 1
                if left < 0:
                    return []
            sleep(POLL)
        return take(key, base)
    finally:
        path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="wait for session-watch alerts in a role's inbox (make inbox-wait)")
    ap.add_argument("--role", required=True, help="desk, superintendent, or a session name such as hart-5e")
    args = ap.parse_args(argv)
    got = wait(args.role)
    print("\n".join(got))
    print(AGAIN.format(key=slug(args.role)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
