#!/usr/bin/env hart-python
"""make land's conflict STOP text and merged-tree guards (wiki/decisions/ADR-042-strict-off-main-push-run-watched.md)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
from ready_tools import TRIM_GATE, count_fell, lines  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
UPSTREAM = "origin/main"
TIMEOUT = 60
SHOWN = 6
GUARDS_TIMEOUT = 300
MERGED_DIR = Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land") / "merged"
FAILED_GUARD = re.compile(r"^--- (\S+) FAILED", re.M)
HABITS = "habits"


class MergedTreeError(Exception):
    pass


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


@dataclass(frozen=True)
class GuardRun:
    ok: bool
    why: str = ""
    failed: tuple[str, ...] = ()
    seconds: float = 0.0
    log: str = ""
    note: str = ""


RunGuards = Callable[[Path, dict[str, str], Path], int]
TrimOnly = Callable[[Path, dict[str, str], str], str]


def trim_only(tree: Path, env: dict[str, str], base: str) -> str:
    # why: F44, CI's guards step: fell=true leaves habits to CI's habits job; an error or no fell=true runs them all
    def out(*argv: str) -> str:
        done = subprocess.run(argv, cwd=tree, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=GUARDS_TIMEOUT)  # fmt: skip
        return done.stdout if done.returncode == 0 else ""

    try:
        if not count_fell(out(*TRIM_GATE.argv[:-1], base)):
            return ""
        names = lines(out("bash", "factory/ci/guards.sh", "--names"))
    except (OSError, subprocess.SubprocessError):
        return ""
    kept = [n for n in names if n != HABITS]
    return "^(" + "|".join(kept) + ")$" if kept and len(kept) < len(names) else ""


def run_guards(tree: Path, env: dict[str, str], log: Path) -> int:
    with log.open("w", encoding="utf-8") as out:
        done = subprocess.run(
            ["bash", "factory/ci/guards.sh"],
            cwd=tree,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            timeout=GUARDS_TIMEOUT,
        )
    return done.returncode


def failed_guards(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(m.group(1) for m in FAILED_GUARD.finditer(text)))


def merged_tree(git: Git, number: int, head: str) -> tuple[str, str]:
    for ref in ("main", f"refs/pull/{number}/head"):
        if git(["fetch", "--quiet", "origin", ref]).returncode != 0:
            raise MergedTreeError(f"git fetch origin {ref} failed")
    if git(["cat-file", "-e", f"{head}^{{commit}}"]).returncode != 0:
        raise MergedTreeError(f"the PR head {head[:12]} is not in the local repository after the fetch")
    main = git(["rev-parse", "--verify", "--quiet", f"{UPSTREAM}^{{commit}}"]).stdout.strip()
    tree = git(["merge-tree", "--write-tree", "--name-only", "--no-messages", main or UPSTREAM, head])
    lines = tree.stdout.splitlines()
    if tree.returncode != 0 or not main or not lines:
        more = f": {', '.join(lines[1 : SHOWN + 1])}" if tree.returncode == 1 else ""
        raise MergedTreeError(f"git merge-tree of {head[:12]} with {UPSTREAM} did not give a clean tree{more}")
    made = git(["commit-tree", lines[0], "-p", main, "-p", head, "-m", f"make land: merged-tree guards of #{number}"])
    if made.returncode != 0 or not made.stdout.strip():
        raise MergedTreeError(f"git commit-tree failed: {made.stderr.strip()}")
    return main, made.stdout.strip()


def drop_worktree(git: Git, place: Path) -> None:
    git(["worktree", "remove", "--force", str(place)])
    shutil.rmtree(place, ignore_errors=True)
    git(["worktree", "prune"])


@dataclass(frozen=True)
class MergedCheck:
    git: Git
    guards: RunGuards = run_guards
    trim: TrimOnly = trim_only
    folder: Path = MERGED_DIR
    clock: Callable[[], float] = time.monotonic

    def __call__(self, number: int, head: str, body: str = "") -> GuardRun:
        return merged_guards(self, number, head, body)


def merged_guards(check: MergedCheck, number: int, head: str, body: str = "") -> GuardRun:
    git, guards, folder, clock = check.git, check.guards, check.folder, check.clock
    start, place, log, note = clock(), folder / f"pr-{number}", folder / f"pr-{number}.log", ""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        main, merge = merged_tree(git, number, head)
        drop_worktree(git, place)
        added = git(["worktree", "add", "--detach", "--quiet", str(place), merge])
        if added.returncode != 0:
            raise MergedTreeError(f"git worktree add failed: {added.stderr.strip()}")
        env = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_ACTIONS", "CHECK_ONLY")}
        env.update(CHECK_BASE=main, HART_PR_BODY=body)
        if only := check.trim(place, env, main):
            env["CHECK_ONLY"] = only
            note = (
                f"habits: not run on the merged tree; the test count fell against {main[:12]}, so habits is left to "
                "CI's habits job, which the check job requires (as CI's guards step does)"
            )
        code = guards(place, env, log)
        if note:
            with log.open("a", encoding="utf-8") as out:
                out.write(note + "\n")
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    except (OSError, subprocess.SubprocessError, MergedTreeError) as e:
        return GuardRun(
            False,
            f"the guards could not run on the merge of {head[:12]} with {UPSTREAM}: {e}",
            seconds=clock() - start,
            log=str(log),
        )
    finally:
        try:
            drop_worktree(git, place)
        except (OSError, subprocess.SubprocessError):
            pass
    seconds = clock() - start
    if code == 0:
        return GuardRun(True, seconds=seconds, log=str(log), note=note)
    failed = failed_guards(text)
    names = ", ".join(failed) or f"none named, guards.sh exit {code}"
    return GuardRun(
        False,
        f"guard(s) failed on the merge of {head[:12]} with {UPSTREAM} at {main[:12]}: {names} (log: {log}). "
        "In the PR's worktree: make sync-main, fix what the guard names, make ready",
        failed,
        seconds,
        str(log),
        note,
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 3 and args[0] == "--guards":
        got = MergedCheck(git_in(ROOT))(int(args[1]), args[2])
        print(f"merged-tree guards of #{args[1]}: {'passed' if got.ok else got.why} ({got.seconds:.0f} s)")
        return 0 if got.ok else 1
    if len(args) not in (2, 3):
        print("usage: land_conflict.py BRANCH HEAD [PR] | --guards PR HEAD", file=sys.stderr)
        return 2
    number = int(args[2]) if len(args) == 3 else 0
    print(explain(args[0], args[1], number, git_in(ROOT)) or "git could not say")
    return 0


if __name__ == "__main__":
    sys.exit(main())
