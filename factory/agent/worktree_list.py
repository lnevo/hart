"""The worktree listing and the lock's session check that orient, inflight and housekeeping read."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status", "factory")
import ship_locks  # noqa: E402
from git_cmd import GitCommandError, git  # noqa: E402, F401  # why: orient, inflight and housekeeping catch it from here

ROOT = hartlib.root.REPO_ROOT
LOCK_PID = ship_locks.LOCK_PID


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
