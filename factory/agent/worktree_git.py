from __future__ import annotations

import functools
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from git_cmd import GitCommandError, git
from progress_keep import PROGRESS
from worktree_mirrors import MIRRORS


def git_run(*args: str, cwd: str | Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=120)


def git_ok(*args: str, cwd: str | Path) -> bool:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, timeout=60).returncode == 0


def branch_head(branch: str, cwd: str | Path) -> str | None:
    try:
        return git("rev-parse", "--verify", "-q", f"refs/heads/{branch}", cwd=cwd)
    except GitCommandError:
        return None


def commit_time(commit: str, cwd: str) -> datetime:
    return datetime.fromisoformat(git("log", "-1", "--format=%cI", commit, cwd=cwd))


@functools.cache
def pr_owns(main: str, pr_head: str, head: str) -> bool:
    # why: a worktree made from main under a reused branch name holds the old PR head only as a second parent
    if pr_head == head or git_ok("merge-base", "--is-ancestor", head, pr_head, cwd=main):
        return True
    if not git_ok("merge-base", "--is-ancestor", pr_head, head, cwd=main):
        return False
    try:
        own = git("rev-list", "--first-parent", "--reverse", head, f"^{pr_head}", cwd=main).splitlines()
        return bool(own) and git("rev-parse", f"{own[0]}^1", cwd=main) == pr_head
    except GitCommandError:
        return False


def owned(main: str, prs: list[dict], head: str) -> list[dict]:
    return [pr for pr in prs if pr_owns(main, pr["headRefOid"], head)]


@functools.cache
def extras_on_base(main: str, merged: str, head: str, base: str) -> int | None:
    # why: a merge commit has no patch for git cherry; merge-tree giving base's own tree says it adds nothing
    if not git_ok("merge-base", "--is-ancestor", merged, head, cwd=main):
        return None
    try:
        new = [m for m in git("cherry", base, head, merged, cwd=main).splitlines() if m.startswith("+")]
        merges = git("rev-list", "--merges", head, f"^{merged}", f"^{base}", cwd=main).splitlines()
        if not new and not merges:
            return 0
        same = git("merge-tree", "--write-tree", base, head, cwd=main) == git("rev-parse", f"{base}^{{tree}}", cwd=main)
    except GitCommandError:
        return None
    return 0 if same else len(new) + len(merges)


def inside(path: str, keep: list[str]) -> bool:
    path = os.path.realpath(path)
    for k in keep:
        k = os.path.realpath(k)
        if k == path or k.startswith(path + os.sep):
            return True
    return False


def under(path: str, folder: str) -> bool:
    folder = os.path.realpath(folder)
    return os.path.realpath(path).startswith(folder + os.sep)


# why: make ready's BODY_FILE, left untracked at the top of a lane's worktree; the PR body holds its text
LEFTOVER = re.compile(r"\?\? (pr-body[^/\"]*\.md)")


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


def drop_leftovers(path: str) -> None:
    try:
        names = leftovers(path) or []
    except GitCommandError:
        return
    for name in names:
        Path(path, name).unlink(missing_ok=True)


def default_branch(repo: str) -> str | None:
    try:
        ref = git("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", cwd=repo)
    except GitCommandError:  # why: --quiet gives exit 1 and no message when origin/HEAD is not set
        return None
    return ref.split("/", 1)[1] if ref.startswith("origin/") else None


CACHES = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"})
# why: tool output at the top of every checkout (.gitignore): caches and stamps, and the sweep hook's last report
TOOL_OUTPUT = frozenset({".cache", ".claude/logs"})
# why: removal may drop these gitignored build outputs (ADR-036), each mapped to the command that writes it again
REGENERABLE = {
    "docs/pipeline-map/index.html": "make map (factory/repo/build_pipeline_map.py)",
    "www/library/pipeline-map.html": "make map or make site-data (factory/repo/build_pipeline_map.py)",
    "docs/INDEX.md": "make docs-index (factory/repo/build_docs_index.py)",
    "www/data/tables-browser.json": "make site-data (www/scripts/build_tables_browser.py)",
    "www/data/layout-index.json": "make site-data (www/scripts/build_layout_index.py)",
    "www/data/layout-index-cats.json": "make site-data (www/scripts/build_cats_layout_index.py)",
    "www/data/wiring-inventory.json": "make site-data (www/scripts/build_wiring_json.py)",
    "www/data/lcos-sheets.json": "make site-data (docs/wiring/scripts/lcos_head_rules.py)",
}


def saved_note(rel: str, full: str) -> bool:
    # why: progress_keep.save copies only *.md files at the top of .claude/progress/
    return os.path.dirname(rel) == PROGRESS and rel.endswith(".md") and os.path.isfile(full)


def unsaved(rel: str, full: str) -> list[str]:
    # why: removal may drop mirror links, caches, tool output, REGENERABLE files and progress notes (remove_one saves)
    if rel in REGENERABLE and os.path.isfile(full):
        return []
    if rel in MIRRORS:
        return [] if os.path.islink(full) else [rel]  # why: a real folder there holds the worktree's own files
    if rel == PROGRESS and os.path.isdir(full) and not os.path.islink(full):
        return [n for name in sorted(os.listdir(full)) for n in unsaved(f"{rel}/{name}", f"{full}/{name}")]
    if saved_note(rel, full) or rel in TOOL_OUTPUT or CACHES.intersection(rel.split("/")):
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


def ignored_why(path: str) -> str | None:
    # why: a git or folder read failure keeps the worktree; a missing folder holds nothing to lose
    if not os.path.isdir(path):
        return None
    try:
        found = ignored_files(path)
    except GitCommandError as err:
        return f"git could not list its ignored files: {err}"
    except OSError as err:  # why: unsaved() lists .claude/progress/, which may be unreadable or gone mid-sweep
        return f"its ignored files could not be read: {err}"
    if not found:
        return None
    more = f" and {len(found) - 5} more" if len(found) > 5 else ""
    return f"it has gitignored files that removal would delete: {', '.join(found[:5])}{more}"


def submodule_risk(path: str) -> str | None:
    # why: a forced remove deletes each submodule's git dir (.git/worktrees/<wt>/modules/), branches and stash too
    listed = git_run("submodule", "foreach", "--quiet", "--recursive", 'echo "$displaypath"', cwd=path)
    if listed.returncode != 0:
        return "submodule listing failed"
    for rel in listed.stdout.splitlines():
        sub = os.path.join(path, rel)
        try:
            if os.path.realpath(git("rev-parse", "--show-toplevel", cwd=sub)) != os.path.realpath(sub):
                return f"submodule {rel} is not a readable checkout"
            # why: submodule.<name>.ignore can hide these changes from the parent's status
            if git("--no-optional-locks", "status", "--porcelain", cwd=sub):
                return f"changes in submodule {rel}"
            if git("rev-list", "-n1", "HEAD", "--branches", "--not", "--remotes", cwd=sub):
                return f"submodule {rel} has commits on no remote branch"
        except GitCommandError as err:
            return f"submodule {rel} is not a readable checkout: {err}"
        if git_ok("rev-parse", "-q", "--verify", "refs/stash", cwd=sub):
            return f"submodule {rel} has a stash"
    return None
