#!/usr/bin/env hart-python
"""The deploy lock and the file claims, first-come (wiki/projects/multi-lead.md ML-L2, process-followups.md F8)."""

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
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import capacity  # noqa: E402
import flow_rows  # noqa: E402
from git_cmd import git_proc  # noqa: E402

CLAIM_HOURS = 8.0  # why: a claim ends after a working day at most, so it cannot go stale (F8); a new claim renews it
MAX_HOURS = 168.0  # why: a week; a longer claim is a stale one, and a huge value overflows the date sum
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


def live(
    h: Hold, alive: Callable[[int], bool] = capacity.pid_alive, start: Callable[[int], str] = process_start
) -> bool:
    if h.pid <= 0 or not alive(h.pid):
        return False
    now = start(h.pid) if h.started else ""
    # why: a reused pid names another process; ps saying nothing keeps the hold rather than take it from a live one
    return not now or now == h.started


def expiry(h: Hold) -> datetime | None:
    try:
        end = (
            datetime.fromisoformat(h.until)
            if h.until
            else datetime.fromisoformat(h.since) + timedelta(hours=CLAIM_HOURS)
        )
    except ValueError:
        return None
    return end if end.tzinfo else end.astimezone()  # why: a naive stamp is local time, as datetime.now() writes it


def claim_live(h: Hold, now: datetime | None = None, is_live: Callable[[Hold], bool] = live) -> bool:
    end = expiry(h)
    if end is None or (now or datetime.now().astimezone()) >= end:
        return False  # why: a claim whose end cannot be read cannot be shown to be live, so it has ended
    if h.worktree and not Path(h.worktree).is_dir():
        return False
    return is_live(h)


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
            flow_rows.deploy_start(what, pid)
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


def tracked(top: Path, rel: str) -> bool:
    step = "rev-parse"
    try:
        if git_proc("rev-parse", "--show-superproject-working-tree", cwd=top, timeout=PS_TIMEOUT).stdout.strip():
            # why: the edit guard keys a file by its nearest checkout, so a submodule's file could share a repo file's claim
            raise HoldError(f"{top} is a submodule; claims are for files of the repo itself")
        step = "ls-files"
        return git_proc("ls-files", "--error-unmatch", "--", rel, cwd=top, timeout=PS_TIMEOUT).returncode == 0
    except (OSError, subprocess.SubprocessError) as err:
        raise HoldError(f"git {step} in {top} failed ({err}), so the path cannot be checked") from err


def checkout_paths(file: str, cwd: str) -> list[tuple[str, Path]]:
    raw = Path(os.path.normpath(Path(cwd) / file))
    found = []
    for p in (raw, raw.resolve()):  # why: through the symlinks a worktree mirrors from the main checkout
        top = next((d for d in p.parents if (d / ".git").exists()), None)
        if top is not None:
            found.append((p.relative_to(top).as_posix(), top))
    return found


def repo_key(file: str, cwd: str) -> tuple[str, Path]:
    for rel, top in checkout_paths(file, cwd):
        if (top / rel).is_file() and tracked(top, rel):
            return rel, top
    raise HoldError(f"{file} is not a file git tracks; a claim names one tracked file")


def claimed_key(file: str, cwd: str) -> str:
    # why: an unclaim must work after the file was deleted or moved, so it needs a claim record, not a tracked file
    found = checkout_paths(file, cwd)
    if not found:
        raise HoldError(f"{file} is not inside a git checkout")
    return next((rel for rel, _ in found if claim_path(rel).exists()), found[0][0])


def claim_path(key: str) -> Path:
    return holds_dir() / "claims" / (key.replace("/", "%") + ".json")


def own_pid(given: int, env: dict[str, str] | None = None) -> int:
    text = (os.environ if env is None else env).get("CLAUDE_PID", "")
    pid = given or (int(text) if text.isdigit() else 0)
    if pid <= 0:
        raise HoldError("CLAUDE_PID is not set, so the claim has no session process; give PID=<the session's pid>")
    return pid


def claim(key: str, pid: int, worktree: str = "", hours: float = CLAIM_HOURS) -> tuple[int, str]:
    now = datetime.now().astimezone()
    until = (now + timedelta(hours=hours)).isoformat()
    me = Hold(key, session_name(), pid, process_start(pid), now.isoformat(), "", worktree, until)
    got, lines = take(claim_path(key), me, {pid}, claim_live, renew=True)
    if not got:
        return HELD, f"claim refused, {lines[0]}; wait for its make unclaim, or ask that session"
    head = f"claimed {key} for {me.session} (process {pid}) until {clock(until)}; make unclaim FILE={key} when done"
    return 0, "; ".join([head, *lines])


def unclaim(key: str, pid: int) -> tuple[int, str]:
    path = claim_path(key)
    with guarded(path.parent):
        cur = read(path)
        if isinstance(cur, Hold) and cur.pid != pid and claim_live(cur):
            return HELD, f"unclaim refused: {key} is held: {cur.describe()}"
        if cur is not None:
            path.unlink()
    return 0, f"{key}: no claim" if cur is None else f"{key}: claim removed"


def holder(key: str, pid: int = 0) -> Hold | None:
    cur = read(claim_path(key))
    return cur if isinstance(cur, Hold) and cur.pid != pid and claim_live(cur) else None


def claim_lines(pid: int = 0) -> list[str]:
    paths = sorted((holds_dir() / "claims").glob("*.json"))
    found = [h for p in paths if isinstance(h := read(p), Hold) and h.pid != pid and claim_live(h)]
    return [f"  {h.describe()} (make claim)" for h in found]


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
        c = sub.add_parser(
            name,
            help=f"{name} a tracked file; a claim ends with its session's process or checkout, or after "
            f"{CLAIM_HOURS:g} hours",
        )
        c.add_argument("file")
        c.add_argument("--pid", type=int, default=0, help="the session's process (default: $CLAUDE_PID)")
        if name == "claim":
            c.add_argument("--hours", type=float, default=CLAIM_HOURS, help=f"when it ends (default {CLAIM_HOURS:g})")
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
            print("\n".join(["File claims:", *lines]) if (lines := claim_lines()) else "File claims: none")
            return 0
        if a.cmd == "unclaim":
            code, text = unclaim(claimed_key(a.file, os.getcwd()), own_pid(a.pid))
        elif 0 < a.hours <= MAX_HOURS:
            key, top = repo_key(a.file, os.getcwd())
            code, text = claim(key, own_pid(a.pid), str(top), a.hours)
        else:
            raise HoldError(f"--hours must be more than 0 and at most {MAX_HOURS:g}, not {a.hours:g}")
        print(text, file=sys.stderr if code else sys.stdout)
        return code
    except (HoldError, OSError) as err:
        print(f"holds: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
