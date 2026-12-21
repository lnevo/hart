"""make wt-rm --save-patch: a tree's changes written to a patch file before its removal (wiki/AGENTS_GIT.md).

The patch is the tree's tracked and untracked changes against HEAD (`git diff --binary`, read through a temporary
index so the tree is not touched). The notes file lists the untracked files and the commits not on origin/main.
Both go to ~/.cache/hart/worktree-patches/<folder>-<date>.patch and <folder>-<date>-commits.txt.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import worktree_rules
from worktree_git import git_run

PATCH_DIR = Path.home() / ".cache" / "hart" / "worktree-patches"
MAX_UNTRACKED = 5 * 1024 * 1024  # bytes per untracked file; a larger one is not saved, so the removal is refused


def untracked(path: str) -> list[str]:
    done = git_run("ls-files", "--others", "--exclude-standard", "-z", cwd=path)
    if done.returncode != 0:
        raise worktree_rules.RescueError(f"git ls-files: {done.stderr.strip()}")
    return [n for n in done.stdout.split("\0") if n]


def too_large(path: str, names: list[str]) -> list[str]:
    big = []
    for name in names:
        try:
            if os.lstat(os.path.join(path, name)).st_size > MAX_UNTRACKED:
                big.append(name)
        except OSError:
            continue  # why: gone since the listing; the removal compares the tree again
    return big


def open_pr(tree, main: str) -> str | None:
    if not tree.branch:
        return None
    branches = worktree_rules.open_branches(main)
    if branches is None:
        return "GitHub could not be asked whether its branch has an open PR"
    if tree.branch in branches:
        return f"its branch {tree.branch} has an open PR"
    return None


def save(
    tree, main: str, now: datetime | None = None, home: Path | None = None
) -> tuple[worktree_rules.Rescue | None, str | None]:
    """(Rescue naming the patch, None) once the files are written, else (None, why not)."""
    folder = os.path.basename(os.path.normpath(tree.path))
    try:
        names = untracked(tree.path)
        if big := too_large(tree.path, names):
            shown = ", ".join(big[:3]) + (f" and {len(big) - 3} more" if len(big) > 3 else "")
            return None, f"untracked files over {MAX_UNTRACKED // (1024 * 1024)} MB are not saved: {shown}"
        state = worktree_rules.working_tree(tree.path)
        body = worktree_rules._git_bytes("diff", "--binary", "HEAD", state, cwd=tree.path)
    except worktree_rules.RescueError as err:
        return None, f"saving its changes as a patch failed: {err}"
    stamp = (now or datetime.now()).strftime("%Y%m%d")
    folder_out = home or PATCH_DIR
    base = folder_out / f"{folder}-{stamp}"
    n = 1
    while base.with_suffix(".patch").exists() or Path(f"{base}-commits.txt").exists():
        n += 1
        base = folder_out / f"{folder}-{stamp}-{n}"
    commits = git_run("log", "--format=%H %s", "origin/main..HEAD", cwd=tree.path)
    lines = ["untracked files:", *(names or ["(none)"]), "", "commits not on origin/main:"]
    lines += commits.stdout.splitlines() if commits.returncode == 0 else [f"(git log failed: {commits.stderr.strip()})"]
    try:
        folder_out.mkdir(parents=True, exist_ok=True)
        base.with_suffix(".patch").write_bytes(body)
        Path(f"{base}-commits.txt").write_text("\n".join(lines) + "\n")
    except OSError as err:
        return None, f"writing its patch under {folder_out} failed: {err}"
    return worktree_rules.Rescue(str(base.with_suffix(".patch")), base.with_suffix(".patch"), state), None
