from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from hartlib.core.paths import main_checkout
import ship_locks
from ship_base import ShipError, gh, git, run, say

RESCUE = "refs/rescue/"
SUBMODULES = ("external/model-railroad-skills",)
GRACE = 30 * 60  # why: the session that merged may still read the worktree
GH_TIMEOUT = 10  # why: each tree costs up to two gh calls, and the hook stops the sweep at 45 s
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
    done = gh(
        main, "pr", "list", "--head", branch, "--state", "open", "--json", "number", check=False, timeout=GH_TIMEOUT
    )
    try:
        return ", ".join(f"#{p['number']}" for p in json.loads(done.stdout)) if done.returncode == 0 else "unreadable"
    except ValueError:
        return "unreadable"


def merged_at(main: Path, tree: Tree, fetch: bool = True) -> str:
    done = gh(
        main,
        *("pr", "list", "--head", tree.branch, "--state", "merged", "--json", "mergedAt,headRefOid"),
        check=False,
        timeout=GH_TIMEOUT,
    )
    try:
        listed = json.loads(done.stdout) if done.returncode == 0 else []
    except ValueError:
        listed = []
    # why: a new worktree that reuses an old topic is not merged; only a PR whose head is this HEAD or holds it is
    verdicts = [holds(main, str(p.get("headRefOid") or ""), tree.head, fetch) if tree.head else False for p in listed]
    own = [p for p, v in zip(listed, verdicts) if v]
    if not own and None in verdicts:
        raise ShipError("PR head not local")
    return (max(str(p.get("mergedAt") or "") for p in own) or "unknown") if own else ""


