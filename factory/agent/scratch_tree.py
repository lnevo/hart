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
PREFIXES = ("hart-triage-", "hart-status-preview-", "hart-stage-test-")  # why: held_prune.py knows a leftover by these


def _stop(signum: int, _frame: object) -> None:
    raise SystemExit(128 + signum)


@contextmanager
def scratch_tree(repo: Path, prefix: str, commit: str, error: type[Exception] = GitCommandError) -> Iterator[Path]:
    if prefix not in PREFIXES:
        raise ValueError(f"{prefix} is not in PREFIXES")
    old = {s: signal.signal(s, _stop) for s in STOPS if signal.getsignal(s) != signal.SIG_IGN}
    old[signal.SIGINT] = signal.getsignal(signal.SIGINT)
    parent = Path(tempfile.mkdtemp(prefix=prefix))
    tree = parent / "tree"
    try:
        git("worktree", "add", "--detach", str(tree), commit, cwd=repo, error=error, timeout=120)
        yield tree
    finally:
        for s in old:
            signal.signal(s, signal.SIG_IGN)
        git_try("worktree", "remove", "--force", "--force", str(tree), cwd=repo)
        shutil.rmtree(parent, ignore_errors=True)
        git_try("worktree", "prune", cwd=repo)
        if parent.exists():
            print(f"the temporary worktree {tree} could not be removed", file=sys.stderr)
        for s, handler in old.items():
            signal.signal(s, handler)
