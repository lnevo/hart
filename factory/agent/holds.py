#!/usr/bin/env hart-python
"""The deploy lock and the file claims, first-come (archive/history/wiki/projects/multi-lead.md ML-L2, process-followups.md F8)."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "tools/hosts/deploy")
from deploy_lock import (  # noqa: E402, F401  # why: the lock's helpers; the tests reach them here too
    DEPLOY,
    HELD,
    HOLDS_ENV,
    PS_TIMEOUT,
    SESSIONS_ENV,
    add_commands,
    Hold,
    HoldError,
    ancestors,
    clock,
    deploy_take,
    guarded,
    holds_dir,
    live,
    process_start,
    read,
    release,
    session_name,
    take,
    wait_seconds,
    write,
)
from git_cmd import git_proc  # noqa: E402

CLAIM_HOURS = 8.0  # why: a claim ends after a working day at most, so it cannot go stale (F8); a new claim renews it
MAX_HOURS = 168.0  # why: a week; a longer claim is a stale one, and a huge value overflows the date sum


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
    add_commands(sub)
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
            return deploy_take(a.pid, a.what, a.where, wait_seconds())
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
