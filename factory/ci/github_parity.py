#!/usr/bin/env python3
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
from portal_inputs import ChangedFilesError, changed_files

# why: test_check_ruff's hook test follows the imports of the hooks through these folders (#1762, #1767)
HOOK_LOADED = (".claude/hooks/", "tools/agent/", "factory/audit/", "tools/hartlib/src/", "factory/repo/", "factory/pipeline/")
HOOK_OTHER = ("ruff.toml", "ops/hart-ops/card_pipeline/private_name.py")
HOOK_TEST = ("factory/audit/tests/test_check_ruff.py", "test_what_the_hooks_run_or_load")
ZONES = ("", "UTC")  # why: GitHub's runner is on UTC; a test passed on the Mac and failed there (#1737)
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


def jobs(paths: list[str], root: Path) -> list[Job]:
    found = [Job(t, "", zone) for t in changed_tests(paths, root) for zone in ZONES]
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
    except ChangedFilesError as e:
        print(f"github parity: git cannot say what changed ({e})", file=sys.stderr)
        return 2
    todo = jobs(paths, root)
    if not todo:
        print("github parity: no changed test module and no change to what the hooks run or load")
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
