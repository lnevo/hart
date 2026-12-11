#!/usr/bin/env python3
"""The deploy lock and the shared-file claims, first-come (wiki/projects/multi-lead.md, ML-L2)."""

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

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import capacity  # noqa: E402

SHARED_FILES = ("factory/pipeline/checks.toml", "factory/check.sh", "factory/ci/unit_decls.py")
HOLDS_ENV = "HART_HOLDS_DIR"  # why: the tests point the records at a temporary folder
SESSIONS_ENV = "HART_SESSIONS_DIR"  # why: the same variable lanes.py reads for ~/.claude/sessions
WAIT_ENV = "HART_DEPLOY_WAIT"
DEPLOY = "deploy.json"
HELD = 3  # why: the deploy scripts pass this exit on; 2 stays a bad call
POLL = 5.0
PS_TIMEOUT = 5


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

    def describe(self) -> str:
        try:
            at = datetime.fromisoformat(self.since).strftime("%H:%M")
        except ValueError:
            at = "?"
        place = f", {self.where}" if self.where else ""
        return f"{self.what} by {self.session} (process {self.pid}{place}, since {at})"


def holds_dir() -> Path:
    return Path(os.environ.get(HOLDS_ENV) or Path.home() / ".cache" / "hart" / "holds")


def ps_field(pid: int, field: str) -> str:
    try:
        done = subprocess.run(
            ["ps", "-o", f"{field}=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=PS_TIMEOUT,
            check=False,
            # why: lstart follows the caller's locale and time zone; a holder and a reader that differ would
            # see a live holder as a reused pid and take its lock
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


def live(
    h: Hold, alive: Callable[[int], bool] = capacity.pid_alive, start: Callable[[int], str] = process_start
) -> bool:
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
        return Hold(text[0], text[1], int(data["pid"]), text[2], text[3], str(data.get("where") or ""))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, KeyError) as err:
        return f"{type(err).__name__}: {err}"


def write(path: Path, h: Hold) -> None:
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(json.dumps(asdict(h)), encoding="utf-8")
    os.replace(part, path)


def take(path: Path, me: Hold, mine: set[int], is_live: Callable[[Hold], bool] = live) -> tuple[bool, list[str]]:
    # why: `mine` is the taker and its ancestors: redeploy_commit.sh holds the lock for the deploy it starts
    with guarded(path.parent):
        cur = read(path)
        if isinstance(cur, Hold) and is_live(cur):
            if cur.pid in mine:
                return True, []
            return False, [f"held: {cur.describe()}"]
        write(path, me)
    if isinstance(cur, str):
        return True, [f"replaced an unreadable record at {path} ({cur})"]
    if isinstance(cur, Hold):
        return True, [f"took over from {cur.describe()}: that process is gone"]
    return True, []


def release(path: Path, pid: int) -> str:
    with guarded(path.parent):
        cur = read(path)
        if isinstance(cur, Hold) and cur.pid == pid:
            path.unlink()
            return ""
    return "" if cur is None else f"left as it is: {cur.describe() if isinstance(cur, Hold) else cur}"


def deploy_take(pid: int, what: str, where: str, wait: float, sleep: Callable[[float], None] = time.sleep) -> int:
    me = Hold(what, session_name(), pid, process_start(pid), datetime.now().astimezone().isoformat(), where)
    path = holds_dir() / DEPLOY
    mine = ancestors(pid)
    end = time.monotonic() + wait
    while True:
        got, lines = take(path, me, mine)
        if got:
            for line in lines:
                print(f"deploy lock: {line}", file=sys.stderr)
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


def repo_key(file: str, cwd: str) -> str:
    raw = Path(os.path.normpath(Path(cwd) / file))
    for p in (raw, raw.resolve()):
        top = next((d for d in p.parents if (d / ".git").exists()), None)
        if top is not None and p.relative_to(top).as_posix() in SHARED_FILES:
            return p.relative_to(top).as_posix()
    raise HoldError(f"{file} is not a shared file; claims are for {', '.join(SHARED_FILES)}")


def claim_path(key: str) -> Path:
    return holds_dir() / "claims" / (key.replace("/", "%") + ".json")


def own_pid(given: int, env: dict[str, str] | None = None) -> int:
    text = (os.environ if env is None else env).get("CLAUDE_PID", "")
    pid = given or (int(text) if text.isdigit() else 0)
    if pid <= 0:
        raise HoldError("CLAUDE_PID is not set, so the claim has no session process; give PID=<the session's pid>")
    return pid


def claim(key: str, pid: int) -> tuple[int, str]:
    me = Hold(key, session_name(), pid, process_start(pid), datetime.now().astimezone().isoformat())
    got, lines = take(claim_path(key), me, {pid})
    if not got:
        return HELD, f"claim refused, {lines[0]}; wait for its make unclaim, or ask that session"
    return 0, "; ".join([f"claimed {key} for {me.session} (process {pid}); make unclaim FILE={key} when done", *lines])


def unclaim(key: str, pid: int) -> tuple[int, str]:
    path = claim_path(key)
    with guarded(path.parent):
        cur = read(path)
        if isinstance(cur, Hold) and cur.pid != pid and live(cur):
            return HELD, f"unclaim refused: {key} is held: {cur.describe()}"
        if cur is not None:
            path.unlink()
    return 0, f"{key}: no claim" if cur is None else f"{key}: claim removed"


def holder(key: str, pid: int = 0) -> Hold | None:
    if key not in SHARED_FILES:
        return None
    cur = read(claim_path(key))
    return cur if isinstance(cur, Hold) and cur.pid != pid and live(cur) else None


def claim_lines(pid: int = 0) -> list[str]:
    return [f"  {h.describe()} (make claim)" for key in SHARED_FILES if (h := holder(key, pid))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("deploy-take", help="take the deploy lock for PID (the deploy script's $$)")
    t.add_argument("--pid", type=int, required=True)
    t.add_argument("--what", required=True)
    t.add_argument("--where", default="")
    r = sub.add_parser("deploy-release", help="give the deploy lock back if PID holds it")
    r.add_argument("--pid", type=int, required=True)
    for name in ("claim", "unclaim"):
        c = sub.add_parser(name, help=f"{name} a shared file ({', '.join(SHARED_FILES)})")
        c.add_argument("file")
        c.add_argument("--pid", type=int, default=0, help="the session's process (default: $CLAUDE_PID)")
    sub.add_parser("claims", help="the live claims")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "deploy-take":
            wait = os.environ.get(WAIT_ENV) or "0"  # why: an empty value means no wait, not a bad call
            if not wait.isdigit():
                raise HoldError(f"{WAIT_ENV} must be a number of seconds, not {wait!r}")
            return deploy_take(a.pid, a.what, a.where, float(wait))
        if a.cmd == "deploy-release":
            release(holds_dir() / DEPLOY, a.pid)  # why: a nested deploy's release finds its ancestor's lock; silent
            return 0
        if a.cmd == "claims":
            print(
                "\n".join(["Shared-file claims:", *lines]) if (lines := claim_lines()) else "Shared-file claims: none"
            )
            return 0
        key = repo_key(a.file, os.getcwd())
        code, text = (claim if a.cmd == "claim" else unclaim)(key, own_pid(a.pid))
        print(text, file=sys.stderr if code else sys.stdout)
        return code
    except (HoldError, OSError) as err:
        print(f"holds: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
