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

ROOT = hartlib.root.REPO_ROOT
UPSTREAM = "origin/main"
TIMEOUT = 60
SHOWN = 6
GUARDS_TIMEOUT = 300
MERGED_DIR = Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land") / "merged"
FAILED_GUARD = re.compile(r"^--- (\S+) FAILED", re.M)
FINDING_LINES = 3  # why: per failed guard, in the land stop
SUMMARY = re.compile(r"^guards (?:FAILED|passed)\b", re.M)
CI_ONLY = ("ruff",)  # why: owner 12-21; ruff errors fail in CI only, never at make land
# why: the artifact CI's guards job uploads for the merge commit's tree it passed (.github/workflows/check.yml)
GUARDS_TREE = "guards-tree-"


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
    ran: bool = True  # why: False when a CI guards run passed on the same merged tree


RunGuards = Callable[[Path, dict[str, str], Path], int]
LandOnly = Callable[[Path, dict[str, str]], str]
Passed = Callable[[str], str]


def land_only(tree: Path, env: dict[str, str]) -> str:
    # why: the guards less CI_ONLY as a CHECK_ONLY pattern; a list that does not come runs them all (fails closed)
    try:
        done = subprocess.run(["bash", "factory/ci/guards.sh", "--names"], cwd=tree, env=env, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL, timeout=GUARDS_TIMEOUT)  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    names = done.stdout.split() if done.returncode == 0 else []
    kept = [n for n in names if n not in CI_ONLY]
    return "^(" + "|".join(kept) + ")$" if kept and len(kept) < len(names) else ""


def guards_passed(tree: str) -> str:
    # why: "" (run the guards) unless an unexpired guards-tree-<tree> artifact of a run from this repository exists;
    # why: a failed lookup runs them, so an error never skips a guard
    query = f"repos/{{owner}}/{{repo}}/actions/artifacts?name={GUARDS_TREE}{tree}&per_page=10"
    jq = (f'.artifacts[] | select(.name == "{GUARDS_TREE}{tree}" and (.expired | not) and '
          ".workflow_run.head_repository_id == .workflow_run.repository_id) | .workflow_run.id")  # fmt: skip
    try:
        done = subprocess.run(["gh", "api", query, "--jq", jq], cwd=ROOT, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=TIMEOUT)  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    runs = done.stdout.split() if done.returncode == 0 else []
    return f"CI run {runs[0]}" if runs and runs[0].isdigit() else ""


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


def findings(text: str, limit: int = FINDING_LINES) -> list[str]:
    # why: the stop names what to fix, not only the log, which the next land run overwrites (#2944: rulings)
    out: list[str] = []
    for part in FAILED_GUARD.split(text)[2::2]:
        body = SUMMARY.split(part.split("\n--- ", 1)[0], 1)[0].splitlines()[1:]
        out += [line.strip() for line in body if line.strip() and not line.startswith("::")][:limit]
    return out


def merged_tree(git: Git, number: int, head: str) -> tuple[str, str, str]:
    # why: (origin/main, the merge commit, its tree)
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
    return main, made.stdout.strip(), lines[0]


def drop_worktree(git: Git, place: Path) -> None:
    git(["worktree", "remove", "--force", str(place)])
    shutil.rmtree(place, ignore_errors=True)
    git(["worktree", "prune"])


@dataclass(frozen=True)
class MergedCheck:
    git: Git
    guards: RunGuards = run_guards
    only: LandOnly = land_only
    passed: Passed | None = None  # why: None (the tests' default) always runs them; land.py's main sets guards_passed
    folder: Path = MERGED_DIR
    clock: Callable[[], float] = time.monotonic

    def __call__(self, number: int, head: str, body: str = "") -> GuardRun:
        return merged_guards(self, number, head, body)


def merged_guards(check: MergedCheck, number: int, head: str, body: str = "") -> GuardRun:
    git, guards, folder, clock = check.git, check.guards, check.folder, check.clock
    start, place, log, note = clock(), folder / f"pr-{number}", folder / f"pr-{number}.log", ""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        main, merge, tree = merged_tree(git, number, head)
        if check.passed and (run := check.passed(tree)):
            note = f"guards: not run again; {run} passed them on this merged tree {tree[:12]} (main has not moved)"
            return GuardRun(True, seconds=clock() - start, note=note, ran=False)
        drop_worktree(git, place)
        added = git(["worktree", "add", "--detach", "--quiet", str(place), merge])
        if added.returncode != 0:
            raise MergedTreeError(f"git worktree add failed: {added.stderr.strip()}")
        env = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_ACTIONS", "CHECK_ONLY")}
        env.update(CHECK_BASE=main, HART_PR_BODY=body)
        if only := check.only(place, env):
            env["CHECK_ONLY"] = only
            note = f"{', '.join(CI_ONLY)}: not run on the merged tree; its errors fail in CI only"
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
    found = "".join(f"\n  {line}" for line in findings(text.replace(note, "") if note else text))
    return GuardRun(
        False,
        f"guard(s) failed on the merge of {head[:12]} with {UPSTREAM} at {main[:12]}: {names} (log: {log}).{found}"
        f"{chr(10) if found else ' '}In the PR's worktree: make sync-main, fix what the guard names, make ready",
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
