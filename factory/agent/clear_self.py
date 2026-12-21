#!/usr/bin/env hart-python
"""make clear-self, a session clears itself: wiki/projects/clear-session.md."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import clear_session
import tab_title
from clear_session import Refused, World

WAIT = timedelta(minutes=2)  # why: the turn that ran clear-self ends within this (Stop hooks: 30 s at most);
# why: a session still busy past it went on working after its handover, so the waiter types nothing
POLL = 2.0
SETTLE = 2  # why: idle on this many polls in a row, so the Stop hooks of the last turn are done
GRACE = 20.0  # why: a check that fails after the session went idle gets this long to pass (a shell still exiting)
SCRIPT = Path(__file__).resolve()

Spawn = Callable[..., Any]


def log_path(pid: int, w: World) -> Path:
    return clear_session.clear_dir(w.env) / f"{pid}-self.log"


def start(handover: Path, tasks_closed: bool, dry: bool, w: World, spawn: Spawn = subprocess.Popen) -> str:
    # why: the checks make clear-ready runs; then a waiter outside this session's process tree does the typing
    clear_session.ready(handover, tasks_closed, w)
    pid, session = int(w.env["CLAUDE_PID"]), w.env["CLAUDE_CODE_SESSION_ID"].strip()
    if dry:
        return "DRY: ready marker written; no waiter started (make clear-session is the fallback until it expires)"
    log = log_path(pid, w)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as out:
        # why: a new session (setsid) and no inherited pipes, so the Bash call returns and the waiter outlives it
        spawn(
            [sys.executable, str(SCRIPT), "wait", "--pid", str(pid), "--session", session],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    return (
        "clear-self: waiter started; when this session is idle with an empty input line it types /clear,"
        f" then the continue prompt (log {log}). End the turn now. It gives up at {(w.now() + WAIT):%H:%M}."
    )


def title_of(pid: int) -> str:
    return next((r.title for r in tab_title.live_records() if r.pid == pid), "")


def entry_or_none(pid: int) -> dict[str, Any] | None:
    # why: Claude Code rewrites the registry file on each status change; one unreadable poll is "not known yet"
    try:
        return clear_session.registry_entry(pid)
    except Refused:
        return None


def status(pid: int) -> str:
    entry = entry_or_none(pid)
    return "idle" if entry is None else str(entry.get("status") or "")  # why: unreadable waits out GRACE


def give_up(pid: int, why: str, w: World) -> int:
    # why: a marker left valid after the waiter gives up would let a later /clear load a handover now out of date
    path = clear_session.marker_path(pid, w.env)
    marker = clear_session.read_json(path)
    if marker is not None and not marker.get("used"):
        clear_session.write_json(path, {**marker, "why": f"clear-self gave up: {why}"})
    w.out(f"{w.now():%H:%M:%S} gave up, nothing typed: {why}")
    return 1


def wait_idle(pid: int, session: str, w: World, timeout: float = WAIT.total_seconds()) -> str:
    # why: "" when idle and settled, else why it gave up; busy after idle means the session took new work
    deadline, seen_idle, streak = w.monotonic() + timeout, False, 0
    while True:
        entry = entry_or_none(pid)
        if entry is not None and str(entry.get("sessionId") or "") != session:
            return "the session was cleared or replaced while the waiter waited"
        if entry is None:
            pass
        elif entry.get("status") == "idle":
            seen_idle, streak = True, streak + 1
            if streak >= SETTLE:
                return ""
        elif seen_idle:
            return (
                f"the session went idle, then took new work (status {entry.get('status')!r}); run make clear-self again"
            )
        if w.monotonic() >= deadline:
            return f"the session never went idle in {timeout / 60:.0f} min"
        w.sleep(POLL)


def checked(pid: int, label: str, w: World) -> tuple[str, dict[str, Any], str]:
    # why: a refusal right after the turn ends may pass a moment later; busy again or still refused after GRACE ends it
    deadline = w.monotonic() + GRACE
    while True:
        try:
            return clear_session.check_pid(pid, label, w)
        except Refused as err:
            if w.monotonic() >= deadline or status(pid) != "idle":
                raise Refused(f"after the session went idle: {err}") from err
        w.sleep(POLL)


def wait_and_clear(pid: int, session: str, w: World, timeout: float = WAIT.total_seconds()) -> int:
    w.out(f"{w.now():%H:%M:%S} waiting for process {pid} (session {session[:8]}) to go idle")
    try:
        if why := wait_idle(pid, session, w, timeout):
            return give_up(pid, why, w)
        title = title_of(pid)
        label = title or f"process {pid}"
        with clear_session.lock(pid, w.env):
            if new := clear_session.recap_cleared(pid, w):
                w.out(f"{w.now():%H:%M:%S} already cleared with the recap (new session {new[:8]})")
                return 0
            tty, marker, reg_name = checked(pid, label, w)
            what = f"{label!r} (process {pid}, {tty}, ready since {marker['at']})"
            typing = clear_session.Typing(pid, tty, reg_name, title, what)
            code = clear_session.type_clear(typing, w, clear_session.SIGNAL_TIMEOUT)
    except Refused as err:
        return give_up(pid, str(err), w)
    w.out(f"{w.now():%H:%M:%S} done (exit {code})")
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="a session clears itself with its recap (make clear-self)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start", help="checks as make clear-ready, then starts the waiter (make clear-self)")
    s.add_argument("--handover", required=True, type=Path)
    s.add_argument("--tasks", default="", help="'closed': no subagent, shell, Monitor, workflow or job runs")
    s.add_argument("--dry", default="", help="any value but empty or 0 writes the marker and starts no waiter")
    wt = sub.add_parser("wait", help="the detached waiter; started by start")
    wt.add_argument("--pid", required=True, type=int)
    wt.add_argument("--session", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "wait":
        return wait_and_clear(args.pid, args.session, World(out=lambda line: print(line, flush=True)))
    w = World()
    try:
        w.out(start(args.handover, args.tasks == "closed", args.dry.strip() not in ("", "0"), w))
    except Refused as err:
        print(f"clear-self: refused: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
