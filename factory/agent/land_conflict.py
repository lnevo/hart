#!/usr/bin/env hart-python
"""make land's conflict STOP text (wiki/decisions/ADR-042-strict-off-main-push-run-watched.md)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
UPSTREAM = "origin/main"
TIMEOUT = 60
SHOWN = 6

Git = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]


def git_in(root: Path) -> Git:
    def run(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=TIMEOUT)

    return run


def worktree_of(git: Git, branch: str) -> str:
    out = git(["worktree", "list", "--porcelain"])
    if out.returncode != 0:
        return ""
    path = ""
    for line in out.stdout.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree ") :]
        elif line == f"branch refs/heads/{branch}":
            return path
    return ""


def conflicted(git: Git, head: str) -> tuple[str, list[str]] | None:
    main = git(["rev-parse", "--verify", "--quiet", f"{UPSTREAM}^{{commit}}"])
    if main.returncode != 0 or git(["cat-file", "-e", f"{head}^{{commit}}"]).returncode != 0:
        return None
    tree = git(["merge-tree", "--write-tree", "--name-only", "--no-messages", UPSTREAM, head])
    if tree.returncode not in (0, 1):
        return None
    files = list(dict.fromkeys(line for line in tree.stdout.splitlines()[1:] if line.strip()))
    if tree.returncode == 1 and not files:
        return None
    return main.stdout.strip(), files


def explain(branch: str, head: str, number: int, git: Git) -> str:
    try:
        if git(["fetch", "--quiet", "origin", "main"]).returncode != 0:
            return ""
        git(["fetch", "--quiet", "origin", branch])  # why: a gone branch still leaves the head, if git has it
        found = conflicted(git, head)
        where = worktree_of(git, branch)
    except (OSError, subprocess.SubprocessError):
        return ""
    if found is None:
        return ""
    main, files = found
    at = f"{UPSTREAM} at {main[:12]}"
    place = f"in {where}" if where else f"in a worktree on {branch} (make wt TOPIC=<topic>, then git switch {branch})"
    if not files:
        return (
            f"; a local merge of {head[:12]} with {at} is clean, so GitHub's answer is stale or main moved: "
            f"make land PR={number} again, or {place} run make sync-main, then make ready"
        )
    more = f" and {len(files) - SHOWN} more" if len(files) > SHOWN else ""
    return (
        f"; {len(files)} file(s) conflict with {at}: {', '.join(files[:SHOWN])}{more}. {place}: make sync-main, "
        "edit those files, make sync-main CONTINUE=1, then make ready"
    )


def diagnose(root: Path = ROOT) -> Callable[[str, str, int], str]:
    return lambda branch, head, number: explain(branch, head, number, git_in(root))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) not in (2, 3):
        print("usage: land_conflict.py BRANCH HEAD [PR]", file=sys.stderr)
        return 2
    number = int(args[2]) if len(args) == 3 else 0
    print(explain(args[0], args[1], number, git_in(ROOT)) or "git could not say")
    return 0


if __name__ == "__main__":
    sys.exit(main())
