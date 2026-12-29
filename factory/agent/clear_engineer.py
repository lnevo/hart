#!/usr/bin/env hart-python
"""make clear-engineer, clears a cloud or Windows Engineer: .claude/skills/cloud-engineer/SKILL.md"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")

import engineer  # noqa: E402
from clear_session import Refused, input_empty  # noqa: E402

Run = Callable[..., Any]
ROOT = hartlib.root.REPO_ROOT
IDS = Path.home() / ".cache/hart/engineers.json"
SESSION = re.compile(r"session_[A-Za-z0-9]+")
NO_JOB = re.compile(r"(?:- )?Open jobs: none\.?")
# why: the route of tools/hosts/win_run.sh
ROUTE = (
    'source tools/env/load_env.sh && exec ssh -o ConnectTimeout=8 -o LogLevel=ERROR -p "${HART_WIN_SSH_PORT:-2222}"'
    ' "${HART_WIN_SSH:?}" "wsl.exe -d ${HART_WIN_WSL_DISTRO:-Ubuntu-24.04} -- bash -s"'
)
SAID_NO = 4  # why: the remote script's own exit code; ssh's is 255
LOOK = """set -eu
pane=winengineer:0.0 notes="$HOME/windows-engineer-handover.md"
if [ -s "$notes" ] && [ "$(stat -c %Y "$notes")" -ge SINCE ]; then :; else exit 4; fi
"""
TYPE = """if tmux capture-pane -p -t $pane | grep -q 'esc to interrupt'; then exit 4; fi
tmux send-keys -t $pane C-u; sleep 1
tmux send-keys -t $pane -l /clear; sleep 1
tmux send-keys -t $pane Enter; sleep 12
"""
SHOW = "tmux capture-pane -e -p -t $pane\n"
DIM = re.compile(r"\x1b\[(?:0;)?2m(?:\x1b\[[34]8;[\d;]*m)*[^\x1b]*")  # why: a dim suggestion is not typed text
STYLE = re.compile(r"\x1b\[[\d;]*m")


def check_notes(name: str, now: datetime, run: Run) -> int:
    # why: returns the notes' time, which the Windows handover may not be older than
    if (got := engineer.ask(run)) is None or not (note := got[1].get(name)):
        raise Refused(f"the notes of {name} could not be read")
    line = engineer.reading(note, now)
    if line is None or line[1]["name"] != name:
        raise Refused("line 1 of its NOTES.md is not its Context line of the last 24 hours")
    if not any(NO_JOB.fullmatch(s.strip()) for s in note["body"].splitlines()):
        raise Refused('its NOTES.md has no line "Open jobs: none"')
    for c in got[0]:
        if (c["author"] or {}).get("login") != engineer.OWNER or c["updatedAt"] <= note["updatedAt"]:
            continue
        first = c["body"].split("\n", 1)[0]
        if name in first and not first.startswith("Context:"):
            raise Refused(f"PR #2780 has a newer brief or result than its notes: {first[:80]!r}")
    return int(datetime.fromisoformat(note["updatedAt"]).timestamp())


def windows(script: str, run: Run) -> str:
    flag = run([str(ROOT / "tools/hosts/operating.sh"), "status"], capture_output=True, text=True)
    if flag.returncode != 1:  # why: 1 is clear; anything else counts as set (R74)
        raise Refused("the operating flag is set or unreadable; wait until the holder is done (R74)")
    try:
        done = run(["bash", "-c", ROUTE], input=script, capture_output=True, text=True, timeout=60, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as err:
        raise Refused(f"no answer from the Windows box ({type(err).__name__})") from err
    if done.returncode == SAID_NO:
        raise Refused("it is busy, or its handover file is missing, empty or older than its notes")
    if done.returncode != 0:
        raise Refused(f"the Windows box or its tmux session was not reached (exit {done.returncode})")
    return STYLE.sub("", DIM.sub("", done.stdout))


def clear_windows(since: int, run: Run) -> None:
    look = LOOK.replace("SINCE", str(since))
    screen = windows(look + SHOW, run)
    if "esc to interrupt" in screen or not input_empty(screen):
        raise Refused("it is busy, asks a question, or has text on its input line")
    try:
        after = windows(look + TYPE + SHOW, run)
    except Refused as err:
        raise Refused(f"/clear may have been typed; look at the pane before any order ({err})") from err
    if "Claude Code" not in after or re.search(r"ctx \d+%", after) or not input_empty(after):
        raise Refused("/clear was typed, but the pane does not show a cleared session; look at it before any order")


def clear_cloud(name: str, run: Run) -> None:
    try:
        session = json.loads(IDS.read_text(encoding="utf-8"))[name]
    except (OSError, ValueError, LookupError, TypeError) as err:
        raise Refused(f'{IDS} has no session id for it ({{"{name}": "session_..."}})') from err
    if not isinstance(session, str) or not SESSION.fullmatch(session):
        raise Refused(f"the id of {name} in {IDS} is not a session id")
    try:
        done = run(["claude", "-p", "/clear", "--cloud", session], capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as err:
        raise Refused(
            f"claude gave no answer ({type(err).__name__}); tell the Superintendent, try no other way"
        ) from err
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip()[:200]
        raise Refused(f"claude exit {done.returncode}: {said}; tell the Superintendent, try no other way")


def main(argv: list[str] | None = None, run: Run = subprocess.run) -> int:
    ap = argparse.ArgumentParser(description="clear a cloud or Windows Engineer (make clear-engineer)")
    ap.add_argument("--name", required=True, choices=engineer.NAMES)
    ap.add_argument("--idle", default="", help="'yes': the caller's word that it gave no order since the notes")
    args = ap.parse_args(argv)
    try:
        if args.idle != "yes":
            raise Refused("IDLE=yes is your word that no order was sent to it since its notes; nothing records that")
        since = check_notes(args.name, datetime.now(UTC), run)
        if args.name == "Windows Engineer":
            clear_windows(since, run)
        else:
            clear_cloud(args.name, run)
    except Refused as err:
        print(f"clear-engineer: refused, {args.name}: {err}", file=sys.stderr)
        return 1
    print(
        f"/clear sent to {args.name}; NOT PROVEN. Now the two proof orders in the cloud-engineer skill, then new work."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
