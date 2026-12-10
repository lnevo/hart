"""make wt-rm: one named worktree removed by the sweep's own path (wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import os
import sys
from types import ModuleType

import worktree_rules
from worktree_busy import Busy
from progress_keep import PROGRESS
from worktree_git import GitCommandError, branch_head, git
from worktree_mirrors import MIRRORS
from worktree_sweep_types import Clock


def find(wt: ModuleType, target: str, cwd: str):
    # why: returns (worktree, main checkout, None) or (None, main checkout, why refused)
    trees = wt.worktrees()
    main = trees[0].path
    if not target.strip():
        return None, main, "no worktree named: make wt-rm WT=<path or folder under .claude/worktrees>"
    if os.sep in target or target in (".", ".."):
        path = os.path.realpath(os.path.join(cwd, target))
    else:  # why: a bare name is a folder under the main checkout's .claude/worktrees/
        path = os.path.realpath(os.path.join(main, ".claude", "worktrees", target))
    if path == os.path.realpath(main):
        return None, main, "it is the main checkout"
    tree = next((t for t in trees[1:] if os.path.realpath(t.path) == path), None)
    if tree is None:
        return None, main, "git lists no worktree there (git worktree list)"
    return tree, main, None


def lock_words(wt: ModuleType, tree) -> str:
    m = wt.LOCK_PID.search(tree.lock_reason)
    if m is None:
        return f"locked ({tree.lock_reason or 'no reason given'})"
    pid = m.group(1)
    if wt.lock_session_gone(tree.lock_reason):
        return f"locked by session pid {pid}, which has exited, but the worktree changed within the last hour"
    return f"locked by session pid {pid}, which is still running"


CACHES = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"})


def saved_note(rel: str, full: str) -> bool:
    # why: progress_keep.save copies only *.md files at the top of .claude/progress/
    return os.path.dirname(rel) == PROGRESS and rel.endswith(".md") and os.path.isfile(full)


def unsaved(rel: str, full: str) -> list[str]:
    # why: removal may drop mirror links, caches and progress notes (remove_one saves them); anything else is work
    if rel in MIRRORS:
        return [] if os.path.islink(full) else [rel]  # why: a real folder there holds the worktree's own files
    if rel == PROGRESS and os.path.isdir(full) and not os.path.islink(full):
        return [n for name in sorted(os.listdir(full)) for n in unsaved(f"{rel}/{name}", f"{full}/{name}")]
    if saved_note(rel, full) or CACHES.intersection(rel.split("/")):
        return []
    return [rel]


def ignored_files(tree_path: str) -> list[str]:
    # why: git worktree remove deletes ignored files, and is_dirty lists untracked files only
    out = git("--no-optional-locks", "status", "--porcelain", "-z", "--ignored=matching", cwd=tree_path)
    found: list[str] = []
    for entry in out.split("\0"):
        if entry.startswith("!! "):
            rel = entry[3:].rstrip("/")
            found += unsaved(rel, os.path.join(tree_path, rel))
    return found


def refusal(wt: ModuleType, tree, main: str, force_lock: bool, busy: Busy) -> str | None:
    # why: the sweep's own keep rules (worktrees.plan, why_open, Busy); a named removal skips only the merge test
    if tree.locked and not force_lock and wt.lock_held(tree):
        return f"{lock_words(wt, tree)}; FORCE_LOCK=1 lifts the lock"
    if wt.in_progress(tree.path):
        return "a rebase, merge, bisect or cherry-pick is stopped part way in it"
    if wt.is_dirty(tree.path):  # why: only make ready's pr-body*.md counts as clean; remove_worktree drops it
        return "it has uncommitted or untracked changes"
    try:
        ignored = ignored_files(tree.path)
    except GitCommandError as err:
        return f"git could not list its ignored files: {err}"
    if ignored:
        more = f" and {len(ignored) - 5} more" if len(ignored) > 5 else ""
        return f"it has gitignored files that removal would delete: {', '.join(ignored[:5])}{more}"
    if not tree.branch:
        branch = wt.default_branch(main)
        if not wt.pushed(tree, main, f"origin/{branch}" if branch else None):
            return "detached, with a commit on no remote branch: removing it would lose that commit"
    return busy.why(tree.path)


def remove_named(
    wt: ModuleType, target: str, force_lock: bool = False, cwd: str | None = None, busy: Busy | None = None
) -> tuple[bool, str]:
    # why: `wt` is the worktrees module (it imports this file lazily); its rules and the tests' patches apply here
    cwd = os.path.realpath(cwd or os.getcwd())
    tree, main, why = find(wt, target, cwd)
    if tree is None:
        return False, f"kept {target}: {why}"
    if wt.inside(tree.path, [cwd]):
        return False, f"kept {tree.path}: it holds the current folder; run make wt-rm from another checkout"
    busy = busy or Busy.scan()
    why = refusal(wt, tree, main, force_lock, busy)
    if why:
        return False, f"kept {tree.path}: {why}"
    tree.note = worktree_rules.Note(worktree_rules.NO_PR)  # why: branch_delete_flag then gives -D only once pushed
    why, notes = wt.remove_one(tree, main, busy, Clock())
    if why:
        return False, f"kept {tree.path}: {why}"
    if not tree.branch:
        gone = f"detached {tree.head[:8]}, no branch"
    elif branch_head(tree.branch, main) is None:
        gone = f"branch {tree.branch} deleted"
    else:
        gone = f"branch {tree.branch} kept: it has commits on no remote branch and not on the main checkout's branch"
    notes = [n for n in notes if not n.startswith("branch delete failed")]  # why: the kept-branch words say it
    return True, f"removed {tree.path}; {gone}" + "".join(f"; {n}" for n in notes)


def cli(wt: ModuleType, target: str, force_lock: bool) -> int:
    removed, line = remove_named(wt, target, force_lock)
    print(line, file=None if removed else sys.stderr)
    return 0 if removed else 1
