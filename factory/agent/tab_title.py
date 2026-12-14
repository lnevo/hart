from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Mapping

CONTROL = re.compile(r"[\x00-\x1f\x7f]")
DONE_TITLE = "done - clear me"
DONE_REMINDER = "Before clearing: list your background tasks and stop or hand off by name every one still running."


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


def sequence(title: str) -> str:
    return f"\033]1;{CONTROL.sub(' ', title).strip()[:80]}\007"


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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="set this session's tab title")
    ap.add_argument("title")
    args = ap.parse_args(argv)
    if args.title == DONE_TITLE:
        print(DONE_REMINDER)
    set_title(args.title)
    return 0


if __name__ == "__main__":
    sys.exit(main())
