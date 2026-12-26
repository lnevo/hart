"""The worktree listing, lock, dirty and busy checks that status, orient, reconcile and housekeeping read."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status", "factory")
import ship_locks  # noqa: E402
from git_cmd import GitCommandError, git  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LSOF_TIMEOUT = 20
LOCK_PID = ship_locks.LOCK_PID

Run = Callable[..., "subprocess.CompletedProcess[str]"]
Procs = dict[int, tuple[int, str]]
Scan = Callable[[], "list[tuple[int, str]] | None"]


@dataclass
class Worktree:
    path: str
    head: str
    branch: str | None  # None when detached
    locked: bool = False
    lock_reason: str = ""  # git's lock text; Claude Code's agent locks name the session's "pid N"


def worktrees(cwd: str | Path | None = None, held: bool = False) -> list[Worktree]:
    """Every worktree of the repo; the first is the main checkout. One in the sweep's hold folder only with `held`."""
    found, cur = [], None
    for line in git("worktree", "list", "--porcelain", cwd=cwd or ROOT).splitlines() + [""]:
        if line.startswith("worktree "):
            cur = Worktree(line[9:], "", None)
        elif cur and line.startswith("HEAD "):
            cur.head = line[5:]
        elif cur and line.startswith("branch refs/heads/"):
            cur.branch = line[len("branch refs/heads/") :]
        elif cur and line.startswith("locked"):
            cur.locked = True
            cur.lock_reason = line[len("locked") :].strip()
        elif not line and cur:
            found.append(cur)
            cur = None
    return [t for t in found if held or not ship_locks.held(t.path)]


def lock_session_gone(reason: str) -> bool:
    """Whether the lock text names a session that has exited; text that names none never counts as gone."""
    seen = ship_locks.session(reason)
    return seen is not None and not seen[1]


def idle_since(path: str) -> datetime | None:
    """The latest change time of the worktree's own git files (HEAD, index), or None when unreadable."""
    try:
        gitdir = Path(path) / ".git"
        base = Path(gitdir.read_text().split("gitdir:", 1)[1].strip()) if gitdir.is_file() else gitdir
        return ship_locks.touched(base)
    except (OSError, IndexError, ValueError):
        return None


def lock_held(tree: Worktree, now: datetime | None = None) -> bool:
    """Whether the worktree's lock still binds: by the sweep's rule (ship_locks.lock_check), or through a live session
    that a released lock names first."""
    if not tree.locked:
        return False
    last = idle_since(tree.path)
    if last and now:
        last += datetime.now(timezone.utc) - now
    kept, released = ship_locks.lock_check(tree.lock_reason, last)
    return bool(kept or (released and not lock_session_gone(tree.lock_reason)))


def leftovers(path: str) -> list[str] | None:
    lines = git("--no-optional-locks", "status", "--porcelain", "--untracked-files=normal", cwd=path).splitlines()
    names = [m.group(1) for line in lines if (m := ship_locks.LEFTOVER.fullmatch(line))]
    return names if len(names) == len(lines) else None


def is_dirty(path: str) -> bool:
    if not os.path.isdir(path):
        return False
    try:
        return leftovers(path) is None
    except GitCommandError:
        return True  # why: a checkout git cannot read may hold work: keep it


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=LSOF_TIMEOUT)


def parse_lsof(text: str) -> list[tuple[int, str]]:
    """(pid, folder) pairs from `lsof -Fpn` output: a p<pid> line, then n<name> lines for that process."""
    found, pid = [], None
    for line in text.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            found.append((pid, line[1:]))
    return found


def process_cwds(run: Run = _run, proc: Path = Path("/proc")) -> list[tuple[int, str]] | None:
    """The current folder of every process this user can see, as (pid, folder); None when no scan could be made.
    lsof exits 1 when some process could not be read; its output still lists the others."""
    if shutil.which("lsof"):
        try:
            done = run(["lsof", "-nP", "-w", "-a", "-d", "cwd", "-Fpn"])
        except (OSError, subprocess.SubprocessError):
            done = None
        if done is not None and done.stdout.strip():
            return parse_lsof(done.stdout)
    if proc.is_dir():
        found = []
        for entry in proc.iterdir():
            if entry.name.isdigit():
                try:
                    found.append((int(entry.name), os.readlink(entry / "cwd")))
                except OSError:
                    continue
        return found
    return None


def at_or_under(folder: str, tree: str) -> bool:
    folder, tree = os.path.realpath(folder), os.path.realpath(tree)
    return folder == tree or folder.startswith(tree + os.sep)


def parse_ps(text: str) -> Procs:
    found = {}
    for line in text.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            found[int(parts[0])] = (int(parts[1]), parts[2] if len(parts) == 3 else "")
    return found


def list_processes(run: Run = _run) -> Procs | None:
    try:
        done = run(["ps", "-A", "-o", "pid=,ppid=,command="])
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_ps(done.stdout) if done.returncode == 0 and done.stdout.strip() else None


def ancestors(pid: int, procs: Procs) -> set[int]:
    seen: set[int] = set()
    while pid in procs and pid not in seen and pid > 1:
        seen.add(pid)
        pid = procs[pid][0]
    return seen


class Busy:
    """One scan of the processes; `why(path)` says what holds a worktree, or None. With `load`,
    the scan is made at the first `why` call, so a sweep with nothing to remove makes none (`scans` counts them)."""

    def __init__(
        self,
        cwds: list[tuple[int, str]] | None,
        me: int | None = None,
        load: Scan | None = None,
        procs: Callable[[], Procs | None] = list_processes,
    ):
        self.cwds = cwds
        self.me = os.getpid() if me is None else me
        self.load = load
        self.scans = 0
        self.procs = procs
        self.table: Procs | None = None
        self.listed = False

    @classmethod
    def scan(cls) -> Busy:
        """A Busy that scans the processes when first asked."""
        return cls(None, load=lambda: process_cwds(), procs=lambda: list_processes())

    def pids(self, path: str) -> list[int] | None:
        if self.load is not None:
            self.cwds = self.load()
            self.load = None
            self.scans += 1
        if self.cwds is None:
            return None
        return sorted({pid for pid, folder in self.cwds if pid != self.me and at_or_under(folder, path)})

    def why(self, path: str) -> str | None:
        pids = self.pids(path)
        if pids is None:
            return "in use for all the sweep knows: no process scan could be made (lsof or /proc)"
        if pids:
            if mine := self.own_shell(pids):
                return f"your shell is in it: cd out, then run again (process {mine})"
            shown = ", ".join(str(p) for p in pids[:3]) + (f" and {len(pids) - 3} more" if len(pids) > 3 else "")
            return f"in use: process {shown} runs in it"
        return None

    def own_shell(self, pids: list[int]) -> int | None:
        # why: a caller's shell is the parent of the process asking, so the scan's `me` filter does not drop it
        if not self.listed:
            self.table, self.listed = self.procs(), True
        mine = ancestors(self.me, self.table or {})
        return next((p for p in pids if p in mine), None)
