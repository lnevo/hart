#!/usr/bin/env hart-python
"""The deploy lock, first-come (archive/history/wiki/projects/multi-lead.md ML-L2); holds.py keeps the file claims."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

HOLDS_ENV = "HART_HOLDS_DIR"  # why: the tests point the records at a temporary folder
SESSIONS_ENV = "HART_SESSIONS_DIR"  # why: the same variable lanes.py reads for ~/.claude/sessions
WAIT_ENV = "HART_DEPLOY_WAIT"
DEPLOY = "deploy.json"
HELD = 3  # why: the deploy scripts pass this exit on; 2 stays a bad call
POLL = 5.0
PS_TIMEOUT = 5
# why: the record is the file holds.py has always written, so an old checkout's deploy and this one exclude each other
REPO = Path(__file__).resolve().parents[3]


class HoldError(Exception):
    pass


@dataclass(frozen=True)
class Hold:
    what: str
    session: str
    pid: int
    started: str  # why: ps lstart; a reused pid shows another start time, and "" (ps said nothing) skips the test
    since: str
    where: str = ""
    worktree: str = ""  # why: a claim's checkout; the claim ends when the folder is gone
    until: str = ""  # why: a claim's expiry; a record from before it ends CLAIM_HOURS after since

    def describe(self) -> str:
        place = f", {self.where or self.worktree}" if self.where or self.worktree else ""
        until = f", until {clock(self.until)}" if self.until else ""
        return f"{self.what} by {self.session} (process {self.pid}{place}, since {clock(self.since)}{until})"


def clock(stamp: str) -> str:
    try:
        return datetime.fromisoformat(stamp).strftime("%H:%M")
    except ValueError:
        return "?"


def holds_dir() -> Path:
    return Path(os.environ.get(HOLDS_ENV) or Path.home() / ".cache" / "hart" / "holds")


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def ps_field(pid: int, field: str) -> str:
    try:
        done = subprocess.run(
            ["ps", "-o", f"{field}=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=PS_TIMEOUT,
            check=False,
            # why: lstart follows locale and TZ; a reader that differs would take a live holder's lock
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC0"},
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def process_start(pid: int) -> str:
    return ps_field(pid, "lstart")


def ancestors(pid: int, parent: Callable[[int], int] | None = None) -> set[int]:
    parent = parent or (lambda p: int(ps_field(p, "ppid") or 0))
    seen: set[int] = set()
    while pid > 1 and pid not in seen and len(seen) < 64:
        seen.add(pid)
        try:
            pid = parent(pid)
        except ValueError:
            break
    return seen


def live(h: Hold, alive: Callable[[int], bool] = pid_alive, start: Callable[[int], str] = process_start) -> bool:
    if h.pid <= 0 or not alive(h.pid):
        return False
    now = start(h.pid) if h.started else ""
    # why: a reused pid names another process; ps saying nothing keeps the hold rather than take it from a live one
    return not now or now == h.started


def session_name(env: dict[str, str] | None = None) -> str:
    env = dict(os.environ) if env is None else env
    pid = env.get("CLAUDE_PID", "")
    folder = Path(env.get(SESSIONS_ENV) or Path.home() / ".claude" / "sessions")
    if pid.isdigit():
        try:
            name = json.loads((folder / f"{pid}.json").read_text(encoding="utf-8")).get("name")
            if isinstance(name, str) and name.strip():
                return name.strip()
        except (OSError, ValueError, AttributeError):
            pass
    sid = env.get("CLAUDE_CODE_SESSION_ID", "")
    return f"session {sid[:8]}" if sid else "a shell with no Claude session"


@contextmanager
def guarded(folder: Path) -> Iterator[None]:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".guard").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)  # why: held for a read and a write only, so a wait is short
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def read(path: Path) -> Hold | None | str:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        text = [str(data[k]) for k in ("what", "session", "started", "since")]
        more = [str(data.get(k) or "") for k in ("where", "worktree", "until")]
        return Hold(text[0], text[1], int(data["pid"]), text[2], text[3], *more)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, KeyError) as err:
        return f"{type(err).__name__}: {err}"


def write(path: Path, h: Hold) -> None:
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(json.dumps(asdict(h)), encoding="utf-8")
    os.replace(part, path)


def take(
    path: Path, me: Hold, mine: set[int], is_live: Callable[[Hold], bool] = live, renew: bool = False
) -> tuple[bool, list[str]]:
    # why: `mine` is the taker and its ancestors: redeploy_commit.sh holds the lock for the deploy it starts
    with guarded(path.parent):
        cur = read(path)
        if isinstance(cur, Hold) and is_live(cur):
            if cur.pid in mine:
                if renew:
                    write(path, me)
                return True, []
            return False, [f"held: {cur.describe()}"]
        write(path, me)
    if isinstance(cur, str):
        return True, [f"replaced an unreadable record at {path} ({cur})"]
    if isinstance(cur, Hold) and cur.pid != me.pid:  # why: renewing one's own ended claim takes nothing over
        return True, [f"took over from {cur.describe()}: it has ended"]
    return True, []


def release(path: Path, pid: int) -> str:
    with guarded(path.parent):
        cur = read(path)
        if isinstance(cur, Hold) and cur.pid == pid:
            path.unlink()
            return ""
    return "" if cur is None else f"left as it is: {cur.describe() if isinstance(cur, Hold) else cur}"


def flow_rows():
    # why: the start row of the step-timings log is written by factory/agent/flow_rows.py; the timings lane moves it
    sys.path.insert(0, str(REPO / "factory/agent"))
    import flow_rows as rows

    return rows


def deploy_take(pid: int, what: str, where: str, wait: float, sleep: Callable[[float], None] = time.sleep) -> int:
    rows = flow_rows()
    me = Hold(what, session_name(), pid, process_start(pid), datetime.now().astimezone().isoformat(), where)
    path = holds_dir() / DEPLOY
    mine = ancestors(pid)
    end = time.monotonic() + wait
    while True:
        got, lines = take(path, me, mine)
        if got:
            for line in lines:
                print(f"deploy lock: {line}", file=sys.stderr)
            rows.deploy_start(what, pid)
            return 0
        if time.monotonic() >= end:
            print(
                f"Refusing to deploy: the deploy lock is {lines[0]}. Wait for it, or run again with "
                f"{WAIT_ENV}=<seconds> to wait (one deploy at a time, ML-L2). The lock is {path}; if its holder "
                f"is gone, holds.py deploy-release --pid <its pid> gives it back.",
                file=sys.stderr,
            )
            return HELD
        sleep(min(POLL, max(end - time.monotonic(), 0.1)))


def wait_seconds() -> float:
    wait = os.environ.get(WAIT_ENV) or "0"  # why: an empty value means no wait, not a bad call
    if not wait.isdigit():
        raise HoldError(f"{WAIT_ENV} must be a number of seconds, not {wait!r}")
    return float(wait)


def add_commands(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    t = sub.add_parser("deploy-take", help="take the deploy lock for PID (the deploy script's $$)")
    t.add_argument("--pid", type=int, required=True)
    t.add_argument("--what", required=True)
    t.add_argument("--where", default="")
    r = sub.add_parser("deploy-release", help="give the deploy lock back if PID holds it")
    r.add_argument("--pid", type=int, required=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="holds.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    add_commands(sub)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "deploy-take":
            return deploy_take(a.pid, a.what, a.where, wait_seconds())
        release(holds_dir() / DEPLOY, a.pid)  # why: a nested deploy's release finds its ancestor's lock; silent
        return 0
    except (HoldError, OSError) as err:
        print(f"holds: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
