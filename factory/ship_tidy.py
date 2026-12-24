from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import NamedTuple

from hartlib.core.paths import main_checkout
from ship_base import ShipError, gh, git, run, say

RESCUE = "refs/rescue/"
SUBMODULES = ("external/model-railroad-skills",)


class Tree(NamedTuple):
    path: Path
    branch: str
    head: str


def trees(main: Path) -> list[Tree]:
    found, cur = [], {}
    for line in [*git(main, "worktree", "list", "--porcelain").splitlines(), ""]:
        key, _, value = line.partition(" ")
        if line:
            cur[key] = value
        elif cur.get("worktree"):
            branch = cur.get("branch", "").removeprefix("refs/heads/")
            found.append(Tree(Path(cur["worktree"]), branch, cur.get("HEAD", "")))
            cur = {}
    return [t for t in found if t.path.parent == main / ".claude/worktrees"]


def open_pr(main: Path, branch: str) -> str:
    done = gh(main, "pr", "list", "--head", branch, "--state", "open", "--json", "number", check=False)
    try:
        return ", ".join(f"#{p['number']}" for p in json.loads(done.stdout)) if done.returncode == 0 else "unreadable"
    except ValueError:
        return "unreadable"


def merged(main: Path, tree: Tree) -> bool:
    done = gh(main, "pr", "list", "--head", tree.branch, "--state", "merged", "--json", "number", check=False)
    try:
        listed = done.returncode == 0 and bool(json.loads(done.stdout))
    except ValueError:
        listed = False
    ancestor = ["git", "merge-base", "--is-ancestor", tree.head, "origin/main"]
    # why: a fresh worktree sits on origin/main too; only a merged PR of the branch makes it merged
    return listed and bool(tree.head) and subprocess.run(ancestor, cwd=main, capture_output=True).returncode == 0


def process_in(path: Path) -> str:
    # why: fail closed; a lsof that cannot run or finish leaves the worktree in place
    try:
        done = subprocess.run(["lsof", "-t", "+D", str(path)], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"cannot tell if a process uses it ({type(exc).__name__})"
    if done.returncode and done.stderr.strip():
        return f"cannot tell if a process uses it (lsof: {done.stderr.strip().splitlines()[0][:80]})"
    pids = [p for p in done.stdout.split() if p != str(os.getpid())]
    return f"process {pids[0]} uses it" if pids else ""


def why_kept(main: Path, tree: Tree, here: Path | None) -> str:
    if here is not None and (here == tree.path or here.is_relative_to(tree.path)):
        return "it is the current folder"
    if not tree.branch:
        return "detached HEAD; remove it by hand"
    if numbers := open_pr(main, tree.branch):
        return f"open PR {numbers}"
    if changes := run(tree.path, "git", "status", "--porcelain", timeout=120):
        return f"changes: {changes.splitlines()[0]}"
    gitdir = Path(run(tree.path, "git", "rev-parse", "--absolute-git-dir"))
    if (gitdir / "locked").exists():
        return f"locked ({(gitdir / 'locked').read_text().strip()[:80]})"
    return process_in(tree.path)


def remove(main: Path, tree: Tree) -> str:
    on_remote = git(main, "branch", "-r", "--contains", tree.head) if tree.head else ""
    saved = ""
    if tree.head and not on_remote:
        git(main, "update-ref", RESCUE + tree.branch, tree.head)
        saved = f"; unpushed commits saved as {RESCUE}{tree.branch}"
    git(main, "worktree", "remove", "--force", str(tree.path))
    git(main, "worktree", "prune")
    if git(main, "branch", "--list", tree.branch):
        git(main, "branch", "-D", tree.branch)
    return f"removed {tree.path.name}{saved}"


def rm(repo: Path, target: str) -> str:
    main = main_checkout(repo)
    given = Path(target)
    path = (given if given.is_absolute() else main / ".claude/worktrees" / given).resolve()
    tree = next((t for t in trees(main) if t.path.resolve() == path), None)
    if tree is None:
        raise ShipError(f"{target} is not a worktree under .claude/worktrees (the main checkout is never removed)")
    if why := why_kept(main, tree, Path.cwd().resolve()):
        raise ShipError(f"{tree.path.name} is kept: {why}")
    return remove(main, tree)


def sweep(repo: Path, only: str = "") -> list[str]:
    main = main_checkout(repo)
    git(main, "fetch", "-q", "origin", "main")
    lines = []
    for tree in trees(main):
        if (only and tree.branch != only) or not tree.branch or not merged(main, tree):
            continue
        try:
            why = why_kept(main, tree, Path.cwd().resolve())
            lines.append(f"kept {tree.path.name}: {why}" if why else remove(main, tree))
        except ShipError as exc:
            lines.append(f"kept {tree.path.name}: {str(exc).splitlines()[0]}")
    return lines or ["worktree sweep: nothing merged to remove"]


def update_pins(main: Path) -> str:
    try:
        run(main, "git", "submodule", "update", "--init", "-q", "--", *SUBMODULES, timeout=120)
    except ShipError as exc:
        return f"submodule pins: not updated ({str(exc).splitlines()[0]}); run make wt-submodules"
    return "submodule pins: updated"


def warm_golden(main: Path) -> str:
    # why: a cold golden snapshot costs the next make ready a full build; the start is a call by path (debt: factory/agent)
    script = main / "factory/agent/golden_warm.py"
    if not script.is_file():
        return "golden warm: skipped, golden_warm.py is missing"
    try:
        out = run(main, "python3", str(script), "start", timeout=120)
    except ShipError as exc:
        return f"golden warm: not started ({str(exc).splitlines()[0]})"
    return (out.splitlines() or ["golden warm: started"])[-1]


def say_all(lines: list[str]) -> None:
    for line in lines:
        say(line)
