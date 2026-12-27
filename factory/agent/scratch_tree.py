"""A detached worktree in a temporary folder, removed when its maker ends: normally, with an error or by a stop signal."""

from __future__ import annotations

import shutil
import signal
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from git_cmd import GitCommandError, git, git_try

STOPS = (signal.SIGTERM, signal.SIGHUP)


def _stop(signum: int, _frame: object) -> None:
    raise SystemExit(128 + signum)


@contextmanager
def scratch_tree(repo: Path, prefix: str, commit: str, error: type[Exception] = GitCommandError) -> Iterator[Path]:
    old = {s: signal.getsignal(s) for s in (*STOPS, signal.SIGINT)}
    parent: Path | None = None
    try:
        for s in STOPS:
            if old[s] != signal.SIG_IGN:
                signal.signal(s, _stop)
        parent = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
        tree = parent / "tree"
        git("worktree", "add", "--detach", str(tree), commit, cwd=repo, error=error, timeout=120)
        yield tree
    finally:
        for s in old:
            signal.signal(s, signal.SIG_IGN)
        try:
            if parent:
                remove = ("worktree", "remove", "--force", "--force", str(parent / "tree"))
                done = git_try(*remove, cwd=repo)
                shutil.rmtree(parent, ignore_errors=True)
                if done is None or done.returncode:
                    git_try(*remove, cwd=repo)  # why: drops our record alone; prune drops every missing one
                if parent.exists():
                    print(f"the temporary folder {parent} could not be removed", file=sys.stderr)
        finally:
            for s, handler in old.items():
                signal.signal(s, handler)
