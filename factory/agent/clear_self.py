#!/usr/bin/env hart-python
"""make clear-self, a session clears itself: archive/history/wiki/projects/clear-session.md."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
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
REPLACED = "a newer make clear-self runs"
SCRIPT = Path(__file__).resolve()


class Replaced(Exception):
    """A newer make clear-self wrote the ready marker; its own waiter types."""


Spawn = Callable[..., Any]


def log_path(pid: int, w: World) -> Path:
    return clear_session.clear_dir(w.env) / f"{pid}-self.log"


def start(handover: Path, tasks_closed: bool, dry: bool, w: World, spawn: Spawn = subprocess.Popen) -> str:
    # why: the checks make clear-ready runs; then a waiter outside this session's process tree does the typing
    if (pid_text := w.env.get("CLAUDE_PID", "").strip()).isdigit():
        clear_session.tty_of(int(pid_text), w)  # why: the waiter types into iTerm2 only; in WSL it would give up later
    clear_session.ready(handover, tasks_closed, w)
    pid, session = int(w.env["CLAUDE_PID"]), w.env["CLAUDE_CODE_SESSION_ID"].strip()
    if dry:
        return "DRY: ready marker written; no waiter started (make clear-session is the fallback until it expires)"
    marker = clear_session.read_json(clear_session.marker_path(pid, w.env)) or {}
    mine = Mine(str(marker.get("at") or ""), str(marker.get("sha256") or ""))
    log = log_path(pid, w)
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as out:
            # why: a new session (setsid) and no inherited pipes, so the Bash call returns and the waiter outlives it
            spawn(
                [sys.executable, str(SCRIPT), "wait", "--pid", str(pid), "--session", session]
                + ["--at", mine.at, "--sha256", mine.sha256],
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
    except Exception as err:  # noqa: BLE001 - no waiter: the marker must not stay valid
        give_up(pid, f"the waiter did not start ({err!r})", w, mine)
        raise Refused(f"the waiter did not start ({err!r}); the ready marker is spent") from err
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


@dataclass(frozen=True)
class Mine:
    """The ready marker this waiter was started for: its at and sha256."""

    at: str
    sha256: str


def give_up(pid: int, why: str, w: World, mine: Mine) -> int:
    # why: a marker left valid after the waiter gives up would let a later /clear load a handover now out of date
    # why: only this waiter's marker: a newer make clear-self wrote another one, which its own waiter serves
    path = clear_session.marker_path(pid, w.env)
    marker = clear_session.read_json(path)
    same = marker is not None and mine.at and (marker.get("at"), marker.get("sha256")) == (mine.at, mine.sha256)
    if marker is not None and same and not marker.get("used"):
        clear_session.write_json(path, {**marker, "why": f"clear-self gave up: {why}"})
    w.out(f"{w.now():%H:%M:%S} gave up, nothing typed: {why}")
    return 1


def replaced(pid: int, w: World, mine: Mine) -> bool:
    # why: a session that worked on after make clear-self runs it again; only the newest waiter goes on
    marker = clear_session.read_json(clear_session.marker_path(pid, w.env))
    if marker is None or not mine.at:
        return False
    return (marker.get("at"), marker.get("sha256")) != (mine.at, mine.sha256)


def wait_idle(pid: int, session: str, w: World, mine: Mine, timeout: float = WAIT.total_seconds()) -> str:
    # why: "" when idle and settled, else why it gave up; busy after idle means the session took new work
    deadline, seen_idle, streak = w.monotonic() + timeout, False, 0
    while True:
        if replaced(pid, w, mine):
            return REPLACED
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


def checked(pid: int, label: str, w: World, mine: Mine) -> tuple[str, dict[str, Any], str]:
    # why: a refusal right after the turn ends may pass a moment later; busy again or still refused after GRACE ends it
    deadline = w.monotonic() + GRACE
    while True:
        found = None
        try:
            found = clear_session.check_pid(pid, label, w)
        except Refused as err:
            if w.monotonic() >= deadline or status(pid) != "idle":
                raise Refused(f"after the session went idle: {err}") from err
        if replaced(pid, w, mine):  # why: after the checks, so it is the last thing read before the typing
            raise Replaced(REPLACED)
        if found:
            return found
        w.sleep(POLL)


def wait_and_clear(pid: int, session: str, w: World, mine: Mine, timeout: float = WAIT.total_seconds()) -> int:
    w.out(f"{w.now():%H:%M:%S} waiting for process {pid} (session {session[:8]}) to go idle")
    try:
        if why := wait_idle(pid, session, w, mine, timeout):
            if why == REPLACED:
                raise Replaced(why)
            return give_up(pid, why, w, mine)
        title = title_of(pid)
        label = title or f"process {pid}"
        with clear_session.lock(pid, w.env):
            if new := clear_session.recap_cleared(pid, w):
                w.out(f"{w.now():%H:%M:%S} already cleared with the recap (new session {new[:8]})")
                return 0
            tty, marker, reg_name = checked(pid, label, w, mine)
            what = f"{label!r} (process {pid}, {tty}, ready since {marker['at']})"
            typing = clear_session.Typing(pid, tty, reg_name, title, what)
            code = clear_session.type_clear(typing, w, clear_session.SIGNAL_TIMEOUT)
    except Replaced as err:
        w.out(f"{w.now():%H:%M:%S} stopped, nothing typed: {err}")
        return 0
    except clear_session.PeerClears as err:
        # why: a peer clear holds the lock, maybe mid-clear; a why on the marker would refuse its recap
        w.out(f"{w.now():%H:%M:%S} gave up, nothing typed, marker left to the peer clear: {err}")
        return 1
    except Refused as err:
        return give_up(pid, str(err), w, mine)
    except Exception as err:  # noqa: BLE001 - a waiter that dies must still spend the marker
        return give_up(pid, f"the waiter failed ({err!r})", w, mine)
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
    wt.add_argument("--at", default="", help="the ready marker's at, as start read it")
    wt.add_argument("--sha256", default="", help="the ready marker's sha256, as start read it")
    args = ap.parse_args(argv)
    if args.cmd == "wait":
        out = World(out=lambda line: print(line, flush=True))
        return wait_and_clear(args.pid, args.session, out, Mine(args.at, args.sha256))
    w = World()
    try:
        w.out(start(args.handover, args.tasks == "closed", args.dry.strip() not in ("", "0"), w))
    except Refused as err:
        print(f"clear-self: refused: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
