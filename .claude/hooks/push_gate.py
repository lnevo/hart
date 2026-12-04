#!/usr/bin/env python3
"""The push gate (an owner ruling, docs/pipeline-map/checks-and-remote.md): a `git push` or `gh pr create` waits
until tools/ci/docs_checks.sh has passed on the commit it ships.

main_guard.py imports this module and blocks such a command line in this repo (a checkout that holds
tools/ci/docs_checks.sh) when a pushed commit has no recorded pass. The commits are the source side of each refspec
(HEAD when there is none); a delete, a dry run and a tags-only push are not gated; `gh pr create` ships HEAD.

    python3 <path to this file>     run `bash tools/ci/docs_checks.sh` at the top of the checkout it is started in and,
                                    when it passes on a clean tree, record the pass for that checkout's HEAD

The block message names this file by its absolute path, so it also runs for a checkout cut before the gate.
The gate is a fast local check of the commit, not a CI guarantee: a pass is kept per commit, while some checks also
read origin/main, which moves.

A pass is an empty file named by the commit's SHA under CACHE (~/.cache/hart/docs-checks-passed, or
HART_PUSH_GATE_CACHE), so a second push of the same HEAD is not blocked again. A tree with changes to tracked files
records nothing: the checks would have read those changes, not HEAD. `make ready` is not gated: the guard reads the
command line, and ready.py pushes and runs gh as child processes after its own checks.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

DOCS_CHECKS = "tools/ci/docs_checks.sh"
CACHE = Path(os.environ.get("HART_PUSH_GATE_CACHE") or Path.home() / ".cache/hart/docs-checks-passed")
RUN = f"python3 {Path(__file__).resolve()}"     # this file: a checkout cut before the gate has no copy of it
NOT_GATED = {"--delete", "-d", "--dry-run", "-n"}    # a delete pushes no commit; a dry run pushes nothing
PUSH_VALUE_OPTS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
GH_VALUE_OPTS = {"-R", "--repo"}


def git(cwd: str | Path, *args: str) -> str:
    """git's output in `cwd`, or "" when git fails or cannot start."""
    try:
        done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def pushed_revs(args: Sequence[str]) -> list[str]:
    """The revisions a `git push` with words `args` ships: each refspec's source side, HEAD with no refspec; [] for a
    delete, a dry run or a tags-only push."""
    if any(a in NOT_GATED for a in args):
        return []
    words: list[str] = []
    i = 0
    while i < len(args):
        if args[i] in PUSH_VALUE_OPTS:
            i += 2
            continue
        if not args[i].startswith("-"):
            words.append(args[i])
        i += 1
    refspecs = words[1:]        # the first is the remote
    if not refspecs:
        return [] if "--tags" in args else ["HEAD"]     # --tags with no refspec pushes tags only
    return [src for src in (r.lstrip("+").split(":")[0] for r in refspecs) if src]


def creates_pr(part: str) -> bool:
    """True for `gh [-R REPO] pr create ...`."""
    try:
        words = shlex.split(part)
    except ValueError:
        words = part.split()
    while words and "=" in words[0] and not words[0].startswith("-"):
        words.pop(0)                    # VAR=value before the command
    if not words or words[0] != "gh":
        return False
    verbs: list[str] = []
    i = 1
    while i < len(words) and len(verbs) < 2:
        if words[i] in GH_VALUE_OPTS:
            i += 2
            continue
        if not words[i].startswith("-"):
            verbs.append(words[i])
        i += 1
    return verbs == ["pr", "create"]


def passed(sha: str) -> bool:
    return (CACHE / sha).is_file()


def problem(target: str, revs: Sequence[str]) -> str | None:
    """The block message when a commit of `revs` in the checkout at `target` has no recorded pass, or None. A checkout
    with no DOCS_CHECKS (another repo) and a revision git cannot resolve (git push says why) pass."""
    top = git(target, "rev-parse", "--show-toplevel")
    if not top or not os.path.isfile(os.path.join(top, DOCS_CHECKS)):
        return None
    head = git(top, "rev-parse", "HEAD")
    for rev in revs:
        sha = git(top, "rev-parse", "--verify", "-q", f"{rev}^{{commit}}")
        if sha and not passed(sha):
            where = "" if sha == head else f" (check out {rev} first: the checks read the working tree)"
            return (f"Blocked: {DOCS_CHECKS} has not passed on {sha[:12]}{where}. A push or a PR waits for the quick "
                    f"docs checks, about 30 s (docs/pipeline-map/checks-and-remote.md). Run `cd {top} && {RUN}`, "
                    f"which runs `bash {DOCS_CHECKS}` and records the pass for this commit, then run the command again.")
    return None


def dirty(top: str) -> list[str]:
    out = subprocess.run(["git", "-C", top, "status", "--porcelain", "--untracked-files=no"],
                         capture_output=True, text=True)
    return out.stdout.splitlines() if out.returncode == 0 else ["(git status failed)"]


def main() -> int:
    top = git(os.getcwd(), "rev-parse", "--show-toplevel")
    if not top or not os.path.isfile(os.path.join(top, DOCS_CHECKS)):
        print(f"push_gate: run it inside a checkout that holds {DOCS_CHECKS}", file=sys.stderr)
        return 2
    head = git(top, "rev-parse", "HEAD")
    if dirty(top):
        print("push_gate: tracked files have changes; commit them (or set them aside) so the checks read HEAD",
              file=sys.stderr)
        return 2
    code = subprocess.run(["bash", DOCS_CHECKS], cwd=top).returncode
    if code != 0:
        print(f"push_gate: {DOCS_CHECKS} failed (exit {code}); nothing recorded", file=sys.stderr)
        return code
    if git(top, "rev-parse", "HEAD") != head or dirty(top):
        print("push_gate: HEAD or the tracked files changed during the run; nothing recorded", file=sys.stderr)
        return 2
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / head).touch()
    print(f"push_gate: {DOCS_CHECKS} passed on {head[:12]}; recorded in {CACHE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
