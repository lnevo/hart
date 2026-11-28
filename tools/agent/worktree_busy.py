"""Which worktrees are in use right now, for the worktree sweep (tools/agent/worktrees.py) and housekeeping.

A worktree is busy, and no sweep removes it, while:
- a live process has its current folder at or under the worktree (one `lsof -d cwd` call for every process; on a
  system without lsof, /proc/<pid>/cwd). The sweep's own process does not count. When no scan can be made, every
  worktree counts as busy, so a sweep that cannot look removes nothing.
- a live ticket in the land queue (tools/agent/land_queue.py) names it as its checkout, or its job's PID is alive
  and its current folder is in it (the process scan covers that). A ticket from older code names no checkout; its
  job is still covered by the process scan.

`agent_lock_released` is the one case where a live session's lock does not keep a worktree: a Claude Code agent
worktree (folder `agent-*`, lock text "claude agent") whose branch's PR merged over AGENT_LOCK_AGE ago, whose commit
is on the default branch, with no rebase, bisect or merge stopped in it and no uncommitted or untracked changes. A
session locks its agents' worktrees until the session ends, which can be many hours after the agent's work merged.
A dead session's lock is lifted by worktrees.lock_held, after the sweep's 30-minute grace as for any worktree. The
busy check above still applies first. Any other locked worktree, and any worktree outside the agent-* names, keeps
the lock rule of worktrees.lock_held.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from land_queue import QUEUE_DIR, LandQueue, pid_alive  # noqa: E402

AGENT_PREFIX = "agent-"  # Claude Code's own agent worktrees (also worktree_rules.AGENT_PREFIX)
AGENT_LOCK = "claude agent"  # the start of Claude Code's lock text for an agent worktree
LSOF_TIMEOUT = 20
# How long after its PR merged a live session's agent worktree is kept: a coordinator often resumes an agent for
# review fixes within the first hour or two after the merge; past this, the merged work is on main and the lock
# protects nothing.
AGENT_LOCK_AGE = timedelta(hours=2)

Run = Callable[..., "subprocess.CompletedProcess[str]"]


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


def ticket_checkouts(queue_dir: Path = QUEUE_DIR) -> list[tuple[int, str]]:
    """(ticket number, checkout) for each ticket in the land queue whose job PID is alive and that names its
    checkout."""
    return [(t.number, t.checkout) for t in LandQueue(queue_dir, lambda _line: None).tickets()
            if t.checkout and t.pid is not None and pid_alive(t.pid)]


Scan = Callable[[], "tuple[list[tuple[int, str]] | None, list[tuple[int, str]]]"]


class Busy:
    """One scan of the processes and the land queue; `why(path)` says what holds a worktree, or None. With `load`,
    the scan is made at the first `why` call, so a sweep with nothing to remove makes none (`scans` counts them)."""

    def __init__(self, cwds: list[tuple[int, str]] | None, tickets: list[tuple[int, str]], me: int | None = None,
                 load: Scan | None = None):
        self.cwds = cwds
        self.tickets = tickets
        self.me = os.getpid() if me is None else me
        self.load = load
        self.scans = 0

    @classmethod
    def scan(cls, queue_dir: Path = QUEUE_DIR) -> Busy:
        """A Busy that scans the processes and `queue_dir` when first asked."""
        def load() -> tuple[list[tuple[int, str]] | None, list[tuple[int, str]]]:
            try:
                tickets = ticket_checkouts(queue_dir)
            except OSError:
                tickets = []
            return process_cwds(), tickets
        return cls(None, [], load=load)

    def why(self, path: str) -> str | None:
        if self.load is not None:
            self.cwds, self.tickets = self.load()
            self.load = None
            self.scans += 1
        if self.cwds is None:
            return "in use for all the sweep knows: no process scan could be made (lsof or /proc)"
        pids = sorted({pid for pid, folder in self.cwds if pid != self.me and at_or_under(folder, path)})
        if pids:
            shown = ", ".join(str(p) for p in pids[:3]) + (f" and {len(pids) - 3} more" if len(pids) > 3 else "")
            return f"in use: process {shown} runs in it"
        numbers = [n for n, checkout in self.tickets if at_or_under(checkout, path)]
        if numbers:
            return f"in use: land ticket {numbers[0]} runs from it"
        return None


def is_agent_lock(path: str, reason: str) -> bool:
    """A Claude Code agent worktree locked by its session: folder agent-*, lock text starting "claude agent"."""
    return os.path.basename(os.path.normpath(path)).startswith(AGENT_PREFIX) and reason.startswith(AGENT_LOCK)


def agent_lock_released(path: str, reason: str, pr_merged: bool, merged_for: timedelta, on_base: Callable[[], bool],
                        stopped: Callable[[], bool], dirty: Callable[[], bool]) -> bool:
    """Whether a live agent lock no longer keeps this worktree (module docstring): `merged_for` is the time since
    its PR merged. The reads run cheapest first."""
    return (is_agent_lock(path, reason) and pr_merged and merged_for > AGENT_LOCK_AGE and on_base()
            and not stopped() and not dirty())
