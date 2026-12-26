"""The worktree listing, lock, dirty and busy checks that status, orient, reconcile and housekeeping read."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status", "factory")
import ship_locks  # noqa: E402
from git_cmd import GitCommandError, git  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HART_LOCK, WAS = "hart:", "; was: "
LSOF_TIMEOUT = 20
LOCK_PID = re.compile(r"\bpid (\d{1,9})\b")
LOCK_START = re.compile(r"\bstart (\w{3} \w{3} +\d{1,2} \d{2}:\d{2}:\d{2} \d{4})\b")
LOCK_IDLE = timedelta(hours=1)  # a dead session's worktree must also be untouched this long
LEFTOVER = re.compile(r"\?\? (pr-body[^/\"]*\.md)")  # make ready's BODY_FILE, left untracked at the top of a worktree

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


def claude_text(reason: str) -> str:
    return reason.partition(WAS)[2] if reason.startswith(HART_LOCK) else reason


def pid_running(pid: int) -> bool:
    """Whether a process with this id exists. Anything but a clear "no such process" counts as running, so an
    odd answer keeps the worktree."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (OSError, OverflowError, ValueError):
        return True
    return True


def process_start(pid: int) -> datetime | None:
    """When the process started (local time, as ps prints it), or None when ps cannot say."""
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
        return datetime.strptime(" ".join(out.stdout.split()), "%a %b %d %H:%M:%S %Y")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def lock_session_gone(reason: str) -> bool:
    """Whether the lock text names a session that has exited: its pid runs no process, or runs one that started
    at another time than the lock records (the pid was reused), read as local time or as UTC. Unparseable text
    never counts as gone."""
    m = LOCK_PID.search(reason)
    if m is None:
        return False
    pid = int(m.group(1))
    if not pid_running(pid):
        return True
    s = LOCK_START.search(reason)
    if s is None:
        return False
    try:
        recorded = datetime.strptime(" ".join(s.group(1).split()), "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return False
    started = process_start(pid)
    if started is None:
        return False
    # Claude Code writes the start time in UTC, ps prints local time; either reading of the same moment matches.
    started_utc = started.astimezone(timezone.utc).replace(tzinfo=None)
    return min(abs((t - recorded).total_seconds()) for t in (started, started_utc)) > 2


def idle_since(path: str) -> datetime | None:
    """The latest change time of the worktree's own git files (HEAD, index), or None when unreadable."""
    try:
        gitdir = Path(path) / ".git"
        base = Path(gitdir.read_text().split("gitdir:", 1)[1].strip()) if gitdir.is_file() else gitdir
        stamps = [f.stat().st_mtime for f in (base / "HEAD", base / "index") if f.exists()]
        return datetime.fromtimestamp(max(stamps), timezone.utc) if stamps else None
    except (OSError, IndexError):
        return None


def lock_held(tree: Worktree, now: datetime | None = None) -> bool:
    """Whether the worktree's lock still binds.

    Claude Code locks each agent worktree to its session's pid so the agent can be resumed. Once that session has
    exited the lock no longer binds when nothing in the worktree changed for LOCK_IDLE (a guard for a sweep that
    cannot see the session's process, such as one in another pid namespace). A live session's lock, or one with no
    pid, still binds; make ready's "hart:" lock binds only through the Claude Code text it keeps (claude_text)."""
    if not tree.locked or (tree.lock_reason.startswith(HART_LOCK) and not claude_text(tree.lock_reason)):
        return False
    if not lock_session_gone(tree.lock_reason):
        return True
    last = idle_since(tree.path)
    now = now or datetime.now(timezone.utc)
    return last is None or now - last < LOCK_IDLE


def leftovers(path: str) -> list[str] | None:
    lines = git("--no-optional-locks", "status", "--porcelain", "--untracked-files=normal", cwd=path).splitlines()
    names = [m.group(1) for line in lines if (m := LEFTOVER.fullmatch(line))]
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
