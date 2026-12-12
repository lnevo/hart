#!/usr/bin/env hart-python
from __future__ import annotations

import os
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")  # why: the tests load this file by path, with no hooks folder on sys.path
from hook_git import git  # noqa: E402

DOCS_CHECKS = "factory/ci/docs_checks.sh"
DOCS_CHECKS_BEFORE = "tools/ci/docs_checks.sh"  # why: W5 of ADR-044 moved it; a checkout from before has it here
CACHE = Path(os.environ.get("HART_PUSH_GATE_CACHE") or Path.home() / ".cache/hart/docs-checks-passed")
RUN = f"python3 {Path(__file__).resolve()}"
NOT_GATED = {"--delete", "-d", "--dry-run", "-n"}
PUSH_VALUE_OPTS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
GH_VALUE_OPTS = {"-R", "--repo"}
CHECK_TIMEOUT = 240
BASH = "/bin/bash" if os.path.exists("/bin/bash") else "bash"
TAIL_LINES = 15


def pushed_revs(args: Sequence[str]) -> list[str]:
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
    refspecs = words[1:]
    if not refspecs:
        return [] if "--tags" in args else ["HEAD"]
    return [src for src in (r.lstrip("+").split(":")[0] for r in refspecs) if src]


def creates_pr(part: str) -> bool:
    try:
        words = shlex.split(part)
    except ValueError:
        words = part.split()
    while words and "=" in words[0] and not words[0].startswith("-"):
        words.pop(0)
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


def docs_checks(top: str) -> str:
    return next((rel for rel in (DOCS_CHECKS, DOCS_CHECKS_BEFORE) if os.path.isfile(os.path.join(top, rel))), "")


def run_checks(top: str, script: str = DOCS_CHECKS) -> tuple[int, str]:
    try:
        done = subprocess.run([BASH, script], cwd=top, capture_output=True, text=True, timeout=CHECK_TIMEOUT)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {CHECK_TIMEOUT} s"
    except OSError as err:
        return 127, str(err)
    return done.returncode, "\n".join((done.stdout + done.stderr).strip().splitlines()[-TAIL_LINES:])


def record(top: str, head: str) -> None:
    if git(top, "rev-parse", "HEAD") == head and not dirty(top):
        CACHE.mkdir(parents=True, exist_ok=True)
        (CACHE / head).touch()


def problem(target: str, revs: Sequence[str], commits_first: bool = False) -> str | None:
    top = git(target, "rev-parse", "--show-toplevel")
    script = docs_checks(top) if top else ""
    if not script:
        return None
    head = git(top, "rev-parse", "HEAD")
    for rev in revs:
        sha = git(top, "rev-parse", "--verify", "-q", f"{rev}^{{commit}}")
        if not sha or (passed(sha) and not commits_first):
            continue
        if sha != head:
            return (
                f"{script} has not passed on {sha[:12]}, and the checks read the working tree: check out "
                f"{rev} first, or run `cd {top} && {RUN}` there."
            )
        if not commits_first and dirty(top):
            return (
                f"{script} has not passed on {sha[:12]}, and tracked files have changes the checks would "
                f"read: commit them first."
            )
        code, tail = run_checks(top, script)
        if code != 0:
            return f"{script} failed (exit {code}) on {'the working tree' if commits_first else sha[:12]}:\n{tail}"
        if not commits_first:
            record(top, head)
    return None


def dirty(top: str) -> list[str]:
    out = subprocess.run(
        ["git", "-C", top, "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True
    )
    return out.stdout.splitlines() if out.returncode == 0 else ["(git status failed)"]


def main() -> int:
    top = git(os.getcwd(), "rev-parse", "--show-toplevel")
    script = docs_checks(top) if top else ""
    if not script:
        print(f"push_gate: run it inside a checkout that holds {DOCS_CHECKS}", file=sys.stderr)
        return 2
    head = git(top, "rev-parse", "HEAD")
    if dirty(top):
        print(
            "push_gate: tracked files have changes; commit them (or set them aside) so the checks read HEAD",
            file=sys.stderr,
        )
        return 2
    code = subprocess.run(["bash", script], cwd=top).returncode
    if code != 0:
        print(f"push_gate: {script} failed (exit {code}); nothing recorded", file=sys.stderr)
        return code
    if git(top, "rev-parse", "HEAD") != head or dirty(top):
        print("push_gate: HEAD or the tracked files changed during the run; nothing recorded", file=sys.stderr)
        return 2
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / head).touch()
    print(f"push_gate: {script} passed on {head[:12]}; recorded in {CACHE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
