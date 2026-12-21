"""make wt-rm: one named worktree removed by the sweep's own path (wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import functools
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import worktree_patch
import worktree_rescue_head
import worktree_rules
from worktree_busy import Busy
from worktree_git import branch_head, ignored_why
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


def refusal(wt: ModuleType, tree, force_lock: bool, busy: Busy, allow_dirty: bool = False) -> str | None:
    # why: the sweep's own keep rules (worktrees.plan, why_open, Busy); a named removal skips only the merge test
    if tree.locked and not force_lock and wt.lock_held(tree):
        return f"{lock_words(wt, tree)}; FORCE_LOCK=1 lifts the lock"
    if wt.in_progress(tree.path):
        return "a rebase, merge, bisect or cherry-pick is stopped part way in it"
    # why: only make ready's pr-body*.md counts as clean; remove_worktree drops it. --save-patch writes the changes out first
    if not allow_dirty and wt.is_dirty(tree.path):
        return "it has uncommitted or untracked changes"
    if why := ignored_why(tree.path):
        return why
    return busy.why(tree.path)


def prepare(
    wt: ModuleType, tree, main: str, save_patch: Path | bool
) -> tuple[worktree_rules.Rescue | None, str | None, str | None]:
    # why: returns (changes patch, pinned commits ref, why kept): the saves made before anything is removed
    changes = None
    if save_patch:  # why: opt-in; the same refusals stand, and changes are written out before anything is removed
        if why := worktree_patch.open_pr(tree, main):
            return None, None, why
        home = save_patch if isinstance(save_patch, Path) else None
        changes, why = worktree_patch.save(tree, main, home=home)
        if changes is None:
            return None, None, why
    saved = None
    if worktree_rescue_head.needed(wt, tree, main):  # why: commits no remote holds are pinned before removal
        saved, why = worktree_rescue_head.save_head(tree, main)
        if saved is None:
            return None, None, f"commits on no remote branch, and writing their rescue ref failed: {why}"
    return changes, saved, None


def gone_words(tree, main: str) -> str:
    if not tree.branch:
        return f"detached {tree.head[:8]}, no branch"
    if branch_head(tree.branch, main) is None:
        return f"branch {tree.branch} deleted"
    return f"branch {tree.branch} kept: it has commits on no remote branch and not on the main checkout's branch"


@dataclass(frozen=True)
class Lift:
    force_lock: bool = False
    save_patch: Path | bool = False  # why: a Path is where the patch goes (the tests'); True is the default folder


def remove_named(
    wt: ModuleType, target: str, lift: Lift = Lift(), cwd: str | None = None, busy: Busy | None = None
) -> tuple[bool, str]:
    # why: `wt` is the worktrees module (it imports this file lazily); its rules and the tests' patches apply here
    cwd = os.path.realpath(cwd or os.getcwd())
    tree, main, why = find(wt, target, cwd)
    if tree is None:
        return False, f"kept {target}: {why}"
    if wt.inside(tree.path, [cwd]):
        return False, f"kept {tree.path}: it holds the current folder; run make wt-rm from another checkout"
    busy = busy or Busy.scan()
    why = refusal(wt, tree, lift.force_lock, busy, allow_dirty=bool(lift.save_patch))
    changes, saved, why = (None, None, why) if why else prepare(wt, tree, main, lift.save_patch)
    if why:
        return False, f"kept {tree.path}: {why}"
    tree.note = worktree_rules.Note(worktree_rules.NO_PR)  # why: branch_delete_flag then gives -D only once pushed
    why, notes = wt.remove_one(tree, main, busy, Clock(), changes)
    if why:
        return False, f"kept {tree.path}: {why}" + (f"; its commits are pinned at {saved}" if saved else "")
    gone = gone_words(tree, main)
    notes = [n for n in notes if not n.startswith("branch delete failed")]  # why: the kept-branch words say it
    pinned = (
        f"; its unpushed commits are also pinned at {saved} (git branch <name> {saved} restores them)" if saved else ""
    )
    patched = f"; its changes are saved at {changes.ref}" if changes else ""  # why: ref names a staged patch too
    return True, f"removed {tree.path}; {gone}{pinned}{patched}" + "".join(f"; {n}" for n in notes)


def cli(wt: ModuleType, target: str, force_lock: bool, save_patch: bool = False) -> int:
    removed, line = remove_named(wt, target, Lift(force_lock, save_patch))
    print(line, file=None if removed else sys.stderr)
    return 0 if removed else 1


def remove_one(
    wt: ModuleType, tree, main: str, busy: Busy, saved: worktree_rules.Rescue | None = None
) -> tuple[str | None, list[str]]:
    """Remove one planned worktree: (None, notes) once gone, else (why kept, [])."""
    if tree.locked:  # planned only once its lock no longer binds (lock_held), make ready's own included
        unlocked = wt.git_run("worktree", "unlock", tree.path, cwd=main)
        if unlocked.returncode != 0:
            return f"git worktree unlock refused: {unlocked.stderr.strip()}", []
    refused: str | None
    try:
        kept_progress = wt.progress_keep.save(tree.path, main)
    except OSError as err:
        refused = f"copying its progress files failed: {err}"
    else:
        remover = functools.partial(wt.remove_saved, saved=saved) if saved else wt.remove_worktree
        refused = ignored_why(tree.path) or busy.end(tree.path)  # why: ignored files may appear after the plan
        refused = refused or (remover(tree.path, main) if os.path.isdir(tree.path) else None)
    if refused:
        if tree.locked:  # put the lock back as it was, so the refusal changes nothing
            wt.git_run("worktree", "lock", "--reason", tree.lock_reason, tree.path, cwd=main)
        return refused + "".join(f"; {note}" for note in busy.ended.get(tree.path, [])), []
    cleanup = busy.ended.get(tree.path, []) + wt.after_removal(tree, main)
    wt.record_removed(tree)
    return None, cleanup + [f"progress file {p.name} kept in the main checkout" for p in kept_progress]


def remove_saved(wt: ModuleType, path: str, main: str, saved: worktree_rules.Rescue) -> str | None:
    try:
        same = worktree_rules.working_tree(path) == saved.tree
    except worktree_rules.RescueError as err:
        return f"its changes could not be read again: {err}"
    if not same:
        return "changes appeared since they were saved"
    if why := wt.submodule_risk(path, main):
        return f"not removed ({why})"
    forced = wt.git_run("worktree", "remove", "--force", path, cwd=main)
    return None if forced.returncode == 0 else f"forced remove failed: {forced.stderr.strip()}"


def remove_worktree(wt: ModuleType, path: str, main: str) -> str | None:
    """Remove one planned worktree; None when it is gone, else why it was kept.

    git refuses any worktree with a submodule checked out, and check.sh needs one in every
    worktree. Only that refusal is forced, and only when the worktree is still clean and no
    submodule holds work that exists nowhere else.
    """
    wt.drop_leftovers(path)  # why: git worktree remove refuses any untracked file
    done = wt.git_run("worktree", "remove", path, cwd=main)
    if done.returncode == 0:
        return None
    refusal = done.stderr.strip()
    if "submodule" not in refusal:
        return f"git worktree remove refused: {refusal}"
    if wt.is_dirty(path):
        return "git worktree remove refused: changes appeared since the plan"
    why = wt.submodule_risk(path, main)
    if why:
        return f"git worktree remove refused ({why})"
    forced = wt.git_run("worktree", "remove", "--force", path, cwd=main)
    return None if forced.returncode == 0 else f"forced remove failed: {forced.stderr.strip()}"
