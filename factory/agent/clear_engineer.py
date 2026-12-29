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
JOBS = re.compile(r"(?:- )?Open jobs:(.*)", re.I)
WINDOWS = "Windows Engineer"
ANY_NAME = re.compile(r"\bengineer \d+\b|\bwindows engineer\b", re.I)
EVERYONE = re.compile(r"\ball engineers\b", re.I)
EVERY_CLOUD = re.compile(r"\bcloud engineers\b|\bcloud engineer\b(?! \d)", re.I)
AN_ORDER = re.compile(r"\b(?:BRIEF|ORDERS?)\b", re.I)
BRIEF = re.compile(r"\bJOB (\d+)\b[^:(]*\bBRIEF\b", re.I)
# why: the route of tools/hosts/win_run.sh
ROUTE = (
    'source tools/env/load_env.sh && exec ssh -o ConnectTimeout=8 -o LogLevel=ERROR -p "${HART_WIN_SSH_PORT:-2222}"'
    ' "${HART_WIN_SSH:?}" "wsl.exe -d ${HART_WIN_WSL_DISTRO:-Ubuntu-24.04} -- bash -s"'
)
SAID_NO = 4  # why: the remote script's own exit code; ssh's is 255
LOOK = """set -eu
pane=winengineer:0.0 notes="$HOME/windows-engineer-handover.md"
if [ -s "$notes" ] && [ "$(stat -c %Y "$notes")" -ge SINCE ]; then :; else exit 4; fi
look=$(tmux capture-pane -e -p -t $pane)
hash=$(printf '%s' "$look" | sha256sum | cut -c1-64)
"""
TYPE = """if [ "$hash" != SEEN ]; then exit 4; fi
tmux send-keys -t $pane C-u; sleep 1
tmux send-keys -t $pane -l /clear; sleep 1
look=$(tmux capture-pane -p -t $pane) ours=no
case "$look" in *"❯ /clear"*|*"❯\u00a0/clear"*|*"> /clear"*|*">\u00a0/clear"*) ours=yes;; esac
case "$look" in *"esc to interrupt"*) ours=no;; esac
if [ $ours = no ]; then tmux send-keys -t $pane C-u; exit 4; fi
tmux send-keys -t $pane Enter; sleep 12
look=$(tmux capture-pane -e -p -t $pane)
"""
SHOW = """printf '%s\\n' "$hash" "$look"
"""
DIM = re.compile(r"\x1b\[(?:0;)?2m(?:\x1b\[[34]8;[\d;]*m)*[^\x1b]*")  # why: a dim suggestion is not typed text
STYLE = re.compile(r"\x1b\[[\d;]*m")


class Untouched(Refused):
    """Refused before /clear was sent."""


def first_line(comment: Any) -> str:
    return comment["body"].split("\n", 1)[0].lstrip("#* ")


def names(name: str, line: str) -> bool:
    return bool(re.search(rf"\b{name.removeprefix('Cloud ')}\b", line, re.I))


def concerns(name: str, comment: Any) -> bool:
    line = first_line(comment)
    if (comment["author"] or {}).get("login") != engineer.OWNER or line.startswith("Context:"):
        return False
    if names(name, line) or EVERYONE.search(line):
        return True
    if EVERY_CLOUD.search(line):
        return name != WINDOWS
    return not ANY_NAME.search(line) and bool(AN_ORDER.search(line)) and not line.startswith("ACK")


def newest(name: str, comments: list[Any]) -> Any:
    return max((c for c in comments if concerns(name, c)), key=lambda c: c["createdAt"], default=None)


def result_job(name: str, comment: Any) -> int | None:
    m = re.match(rf"JOB (\d+) RESULT(?:, corrected)? \({name}[;)]", first_line(comment))
    return int(m[1]) if m else None


def briefs(name: str, comments: list[Any]) -> list[tuple[int, str]]:
    return [(int(job), c["createdAt"]) for c in comments if concerns(name, c) for job in BRIEF.findall(first_line(c))]


