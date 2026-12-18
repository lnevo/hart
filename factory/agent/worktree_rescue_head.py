"""make wt-rm's head pin (wiki/AGENTS_GIT.md rule 4)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from types import ModuleType

from worktree_git import git_run

PREFIX = "refs/rescue/"


def topic(tree) -> str:
    # why: a branch names its own rescue ref; a detached tree has only its folder name
    return tree.branch or os.path.basename(os.path.normpath(tree.path))


def needed(wt: ModuleType, tree, main: str) -> bool:
    branch = wt.default_branch(main)
    return not wt.pushed(tree, main, f"origin/{branch}" if branch else None)


def _resolves(ref: str, head: str, main: str) -> bool:
    held = git_run("rev-parse", "--verify", "-q", ref, cwd=main)
    return held.returncode == 0 and held.stdout.strip() == head


def save_head(tree, main: str, now: datetime | None = None) -> tuple[str | None, str | None]:
    # why: (ref, None) once written, else (None, why not); a taken ref is kept and <topic>-<stamp> tried, as the sweep does
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%S")
    now_head = git_run(
        "rev-parse", "--verify", "-q", "HEAD", cwd=tree.path
    )  # why: a session may have committed since the listing
    head = now_head.stdout.strip() if now_head.returncode == 0 else ""
    if not head:
        return None, "its head commit cannot be read"
    errors = []
    for ref in (f"{PREFIX}{topic(tree)}", f"{PREFIX}{topic(tree)}-{stamp}"):
        if _resolves(ref, head, main):
            return ref, None  # why: an earlier save of this same head
        done = git_run("update-ref", ref, head, "", cwd=main)  # why: the empty old value refuses a ref that exists
        if done.returncode == 0 and _resolves(ref, head, main):
            return ref, None
        errors.append(done.stderr.strip() or f"{ref} does not resolve to {head[:8]}")
    return None, "; ".join(e for e in errors if e) or "git update-ref failed"