def holds(main: Path, pr_head: str, head: str, fetch: bool = True) -> bool | None:
    """Whether the PR head is `head` or holds it; None when the PR head is not in the repository (even after a fetch)."""
    if not pr_head:
        return False
    if pr_head == head:
        return True
    ancestor = ["git", "merge-base", "--is-ancestor", head, pr_head]
    code = subprocess.run(ancestor, cwd=main, capture_output=True).returncode
    if code == 128 and fetch:  # why: git cannot read the commit: this clone never fetched the PR's branch
        try:
            subprocess.run(["git", "fetch", "-q", "origin", pr_head], cwd=main, capture_output=True, timeout=GH_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            return None
        code = subprocess.run(ancestor, cwd=main, capture_output=True).returncode
    return None if code == 128 else code == 0


def merged(main: Path, tree: Tree) -> bool:
    return bool(merged_at(main, tree))


def idle_on_main(main: Path, tree: Tree) -> str:
    """When a worktree with nothing of its own (HEAD on origin/main, no merged PR) was last touched, once idle."""
    ancestor = ["git", "merge-base", "--is-ancestor", tree.head, "origin/main"]
    if not tree.head or subprocess.run(ancestor, cwd=main, capture_output=True).returncode != 0:
        return ""
    gitdir = tree.path / ".git"
    try:
        if gitdir.is_file():
            gitdir = Path(gitdir.read_text().split("gitdir:", 1)[1].strip())
    except (OSError, IndexError):
        return ""
    return ship_locks.idle_stamp(tree.path, gitdir)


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
        if git_in(sub, "status", "--porcelain", "--untracked-files=normal"):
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


def why_kept(main: Path, tree: Tree, here: Path | None, rules: list[str] | None = None, any_lock: bool = False) -> str:
    if here is not None and (here == tree.path or here.is_relative_to(tree.path)):
        return "it is the current folder"
    if not tree.branch:
        return "detached HEAD; remove it by hand"
    if numbers := open_pr(main, tree.branch):
        return f"open PR {numbers}"
    gitdir = Path(run(tree.path, "git", "rev-parse", "--absolute-git-dir"))
    last = ship_locks.touched(gitdir)  # why: git status below may refresh the index time this reads
    return content_why(main, tree) or lock_why(gitdir, last, rules, any_lock) or process_in(tree.path)


def content_why(main: Path, tree: Tree) -> str:
    """Why the worktree's files keep it: changes, a submodule's work, or gitignored files a removal would delete."""
    try:
        changes = ship_locks.changes(tree.path)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"git status failed ({type(exc).__name__})"
    if changes:
        return f"changes: {changes[0]}"
    return submodule_risk(main, tree) or ship_locks.ignored_why(tree.path)


def lock_why(gitdir: Path, last: datetime | None, rules: list[str] | None, any_lock: bool) -> str:
    try:
        lock = (gitdir / "locked").read_text().strip() if (gitdir / "locked").exists() else None
    except OSError as exc:
        return f"lock unreadable ({exc})"
    if lock is None:
        return ""
    kept, rule = (f"locked ({lock[:80]})", "") if any_lock else ship_locks.lock_check(lock, last)
    if rule and rules is not None:
        rules.append(rule)
    return kept


def remove(main: Path, tree: Tree, rule: str = "") -> str:
    if risk := submodule_risk(main, tree):
        raise ShipError(f"{tree.path.name} is kept: {risk}")
    try:
        notes = ship_locks.save_progress(tree.path, main)
        ship_locks.drop_leftovers(tree.path)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ShipError(f"{tree.path.name} is kept: its progress notes were not copied ({exc})") from exc
    on_remote = git(main, "branch", "-r", "--contains", tree.head) if tree.head else ""
    saved = ""
    if tree.head and not on_remote:
        git(main, "update-ref", RESCUE + tree.branch, tree.head)
        saved = f"; unpushed commits saved as {RESCUE}{tree.branch}"
    if (Path(run(tree.path, "git", "rev-parse", "--absolute-git-dir")) / "locked").exists():
        git(main, "worktree", "unlock", str(tree.path))  # why: why_kept released this lock; a held one never gets here
    git(main, "worktree", "remove", "--force", str(tree.path))
    git(main, "worktree", "prune")
    if git(main, "branch", "--list", tree.branch):
        git(main, "branch", "-D", tree.branch)
    why = f" ({rule})" if rule else ""
    kept = f"; progress notes copied: {', '.join(n.name for n in notes)}" if notes else ""
    return f"removed {tree.path.name}{why}{kept}{saved}"


def rm(repo: Path, target: str) -> str:
    main = main_checkout(repo)
    given = Path(target)
    path = (given if given.is_absolute() else main / ".claude/worktrees" / given).resolve()
    tree = next((t for t in trees(main) if t.path.resolve() == path), None)
    if tree is None:
        raise ShipError(f"{target} is not a worktree under .claude/worktrees (the main checkout is never removed)")
    if why := why_kept(main, tree, Path.cwd().resolve(), any_lock=True):  # why: make wt-rm refuses any lock
        raise ShipError(f"{tree.path.name} is kept: {why}")
    return remove(main, tree)


def judge(main: Path, tree: Tree, only: str, fetch: bool, deadline: Callable[[], float]) -> str | None:
    """The sweep's line for one worktree: empty when it is not merged or idle, None when time ran out before a removal."""
    stamp, rules = merged_at(main, tree, fetch), []
    if not stamp and not only:
        stamp = idle_on_main(main, tree)
        rules = [f"idle on origin/main with no PR for {ship_locks.idle_limit(tree.path)}"] if stamp else []
    if not stamp:
        return ""
    if why := waiting(stamp):
        return f"waiting {tree.path.name}: {why}"
    if why := why_kept(main, tree, Path.cwd().resolve(), rules):
        return f"kept {tree.path.name}: {why}"
    return None if time.monotonic() > deadline() else remove(main, tree, "; ".join(rules))


def sweep(repo: Path, only: str = "", budget: float = BUDGET) -> list[str]:
    main = main_checkout(repo)
    lines = []
    try:
        git(main, "fetch", "-q", "origin", "main")
        online = True
    except ShipError:
        online = False  # why: no PR head is fetched either
        lines.append("fetch failed, using last-fetched refs")  # why: as the old sweep did, offline it still sweeps
    started, todo = time.monotonic(), [t for t in trees(main) if t.branch and (not only or t.branch == only)]
    for i, tree in enumerate(todo):
        if time.monotonic() - started > budget:
            lines.append(f"left {len(todo) - i}: out of time, the next sweep goes on")
            break
        try:
            line = judge(main, tree, only, online and time.monotonic() - started < budget, lambda: started + budget)
        except ShipError as exc:
            line = f"kept {tree.path.name}: {str(exc).splitlines()[0]}"
        if line is None:  # why: the checks ran long; no removal starts past the budget
            lines.append(f"left {len(todo) - i}: out of time, the next sweep goes on")
            break
        if line:
            lines.append(line)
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