def check_notes(name: str, now: datetime, run: Run) -> tuple[int, int]:
    # why: returns the notes' time, which the Windows handover may not be older than, and the context reading
    def enough(comments: list[Any]) -> bool:
        # why: the pages go by time of change, so an unread comment is no newer than the last one read; a later job's
        # brief may be older than a delayed result, but not than that result's own brief
        if (last := newest(name, comments)) is None or comments[-1]["updatedAt"] > last["createdAt"]:
            return False
        job = result_job(name, last)
        return job is None or any(n == job and comments[-1]["updatedAt"] <= at for n, at in briefs(name, comments))

    if (got := engineer.ask(now, run, enough)) is None or not (note := got[1].get(name)):
        raise Refused(f"the notes of {name} or the comments of PR #2780 could not be read")
    line = engineer.reading(note, now)
    if line is None or line[1]["name"] != name:
        raise Refused("line 1 of its NOTES.md is not its Context line of the last 24 hours")
    jobs = [m[1].strip().rstrip(".").lower() for s in note["body"].splitlines() if (m := JOBS.match(s.strip()))]
    if jobs != ["none"]:
        raise Refused('its NOTES.md must have one "Open jobs:" line, and it must say none')
    if (last := newest(name, got[0])) is None:
        raise Refused("PR #2780 has no brief or result of it")
    if (job := result_job(name, last)) is None:
        raise Refused(f"the newest comment on PR #2780 for it is not its result: {first_line(last)[:80]!r}")
    if later := [n for n, _ in briefs(name, got[0]) if n > job]:
        raise Refused(f"its newest result on PR #2780 is of JOB {job}, and JOB {max(later)} has a brief for it")
    return int(datetime.fromisoformat(note["updatedAt"]).timestamp()), line[1]["context"]


def windows(script: str, run: Run) -> str:
    flag = run([str(ROOT / "tools/hosts/operating.sh"), "status"], capture_output=True, text=True)
    if flag.returncode != 1:  # why: 1 is clear; anything else counts as set (R74)
        raise Untouched("the operating flag is set or unreadable; wait until the holder is done (R74)")
    try:
        done = run(["bash", "-c", ROUTE], input=script, capture_output=True, text=True, timeout=60, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as err:
        raise Refused(f"no answer from the Windows box ({type(err).__name__})") from err
    if done.returncode == SAID_NO:
        raise Untouched("its pane changed, or its handover file is missing, empty or older than its notes")
    if done.returncode != 0:
        raise Refused(f"the Windows box or its tmux session was not reached (exit {done.returncode})")
    return done.stdout


def at_rest(screen: str) -> bool:
    return "esc to interrupt" not in STYLE.sub("", screen) and input_empty(STYLE.sub("", DIM.sub("", screen)))


def clear_windows(since: int, run: Run) -> None:
    look = LOOK.replace("SINCE", str(since))
    seen, _, screen = windows(look + SHOW, run).partition("\n")
    if not re.fullmatch(r"[0-9a-f]{64}", seen) or not at_rest(screen):
        raise Untouched("it is busy, asks a question, or has text on its input line")
    try:
        after = windows(look + TYPE.replace("SEEN", seen) + SHOW, run)
    except Untouched:
        raise
    except Refused as err:
        raise Refused(f"/clear may have been typed; look at the pane before any order ({err})") from err
    text = STYLE.sub("", after)
    if "Claude Code" not in text or re.search(r"ctx \d+%", text) or not at_rest(after):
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
    ap.add_argument("--idle", default="", help="cloud only, 'yes': the caller's word that no order was sent since")
    args = ap.parse_args(argv)
    try:
        if args.name != WINDOWS and args.idle != "yes":
            raise Refused("IDLE=yes is your word that no order was sent to it since its last result")
        since, context = check_notes(args.name, datetime.now(UTC), run)
        if args.name == WINDOWS:
            clear_windows(since, run)
        else:
            clear_cloud(args.name, run)
    except Refused as err:
        print(f"clear-engineer: refused, {args.name}: {err}", file=sys.stderr)
        return 1
    print(
        f"/clear sent to {args.name}; NOT PROVEN. Its reading before was {context}%. Now the two proof orders in the"
        " cloud-engineer skill; no new work before both are answered."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
