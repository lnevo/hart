"""Which worktrees are in use right now, for the worktree sweep (factory/agent/worktrees.py) and housekeeping.

A worktree is busy while a live process other than the sweep has its current folder in it (one `lsof -d cwd` scan, or
/proc/<pid>/cwd); with no scan every worktree is busy. `Busy.judge` names each holder of a merged one with its kind
(one `ps -A`): PROTECTED kinds (Claude, JMRI, PanelPro, the LCOS bridge, ssh, MQTT, Java) are never ended; an
http.server, idle shell (no child, no script) or watcher (SAFE_KINDS) whose parent is gone is stale; its line gives
`kill <pid>`. Past HOLDER_AGE after the merge, with every holder stale, the sweep copies the progress files, ends them
(`Busy.end`: SIGTERM, then SIGKILL; a changed process or a failed `ps` refuses) and removes the worktree.

`agent_lock_released`: a live session's lock does not keep a Claude Code agent worktree (folder `agent-*`, lock text
"claude agent") whose branch's PR merged over AGENT_LOCK_AGE ago, whose commit is on the default branch, with no
rebase, bisect or merge stopped in it and no uncommitted or untracked changes. A session locks its agents' worktrees
until it ends, often hours after the work merged. A dead session's lock is lifted by worktrees.lock_held after the
30-minute grace. The busy check still applies first; any other locked worktree keeps worktrees.lock_held's rule.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

AGENT_PREFIX = "agent-"  # Claude Code's own agent worktrees (also worktree_rules.AGENT_PREFIX)
AGENT_LOCK = "claude agent"  # the start of Claude Code's lock text for an agent worktree
HART_LOCK, WAS = "hart:", "; was: "
LSOF_TIMEOUT = 20
# How long after its PR merged a live session's agent worktree is kept: a coordinator often resumes an agent for
# review fixes within the first hour or two after the merge; past this, the merged work is on main and the lock
# protects nothing.
AGENT_LOCK_AGE = timedelta(hours=2)
RELEASED = (
    f"; its live session's agent lock released (merged over {AGENT_LOCK_AGE.total_seconds() / 3600:g} hours ago, "
    "clean, no process in it)"
)
HOLDER_AGE = timedelta(days=1)
END_WAIT = 5.0
PROTECTED = re.compile(r"claude|jmri|panelpro|decoderpro|lcos|mosquitto|mqtt|java|ssh", re.I)
OWN_PATHS = re.compile(r"\S*/\.claude/(?:worktrees|progress)/\S*")  # why: a worktree path holds ".claude"
SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "fish"})
WATCHERS = frozenset({"fswatch", "entr", "watchexec", "inotifywait"})
SAFE_KINDS = ("http.server", "idle shell", "watcher")
SHELL_FLAGS = re.compile(r"-[il]+|--login")  # why: a shell with any other argument runs a script or command

Run = Callable[..., "subprocess.CompletedProcess[str]"]
Procs = dict[int, tuple[int, str]]


class Waiting(str):
    __slots__ = ()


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


@dataclass(frozen=True)
class Holder:
    pid: int
    ppid: int
    command: str
    kind: str

    @property
    def stale(self) -> bool:
        return self.kind in SAFE_KINDS and self.ppid == 1

    def words(self) -> str:
        parent = "parent gone" if self.ppid == 1 else f"parent {self.ppid}"
        program, _, rest = self.command.partition(" ")
        return f"process {self.pid} ({self.kind}, {parent}: {(os.path.basename(program) + ' ' + rest).strip()[:80]})"


def kind_of(command: str, has_children: bool) -> str:
    if PROTECTED.search(OWN_PATHS.sub("", command)):
        return "protected"
    words = command.split()
    name = os.path.basename(words[0]).lstrip("-").lower() if words else ""
    if name.startswith("python") and words[1:3] == ["-m", "http.server"]:
        return "http.server"
    if name in SHELLS and not has_children and all(SHELL_FLAGS.fullmatch(w) for w in words[1:]):
        return "idle shell"
    if name in WATCHERS or (name == "tail" and {"-f", "-F"} & set(words[1:])):
        return "watcher"
    return "other"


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


def holders_of(pids: list[int], procs: Procs | None) -> list[Holder]:
    if procs is None:
        return [Holder(p, 0, "", "unknown, ps failed") for p in pids]
    parents = {ppid for ppid, _ in procs.values()}
    held = []
    for pid in pids:
        ppid, command = procs.get(pid, (0, ""))
        held.append(Holder(pid, ppid, command, kind_of(command, pid in parents) if command else "unknown, gone"))
    return held


Scan = Callable[[], "list[tuple[int, str]] | None"]


class Busy:
    """One scan of the processes; `why(path)` says what holds a worktree, or None. With `load`,
    the scan is made at the first `why` call, so a sweep with nothing to remove makes none (`scans` counts them)."""

    def __init__(
        self,
        cwds: list[tuple[int, str]] | None,
        me: int | None = None,
        load: Scan | None = None,
        procs: Callable[[], Procs | None] = list_processes,
        kill: Callable[[int, int], None] = os.kill,
    ):
        self.cwds = cwds
        self.me = os.getpid() if me is None else me
        self.load = load
        self.scans = 0
        self.procs, self.kill = procs, kill
        self.table: Procs | None = None
        self.listed = False
        self.to_end: dict[str, list[Holder]] = {}
        self.ended: dict[str, list[str]] = {}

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

    def judge(self, path: str, merged_for: timedelta) -> str | None:
        pids = self.pids(path)
        if not pids:
            return None if pids == [] else Waiting(self.why(path) or "")
        if not self.listed:
            self.table, self.listed = self.procs(), True
        held = holders_of(pids, self.table)
        mine = ancestors(self.me, self.table or {})
        names = "; ".join(h.words() for h in held[:3]) + (f"; and {len(held) - 3} more" if len(held) > 3 else "")
        kill = "kill " + " ".join(str(h.pid) for h in held)
        if all(h.stale and h.pid not in mine for h in held):
            if merged_for > HOLDER_AGE:
                self.to_end[path] = held
                return None
            return Waiting(
                f"in use by a stale holder: {names}; `{kill}` ends it, and the sweep ends it once the PR has been "
                f"merged {HOLDER_AGE.total_seconds() / 3600:g} hours"
            )
        if all(h.kind in SAFE_KINDS for h in held):
            return f"in use: {names}; `{kill}` ends it when nobody uses it"
        return Waiting(f"in use: {names}")

    def end(self, path: str, wait: float = END_WAIT) -> str | None:
        notes = self.ended.setdefault(path, [])
        for h in self.to_end.get(path, []):
            table = self.procs()
            if table is None:
                return f"ps failed; process {h.pid} not ended"
            now = table.get(h.pid)
            if now is None:
                continue
            if now != (h.ppid, h.command):
                return f"process {h.pid} changed since the scan ({now[1][:60]}); not ended"
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    self.kill(h.pid, sig)
                except ProcessLookupError:
                    break
                except OSError as err:
                    return f"ending process {h.pid} failed: {err}"
                gone = self.gone(h, wait)
                if gone is None:
                    return f"ps failed after {sig.name}; process {h.pid} not known to have exited"
                if gone:
                    break
            else:
                return f"process {h.pid} ({h.kind}) did not exit within {wait:g}s of SIGTERM or of SIGKILL"
            notes.append(f"ended {h.words()}")
        return None

    def gone(self, h: Holder, wait: float) -> bool | None:
        deadline = time.monotonic() + wait
        while True:
            table = self.procs()
            if table is None:
                return None
            if table.get(h.pid) != (h.ppid, h.command):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.1)


def is_agent_lock(path: str, reason: str) -> bool:
    """A Claude Code agent worktree locked by its session: folder agent-*, lock text starting "claude agent"."""
    folder = os.path.basename(os.path.normpath(path))
    return folder.startswith(AGENT_PREFIX) and claude_text(reason).startswith(AGENT_LOCK)


def claude_text(reason: str) -> str:
    return reason.partition(WAS)[2] if reason.startswith(HART_LOCK) else reason


def agent_lock_released(
    path: str,
    reason: str,
    pr_merged: bool,
    merged_for: timedelta,
    on_base: Callable[[], bool],
    stopped: Callable[[], bool],
    dirty: Callable[[], bool],
) -> bool:
    """Whether a live agent lock no longer keeps this worktree (module docstring): `merged_for` is the time since
    its PR merged. The reads run cheapest first."""
    return (
        is_agent_lock(path, reason)
        and pr_merged
        and merged_for > AGENT_LOCK_AGE
        and on_base()
        and not stopped()
        and not dirty()
    )
