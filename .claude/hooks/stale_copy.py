"""The edit guard's stale-copy rule (R6): origin/main changed the file after this worktree last merged it.

`stale` answers for one file. It passes (None) where `make sync-main` is not the way on: outside a linked worktree of a
repo with factory/ship.py, on main or a detached HEAD, during an unfinished merge, rebase, cherry-pick or revert (its
conflicts must be edited), for a file git does not track, and with no origin/main. A git command that fails or
is slow passes too, the fetch included: the rule saves a merge conflict and must not stop work by itself.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess

import inflight_warn

MAIN = "origin/main"
FETCH_STAMP = "hart-main-fetch"
FETCH_WAIT = 5  # why: seconds an edit waits for the fetch; it takes about 0.3 s with GitHub in reach
GIT_WAIT = 10
SHIP = os.path.join("factory", "ship.py")
UNFINISHED = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


def yes(top: str, *args: str) -> bool:
    argv = ["git", "-C", top, "--literal-pathspecs", *args]
    code = subprocess.run(argv, capture_output=True, timeout=GIT_WAIT).returncode
    if code not in (0, 1):
        raise RuntimeError(f"git {' '.join(args)} ended with exit {code}")
    return code == 0


def on_lane_branch(own: str) -> bool:
    if any(os.path.exists(os.path.join(own, name)) for name in UNFINISHED):
        return False
    return inflight_warn.branch_of(own) not in (None, "main")


def fetch_if_old(top: str, common: str) -> None:
    with contextlib.suppress(OSError):  # why: no stamp or no fetch leaves origin/main as it is
        if not inflight_warn.claim(os.path.join(common, FETCH_STAMP)):
            return
        fetch = subprocess.Popen(
            ["git", "-C", top, "fetch", "--quiet", "--no-tags", "--no-auto-maintenance", "--no-recurse-submodules"]
            + ["--no-write-fetch-head", "origin", f"+refs/heads/main:refs/remotes/{MAIN}"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            start_new_session=True,  # why: a slow fetch is stopped with its transport helper
        )
        try:
            fetch.wait(FETCH_WAIT)
        except subprocess.TimeoutExpired:
            os.killpg(fetch.pid, signal.SIGTERM)  # why: not SIGKILL; git removes its ref locks on SIGTERM


def stale(real: str, top: str | None) -> tuple[str, bool] | None:
    """(path from the repo root, whether it has uncommitted changes) when main has a newer copy of the file `real`."""
    dirs = inflight_warn.git_dirs(top) if top else None
    if not top or dirs is None or dirs[0] == dirs[1] or not os.path.isfile(os.path.join(top, SHIP)):
        return None
    if not on_lane_branch(dirs[0]):
        return None
    rel = os.path.relpath(real, top).replace(os.sep, "/")
    fetch_if_old(top, dirs[1])
    # why: this rule saves a merge conflict, so git that fails or is slow here (no merge base in a shallow clone, a
    # lock, a timeout) lets the edit go on; make ready still merges main
    try:
        if not yes(top, "rev-parse", "--verify", "--quiet", f"{MAIN}^{{commit}}"):
            return None
        # why: three dots compare origin/main with its merge base with HEAD, so the lane's own changes do not count
        if yes(top, "diff", "--quiet", f"HEAD...{MAIN}", "--", rel) or not yes(
            top, "ls-files", "--error-unmatch", "--", rel
        ):
            return None
        return rel, not yes(top, "diff", "--quiet", "HEAD", "--", rel)
    except (RuntimeError, OSError, subprocess.TimeoutExpired):
        return None
