#!/usr/bin/env hart-python
"""make ready's runs of what only GitHub caught (lane P-L43 of wiki/projects/process-reset.md): see the map desc."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/audit")
import data_tests
from unit_env import unit_env
from portal_inputs import ChangedFilesError, changed_files, git_lines, git_paths

# why: each failed only on GitHub after a branch moved files (#2084, #2100, #2106); no test names the moved paths
MOVE_ALWAYS = (
    "factory/audit/tests/test_check_sh_tables.py",
    "factory/audit/tests/test_report_cards_ratchet.py",
    "factory/audit/tests/test_report_cards_v2_housekeeping.py",
)
PATH_CHAR = r"[\w.-]"
TOKEN = re.compile(r"[\w./-]+")
# why: test_check_ruff's hook test follows the imports of the hooks through these folders (#1762, #1767)
HOOK_LOADED = (
    ".claude/hooks/",
    "factory/agent/",
    "factory/audit/",
    "tools/hartlib/src/",
    "factory/repo/",
    "factory/pipeline/",
)
HOOK_OTHER = ("ruff.toml", "ops/hart-ops/card_pipeline/private_name.py")
HOOK_TEST = ("factory/audit/tests/test_check_ruff.py", "test_what_the_hooks_run_or_load")
ZONES = ("", "UTC")  # why: GitHub's runner is on UTC; a test passed on the Mac and failed there (#1737)
# why: these files hold no time or zone logic (no time, datetime or TZ in them), so the UTC run repeats the local run
# and costs one more build of the Layout Editor panel; one run each (lane LE-T of wiki/projects/repo-trim.md)
ONE_ZONE = (
    "factory/audit/tests/test_le_cutover.py",
    "factory/audit/tests/test_build_layout_le.py",
    "factory/audit/tests/test_le_mast_parity.py",
)
# why: make ready PR=N puts PR=N in the environment and MAKEFLAGS of every make a test runs; GitHub runs no make
MAKE_VARS = ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEFILES", "MAKEOVERRIDES")
MAKE_ASSIGN = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=")


def github_env(environ: Mapping[str, str], zone: str) -> dict[str, str]:
    words = re.split(r"(?<!\\)\s+", environ.get("MAKEFLAGS", ""))
    drop = set(MAKE_VARS) | {m.group(1) for w in words if (m := MAKE_ASSIGN.match(w))}
    return {k: v for k, v in unit_env(environ).items() if k not in drop} | ({"TZ": zone} if zone else {})


class Job(NamedTuple):
    test: str
    k_name: str = ""
    tz: str = ""


def touches_hook_code(paths: list[str]) -> bool:
    return any((p.endswith(".py") and p.startswith(HOOK_LOADED)) or p in HOOK_OTHER for p in paths)


def changed_tests(paths: list[str], root: Path) -> list[str]:
    def is_test(p: str) -> bool:
        pure = PurePosixPath(p)
        return pure.parent.name == "tests" and pure.name.startswith("test_") and pure.suffix == ".py"

    return [p for p in paths if is_test(p) and not p.startswith(data_tests.LEFT_OUT) and (root / p).is_file()]


def renames(root: Path, base: str) -> tuple[list[tuple[str, str]], str]:
    merge_base = git_lines(root, "merge-base", base, "HEAD")
    if len(merge_base) != 1:
        raise ChangedFilesError(f"no merge base with {base}: git merge-base printed {merge_base!r}")
    # why: make ready commits before this step, so the index is the branch; a staged git mv counts in a --list run
    fields = git_paths(root, "diff", "--cached", "-M", "--name-status", merge_base[0], "--")
    moves: list[tuple[str, str]] = []
    at = 0
    while at < len(fields):
        if fields[at][0] in "RC":
            if fields[at][0] == "R":
                moves.append((fields[at + 1], fields[at + 2]))
            at += 3
        else:
            # why: git reports a move that also rewrote the file, or one past its rename limit, as D plus A
            if fields[at][0] == "D":
                moves.append((fields[at + 1], ""))
            at += 2
    return moves, merge_base[0]


def folders(paths: list[str]) -> set[str]:
    return {str(d) for p in paths for d in PurePosixPath(p).parents if "/" in str(d)}


def moved_names(moves: list[tuple[str, str]], now: list[str], before: list[str]) -> set[str]:
    # why: a test names a moved folder (tools/wiring/) more often than a file in it; one part alone names too much
    held_now, held_before = folders(now), folders(before)
    names: set[str] = set()
    for old, new in moves:
        names |= {p for p in (old, new) if p}
        names |= folders([old]) - held_now
        names |= folders([new]) - held_before
    return names


# why: one regex alternation of every name cost text size times names (200 moves: 28 s); this is one pass a file
class Finder(NamedTuple):
    names: frozenset[str]
    depth: int
    odd: re.Pattern[str] | None  # why: a name with a character outside TOKEN (a space, a plus) is matched by regex

    @classmethod
    def of(cls, names: set[str]) -> Finder:
        plain = {n for n in names if TOKEN.fullmatch(n)}
        odd = sorted(names - plain, key=len, reverse=True)
        bounded = "|".join(f"(?<!{PATH_CHAR}){re.escape(n)}(?!{PATH_CHAR})" for n in odd)
        return cls(
            frozenset(plain), max((n.count("/") + 1 for n in plain), default=0), re.compile(bounded) if odd else None
        )

    def search(self, text: str) -> bool:
        for token in TOKEN.findall(text):
            parts = token.split("/")
            for start in range(len(parts)):
                for end in range(start + 1, min(len(parts), start + self.depth) + 1):
                    if "/".join(parts[start:end]) in self.names:
                        return True
        return bool(self.odd and self.odd.search(text))


def move_tests(names: set[str], root: Path, test_files: list[str], read=lambda p: p.read_text("utf-8")) -> list[str]:
    if not names:
        return []
    finder = Finder.of(names)
    found = [t for t in MOVE_ALWAYS if (root / t).is_file()]
    for rel in test_files:
        try:
            text = read(root / rel)
        except (OSError, UnicodeDecodeError):
            continue
        if rel not in found and finder.search(text):
            found.append(rel)
    return found


def jobs(paths: list[str], root: Path, moved: list[str] | None = None) -> list[Job]:
    found = [Job(t, "", zone) for t in changed_tests(paths, root) for zone in (ZONES[:1] if t in ONE_ZONE else ZONES)]
    found += [Job(t) for t in moved or [] if Job(t) not in found]
    return found + ([Job(*HOOK_TEST)] if touches_hook_code(paths) else [])


def run_job(job: Job, root: Path, main: Path | None) -> tuple[bool, str]:
    rel, name, zone = job
    python, note = data_tests.python_for(rel, root, main)
    argv = [python, "-m", "unittest", "discover", "-b", "-q", "-s", str(Path(rel).parent), "-p", Path(rel).name]
    env = github_env(os.environ, zone)
    try:
        done = subprocess.run(
            argv + (["-k", name] if name else []),
            cwd=root,
            capture_output=True,
            text=True,
            timeout=data_tests.TIMEOUT,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {data_tests.TIMEOUT} s"
    return done.returncode == 0, done.stdout + done.stderr + (f"\n{note}" if note and done.returncode else "")


def label(job: Job) -> str:
    rel, name, zone = job
    return f"{rel}{f' -k {name}' if name else ''} ({f'TZ={zone}' if zone else 'local time'})"


def main(argv: list[str] | None = None, root: Path = ROOT, run=run_job) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--git", action="store_true", required=True, help="read this checkout's changes from git")
    parser.add_argument("--base", default="origin/main", help="the branch to diff against")
    parser.add_argument("--list", action="store_true", help="print the runs, make none")
    args = parser.parse_args(argv)
    try:
        paths = changed_files(root, args.base)
        moves, merge_base = renames(root, args.base)
        names = (
            moved_names(moves, git_paths(root, "ls-files"), git_paths(root, "ls-tree", "-r", "--name-only", merge_base))
            if moves
            else set()
        )
        tests = [t for t in git_lines(root, "ls-files", "*tests/test_*.py") if not t.startswith(data_tests.LEFT_OUT)]
    except ChangedFilesError as e:
        print(f"github parity: git cannot say what changed ({e})", file=sys.stderr)
        return 2
    moved = move_tests(names, root, tests)
    if moved:
        print(
            f"github parity: {len(moves)} moved or deleted file(s); running the {len(moved)} test file(s) that name their paths"
        )
    todo = jobs(paths, root, moved)
    if not todo:
        print("github parity: no changed test module, no moved file and no change to what the hooks run or load")
        return 0
    if args.list:
        print("\n".join(map(label, todo)))
        return 0
    main_root = data_tests.main_checkout(root) if any(j[0].startswith(data_tests.OPS) for j in todo) else None
    with ThreadPoolExecutor(data_tests.WORKERS) as pool:
        results = list(pool.map(lambda j: run(j, root, main_root), todo))
    failed = []
    for job, (ok, output) in zip(todo, results, strict=True):
        print(f"{'ok' if ok else 'FAILED'} {label(job)}")
        if not ok:
            failed.append(label(job))
            print("\n".join(f"    {line}" for line in output.strip().splitlines()[-data_tests.TAIL :]))
    if failed:
        print(f"github parity: {len(failed)} of {len(todo)} failed: {'; '.join(failed)}")
        return 1
    print(f"github parity: {len(todo)} run(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
