#!/usr/bin/env hart-python
"""make land's resync of a PR, in its own worktree or without one (wiki/decisions/ADR-042-strict-off-main-push-run-watched.md)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
from land_conflict import SHOWN, UPSTREAM, Git, conflicted, git_in, worktree_of  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LIMIT = 2  # why: a main that moves on every resync would otherwise keep one land run pushing merges
STEP_TIMEOUT = 900
SYNC_MAIN = "factory/agent/sync_main.py"
# why: make land's own command-line values reach the make calls of the checks otherwise (ready.MAKE_VARS)
MAKE_VARS = frozenset("MAKEFLAGS MFLAGS MAKELEVEL MAKEOVERRIDES PR WATCH SQUASH ETA VERBOSE".split())


@dataclass(frozen=True)
class Outcome:
    head: str = ""
    main: str = ""
    where: str = ""
    why: str = ""
    note: str = ""  # why: set when the merge was made without the PR's worktree; it says why


@dataclass(frozen=True)
class Plan:
    where: str = ""
    main: str = ""
    why: str = ""
    note: str = ""  # why: set when the merge is made without the PR's worktree; it says why


Run = Callable[[Sequence[str], Path], "subprocess.CompletedProcess[str]"]
Steps = Callable[[], Sequence[tuple[str, Sequence[str]]]]


def run_in(argv: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in MAKE_VARS}
    try:
        return subprocess.run(
            list(argv),
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=STEP_TIMEOUT,
            stdin=subprocess.DEVNULL,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(list(argv), 127, "", str(e))


def fast_checks() -> list[tuple[str, Sequence[str]]]:
    import ready_tools

    return [(step.name, step.argv) for step in ready_tools.CHECKS]


def tail(done: subprocess.CompletedProcess[str]) -> str:
    lines = (done.stdout + done.stderr).strip().splitlines()
    return " | ".join(lines[-3:]) or "no output"


def worktree_problem(git: Git, where: str, head: str) -> str:
    common = git(["rev-parse", "--path-format=absolute", "--git-common-dir"])
    if common.returncode != 0 or Path(where).resolve() == Path(common.stdout.strip()).parent.resolve():
        return "the branch is checked out in the main checkout, which land never merges in"
    local = git_in(Path(where))
    at = local(["rev-parse", "HEAD"]).stdout.strip()
    if at != head:
        return f"{where} is at {at[:12] or 'no commit'}, not the PR head {head[:12]}"
    if local(["rev-parse", "-q", "--verify", "MERGE_HEAD"]).returncode == 0:
        return f"{where} has a merge in progress"
    status = local(["status", "--porcelain", "--untracked-files=no"])
    if status.returncode != 0:
        return f"git status failed in {where}"
    if dirty := [line[3:] for line in status.stdout.splitlines() if line.strip()]:
        return f"{where} has uncommitted changes ({', '.join(dirty[:SHOWN])})"
    return ""


def plan(git: Git, branch: str, head: str) -> Plan:
    if not branch or branch == "main":
        return Plan(why=f"the PR's branch is {branch or 'unknown'}; land never resyncs main")
    if git(["fetch", "--quiet", "origin", "main"]).returncode != 0:
        return Plan(why="git fetch origin main failed")
    git(["fetch", "--quiet", "origin", branch])  # why: a gone branch still leaves the head, if git has it
    found = conflicted(git, head)
    if found is None:
        return Plan(why=f"git could not merge {head[:12]} with {UPSTREAM} here")
    main, files = found
    if files:
        more = f" and {len(files) - SHOWN} more" if len(files) > SHOWN else ""
        return Plan(main=main, why=f"{len(files)} file(s) conflict with {UPSTREAM}: {', '.join(files[:SHOWN])}{more}")
    where = worktree_of(git, branch)
    if not where:
        return Plan(main=main, note=f"{branch} has no worktree on this Mac")
    if problem := worktree_problem(git, where, head):
        return Plan(main=main, note=problem)
    return Plan(where=where, main=main)


def merge_here(git: Git, branch: str, head: str, got: Plan) -> Outcome:
    # why: no fast checks; land's check_merged runs guards.sh on the new head and GitHub's check runs before it merges
    tree = git(["merge-tree", "--write-tree", "--no-messages", got.main, head])
    if tree.returncode != 0 or not tree.stdout.strip():
        return Outcome(main=got.main, why=f"git merge-tree of {head[:12]} with {got.main[:12]} gave no clean tree")
    message = f"Merge {UPSTREAM} into {branch} (make land resync)"
    made = git(["commit-tree", tree.stdout.split()[0], "-p", head, "-p", got.main, "-m", message])
    new = made.stdout.strip()
    if made.returncode != 0 or not new:
        return Outcome(main=got.main, why=f"git commit-tree failed: {tail(made)}")
    pushed = git(["push", "-q", "origin", f"{new}:refs/heads/{branch}"])
    if pushed.returncode != 0:
        return Outcome(main=got.main, why=f"the push to origin/{branch} was refused: {tail(pushed)}; nothing changed")
    return Outcome(head=new, main=got.main, note=got.note)


@dataclass(frozen=True)
class Resync:
    git: Git
    run: Run = run_in
    steps: Steps = fast_checks
    python: str = sys.executable

    def __call__(self, branch: str, head: str) -> Outcome:
        got = plan(self.git, branch, head)
        if got.why:
            return Outcome(main=got.main, why=got.why)
        if got.note:
            return merge_here(self.git, branch, head, got)
        return self.apply(branch, head, Path(got.where))

    def apply(self, branch: str, head: str, where: Path) -> Outcome:
        local, place = git_in(where), str(where)
        merged = self.run([self.python, SYNC_MAIN], where)
        if merged.returncode == 1:
            self.run([self.python, SYNC_MAIN, "--abort"], where)
            return Outcome(where=place, why=f"make sync-main stopped on a conflict in {place}; the merge was aborted")
        if merged.returncode != 0:
            return Outcome(
                where=place, why=f"make sync-main failed in {place} (exit {merged.returncode}): {tail(merged)}"
            )
        new = local(["rev-parse", "HEAD"]).stdout.strip()
        if new == head:
            return Outcome(where=place, why=f"{place} already has {UPSTREAM}, so GitHub's answer is stale")
        main = local(["rev-parse", "HEAD^2"]).stdout.strip()
        kept = f"the merge commit {new[:12]} stays in {place}, not pushed"
        for name, argv in self.steps():
            done = self.run(argv, where)
            if done.returncode != 0:
                return Outcome(
                    where=place, why=f"{name} failed after the merge (exit {done.returncode}): {tail(done)}; {kept}"
                )
        pushed = local(["push", "-q", "origin", f"{new}:refs/heads/{branch}"])
        if pushed.returncode != 0:
            return Outcome(where=place, why=f"the push to origin/{branch} was refused: {tail(pushed)}; {kept}")
        return Outcome(head=new, main=main, where=place)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3 or args[0] != "--dry-run":
        print("usage: land_resync.py --dry-run BRANCH HEAD", file=sys.stderr)
        return 2
    got = plan(git_in(ROOT), args[1], args[2])
    if got.why:
        print(f"make land would STOP: {got.why}")
        return 1
    at = f"{UPSTREAM} at {got.main[:12]}"
    how = (
        f"without a worktree ({got.note}): merge-tree with {at}"
        if got.note
        else f"in {got.where}: merge {at}, fast checks"
    )
    print(f"make land would resync {args[1]} {how}, push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
