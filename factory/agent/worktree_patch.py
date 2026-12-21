"""A tree's changes saved to ~/.cache/hart/worktree-patches/ before its removal (wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import worktree_rules
from worktree_git import git_run

PATCH_DIR = Path.home() / ".cache" / "hart" / "worktree-patches"
# why: bytes per untracked file; a larger one is not saved, so the removal is refused
MAX_UNTRACKED = 5 * 1024 * 1024
# why: a patch git apply reads, whatever the user's diff.external, color.ui, diff.noprefix or diff.mnemonicPrefix
PLAIN = ("--binary", "--no-ext-diff", "--no-color", "--src-prefix=a/", "--dst-prefix=b/")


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


def nested_repos(path: str, names: list[str]) -> list[str]:
    # why: git lists an untracked repo as one folder and its diff holds only a gitlink, so its files would be lost
    return [n for n in names if os.path.isdir(os.path.join(path, n)) and os.path.exists(os.path.join(path, n, ".git"))]


def staged_apart(path: str) -> bytes | None:
    # why: a change staged and then edited again; the main patch holds only the working tree's version
    done = git_run("diff", "--quiet", cwd=path)
    if done.returncode not in (0, 1):
        raise worktree_rules.RescueError(f"git diff --quiet: {done.stderr.strip() or f'exit {done.returncode}'}")
    if done.returncode == 0:
        return None
    return worktree_rules._git_bytes("diff", "--cached", *PLAIN, cwd=path) or None


def free_base(folder_out: Path, name: str) -> Path:
    # why: Path(f"{base}.patch"), not with_suffix, which cuts a dotted folder name such as plan-5.3f
    base, n = folder_out / name, 1
    while any(Path(f"{base}{end}").exists() for end in (".patch", "-staged.patch", "-commits.txt")):
        n += 1
        base = folder_out / f"{name}-{n}"
    return base


def save(
    tree, main: str, now: datetime | None = None, home: Path | None = None
) -> tuple[worktree_rules.Rescue | None, str | None]:
    folder = os.path.basename(os.path.normpath(tree.path))
    try:
        names = untracked(tree.path)
        if repos := nested_repos(tree.path, names):
            raise worktree_rules.RescueError(
                f"untracked folders that are git repositories are not saved: {', '.join(repos)}"
            )
        if big := too_large(tree.path, names):
            shown = ", ".join(big[:3]) + (f" and {len(big) - 3} more" if len(big) > 3 else "")
            return None, f"untracked files over {MAX_UNTRACKED // (1024 * 1024)} MB are not saved: {shown}"
        state = worktree_rules.working_tree(tree.path)
        body = worktree_rules._git_bytes("diff", *PLAIN, "HEAD", state, cwd=tree.path)
        staged = staged_apart(tree.path)
    except worktree_rules.RescueError as err:
        return None, f"saving its changes as a patch failed: {err}"
    stamp = (now or datetime.now()).strftime("%Y%m%d")
    folder_out = home or PATCH_DIR
    base = free_base(folder_out, f"{folder}-{stamp}")
    patch, staged_patch = Path(f"{base}.patch"), Path(f"{base}-staged.patch")
    commits = git_run("log", "--format=%H %s", "origin/main..HEAD", cwd=tree.path)
    lines = ["untracked files:", *(names or ["(none)"]), "", "commits not on origin/main:"]
    lines += commits.stdout.splitlines() if commits.returncode == 0 else [f"(git log failed: {commits.stderr.strip()})"]
    try:
        folder_out.mkdir(parents=True, exist_ok=True)
        patch.write_bytes(body)
        if staged:
            staged_patch.write_bytes(staged)
        Path(f"{base}-commits.txt").write_text("\n".join(lines) + "\n")
    except OSError as err:
        return None, f"writing its patch under {folder_out} failed: {err}"
    said = f"{patch} (the staged version, apart from the working tree's, at {staged_patch})" if staged else str(patch)
    return worktree_rules.Rescue(said, patch, state), None
