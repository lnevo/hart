"""Lock, session, idle and progress-note rules of the worktree sweep (ship_tidy.py), as the old sweep had them."""

from __future__ import annotations

import filecmp
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

HART_LOCK, WAS = "hart:", "; was: "  # why: make ready's lane lock, whose "was" part is Claude Code's earlier lock
LOCK_IDLE = timedelta(hours=1)  # why: a worktree of a dead session must also be untouched this long
IDLE_SHORT, IDLE_OTHER = timedelta(hours=1), timedelta(hours=6)
SHORT_LIVED = ("agent-", "wf_", "review-")  # why: a subagent's, a workflow's and a lane review's folder
PROGRESS = ".claude/progress"
LOCK_PID = re.compile(r"\bpid (\d{1,9})\b")
LOCK_START = re.compile(r"\bstart (\w{3} \w{3} +\d{1,2} \d{2}:\d{2}:\d{2} \d{4})\b")
STAMP = "%a %b %d %H:%M:%S %Y"


def pid_alive(pid: int) -> bool:
    # why: only a clear "no such process" counts as gone, so an odd answer keeps the worktree
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (OSError, OverflowError, ValueError):
        return True
    return True


def reused(pid: int, recorded: str) -> bool:
    """Whether the process now at `pid` started at another time than the lock records (read as local time or UTC)."""
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
        begun = datetime.strptime(" ".join(out.stdout.split()), STAMP)
        then = datetime.strptime(" ".join(recorded.split()), STAMP)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    begun_utc = begun.astimezone(timezone.utc).replace(tzinfo=None)
    return min(abs((t - then).total_seconds()) for t in (begun, begun_utc)) > 2


def session(text: str) -> tuple[int, bool] | None:
    """(pid, still running) for the session a lock text names, or None when it names none."""
    found = LOCK_PID.search(text)
    if found is None:
        return None
    pid, start = int(found.group(1)), LOCK_START.search(text)
    alive = pid_alive(pid) and not (start and reused(pid, start.group(1)))
    return pid, alive


def touched(gitdir: Path) -> datetime | None:
    """The latest change time of the worktree's own git files (HEAD, index), or None when unreadable."""
    try:
        stamps = [f.stat().st_mtime for f in (gitdir / "HEAD", gitdir / "index") if f.exists()]
    except OSError:
        return None
    return datetime.fromtimestamp(max(stamps), timezone.utc) if stamps else None


def idle_limit(path: Path) -> timedelta:
    return IDLE_SHORT if path.name.startswith(SHORT_LIVED) else IDLE_OTHER


def idle_stamp(path: Path, gitdir: Path) -> str:
    """When the worktree was last touched, as an ISO time, once that is past its idle limit; else an empty string."""
    last = touched(gitdir)
    if last is None or datetime.now(timezone.utc) - last < idle_limit(path):
        return ""
    return last.isoformat()


def lock_check(lock: str, last: datetime | None) -> tuple[str, str]:
    """(why the lock keeps a merged worktree, or an empty string; the rule that released it, or an empty string).

    The lane lock "hart: lane branch ..." keeps it only when its "was" part names a session that runs. Any other
    lock keeps it unless it names a dead session and nothing in the worktree changed since `last` (touched()) for LOCK_IDLE."""
    hart = lock.startswith(HART_LOCK)
    seen = session(lock.partition(WAS)[2] if hart else lock)
    kept = f"locked ({lock[:80]})"
    if seen is None:
        return ("", "") if hart else (kept, "")
    pid, alive = seen
    if alive:
        return kept, ""
    if not hart and (last is None or datetime.now(timezone.utc) - last < LOCK_IDLE):
        return f"{kept}; its session is gone but the worktree changed in the last hour", ""
    return "", f"its session pid {pid} is gone"


def save_progress(path: Path, main: Path) -> list[Path]:
    """Copy the worktree's .claude/progress/*.md notes to the main checkout (a changed note of the same name goes
    beside it as name-<worktree>.md). OSError when a copy fails: the worktree stays."""
    src_dir, dest_dir, written = path / PROGRESS, main / PROGRESS, []
    for src in sorted(src_dir.glob("*.md")) if src_dir.is_dir() else []:
        dest = dest_dir / src.name
        if dest.exists():
            if filecmp.cmp(src, dest, shallow=False):
                continue
            dest = dest_dir / f"{src.stem}-{path.name}{src.suffix}"
            if dest.exists() and filecmp.cmp(src, dest, shallow=False):
                continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        written.append(dest)
    return written
