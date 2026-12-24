from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from hartlib.core.paths import main_checkout
from ship_base import ShipError, gh, git, run, say

RESCUE = "refs/rescue/"
SUBMODULES = ("external/model-railroad-skills",)
LANE_LOCK = "hart: lane branch"  # why: the lock make ready sets on a lane worktree (ship.py lock)
GRACE = 30 * 60  # why: the session that merged may still read the worktree
BUDGET = 20  # why: the session-start hook stops the sweep at 45 s, and one removal can take 10 s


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


def merged_at(main: Path, tree: Tree) -> str:
    done = gh(main, "pr", "list", "--head", tree.branch, "--state", "merged", "--json", "mergedAt", check=False)
    try:
        listed = json.loads(done.stdout) if done.returncode == 0 else []
    except ValueError:
        listed = []
    ancestor = ["git", "merge-base", "--is-ancestor", tree.head, "origin/main"]
    # why: a fresh worktree sits on origin/main too; only a merged PR of the branch makes it merged
    if not (listed and tree.head and subprocess.run(ancestor, cwd=main, capture_output=True).returncode == 0):
        return ""
    return max(str(p.get("mergedAt") or "") for p in listed) or "unknown"


def merged(main: Path, tree: Tree) -> bool:
    return bool(merged_at(main, tree))


def waiting(stamp: str) -> str:
    try:
        age = time.time() - datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except ValueError:
        return ""
    return f"merged {int(age // 60)} minutes ago, the {GRACE // 60}-minute grace has not passed" if age < GRACE else ""


def git_in(path: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=path, capture_output=True, text=True, timeout=60)
    return done.stdout.strip() if done.returncode == 0 else "?"


def submodule_risk(main: Path, tree: Tree) -> str:
    for rel in SUBMODULES:
        sub = tree.path / rel
        if not (sub / ".git").exists():
            continue
        if git_in(sub, "status", "--porcelain"):
            return f"{rel} has changes"
        if git_in(sub, "stash", "list"):
            return f"{rel} has a stash"
        for commit in git_in(sub, "rev-list", "HEAD", "--not", "--remotes").split():
            twin = main / rel
            held = git_in(twin, "branch", "-a", "--contains", commit) not in ("", "?") or git_in(
                twin, "tag", "--contains", commit
            ) not in ("", "?")
            if not held:
                return f"{rel} has commit {commit[:12]} that no remote or the main checkout's copy holds"
    return ""


def process_in(path: Path) -> str:
    # why: fail closed; a lsof that cannot run or finish leaves the worktree in place
    try:
        done = subprocess.run(["lsof", "-t", "+D", str(path)], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"cannot tell if a process uses it ({type(exc).__name__})"
    if done.returncode and done.stderr.strip():
        return f"cannot tell if a process uses it (lsof: {done.stderr.strip().splitlines()[0][:80]})"
    pids = [p for p in done.stdout.split() if p != str(os.getpid())]
    return f"process {pids[0]} uses it" if pids else ""


def why_kept(main: Path, tree: Tree, here: Path | None, is_merged: bool = False) -> str:
    if here is not None and (here == tree.path or here.is_relative_to(tree.path)):
        return "it is the current folder"
    if not tree.branch:
        return "detached HEAD; remove it by hand"
    if numbers := open_pr(main, tree.branch):
        return f"open PR {numbers}"
    if changes := run(tree.path, "git", "status", "--porcelain", timeout=120):
        return f"changes: {changes.splitlines()[0]}"
    if risk := submodule_risk(main, tree):
        return risk
    gitdir = Path(run(tree.path, "git", "rev-parse", "--absolute-git-dir"))
    lock = (gitdir / "locked").read_text().strip() if (gitdir / "locked").exists() else None
    if lock is not None and not (lock.startswith(LANE_LOCK) and (is_merged or merged(main, tree))):
        return f"locked ({lock[:80]})"
    return process_in(tree.path)


def remove(main: Path, tree: Tree) -> str:
    if risk := submodule_risk(main, tree):
        raise ShipError(f"{tree.path.name} is kept: {risk}")
    on_remote = git(main, "branch", "-r", "--contains", tree.head) if tree.head else ""
    saved = ""
    if tree.head and not on_remote:
        git(main, "update-ref", RESCUE + tree.branch, tree.head)
        saved = f"; unpushed commits saved as {RESCUE}{tree.branch}"
    git(main, "worktree", "remove", "--force", "--force", str(tree.path))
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


def sweep(repo: Path, only: str = "", budget: float = BUDGET) -> list[str]:
    main = main_checkout(repo)
    git(main, "fetch", "-q", "origin", "main")
    lines, started, todo = [], time.monotonic(), [t for t in trees(main) if t.branch and (not only or t.branch == only)]
    for i, tree in enumerate(todo):
        if time.monotonic() - started > budget:
            lines.append(f"left {len(todo) - i}: out of time, the next sweep goes on")
            break
        stamp = merged_at(main, tree)
        if not stamp:
            continue
        try:
            why = waiting(stamp) if not only else ""
            if why:
                lines.append(f"waiting {tree.path.name}: {why}")
                continue
            why = why_kept(main, tree, Path.cwd().resolve(), True)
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
