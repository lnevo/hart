#!/usr/bin/env hart-python
"""One job for many unit test files, each named as it starts, and the job fails unless every file was run whole.

    unit_batch.py [--seed N] FOLDER FILE... [-v] [--durations=N]   FILE is a test module name in FOLDER (test_a, no .py)

check.sh runs a folder's tiny test files through this. It prints `unit batch: <file>` as each file starts, so the last
name printed is the file that hung or was killed. The tests run in a child process; this process fails the job unless
the child ended well and every listed file was loaded from FOLDER, had a test and finished, so a test that exits early
with 0 cannot hide the files after it, and a same-named file elsewhere on the import path cannot run in its place. With
--seed the files and the tests inside each file run in the order of factory/ci/unit_order.py's shuffle. A file that took over 5 s is named in one
line at the end, to be listed in factory/ci/unit_solo.txt; it does not fail the job. Exit 0 done, 1 a file not run whole or a
test failed, 2 a bad call. With --durations each file prints its N slowest tests (0: all); -v names each test.
"""

from __future__ import annotations

import os
import random
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import unit_order

STATUS_ENV = "HART_UNIT_BATCH_STATUS"
SLOW_S = 5
USAGE = "usage: unit_batch.py [--seed N] FOLDER FILE..."


def note(status: Path, *words: object) -> None:
    with status.open("a", encoding="utf-8") as handle:
        handle.write(" ".join(str(w) for w in words) + "\n")


def run_file(name: str, folder: Path, seed: int | None, status: Path, durations: int | None, verbosity: int) -> bool:
    note(status, "start", name)
    print(f"unit batch: {name}", flush=True)
    suite = unittest.TestLoader().loadTestsFromName(name)
    module = sys.modules.get(name)
    where = Path(getattr(module, "__file__", "") or "").resolve()
    if module is not None and where != (folder / f"{name}.py").resolve():
        print(f"unit batch: {name} was loaded from {where}, not {folder / f'{name}.py'}", flush=True)
        return False
    tests = suite.countTestCases()
    note(status, "tests", name, tests)
    if hasattr(module, "load_tests"):
        print(f"unit batch: {name} has a load_tests hook; list it in factory/ci/unit_solo.txt", flush=True)
        note(status, "end", name, 0)
        return False
    if seed is not None:
        suite = unit_order.shuffled(suite, seed)
    result = unittest.TextTestRunner(buffer=True, verbosity=verbosity, durations=durations).run(suite)
    ok = result.wasSuccessful() and not result.shouldStop and (result.testsRun > 0 or bool(result.skipped))
    note(status, "end", name, int(ok))
    return ok


def child(seed: int | None, folder: Path, names: list[str], status: Path, durations: int | None, verbosity: int) -> int:
    folder = folder.resolve()
    sys.path.insert(0, str(folder))
    order = list(names)
    if seed is not None:
        random.Random(seed).shuffle(order)
    failed = False
    slow = []
    for name in order:
        began = time.monotonic()
        try:
            failed |= not run_file(name, folder, seed, status, durations, verbosity)
        except SystemExit as err:
            print(f"unit batch: {name} ended with SystemExit: {err}", flush=True)
            failed = True
        took = time.monotonic() - began
        if took > SLOW_S:
            slow.append(f"{name} ({took:.0f} s)")
    if slow:
        print(f"unit batch: over {SLOW_S} s, list in factory/ci/unit_solo.txt: {', '.join(slow)}", flush=True)
    return 1 if failed else 0


def problems(status: Path, names: list[str]) -> list[str]:
    seen: dict[str, dict[str, int]] = {n: {} for n in names}
    if status.exists():
        for line in status.read_text(encoding="utf-8").splitlines():
            word, name, *rest = line.split()
            if name in seen:
                seen[name][word] = int(rest[0]) if rest else 1
    out = []
    for name in names:
        got = seen[name]
        if "start" not in got:
            out.append(f"{name}: never started")
        elif "tests" not in got:
            out.append(f"{name}: not loaded from its folder")
        elif got["tests"] == 0:
            out.append(f"{name}: no test")
        elif "end" not in got:
            out.append(f"{name}: did not finish")
        elif not got["end"]:
            out.append(f"{name}: did not pass")
    return out


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    seed = durations = None
    if args and args[-1].startswith("--durations="):
        value = args.pop().partition("=")[2]
        if not value.isdigit():
            print(USAGE, file=sys.stderr)
            return 2
        durations = int(value)
    verbosity = 0
    if args[-1:] == ["-v"]:
        args.pop()
        verbosity = 2
    if args[:1] == ["--seed"]:
        if len(args) < 2 or not args[1].isdigit():
            print(USAGE, file=sys.stderr)
            return 2
        seed, args = int(args[1]), args[2:]
    if len(args) < 2:
        print(USAGE, file=sys.stderr)
        return 2
    folder, names = Path(args[0]), args[1:]
    if os.environ.get(STATUS_ENV):
        return child(seed, folder, names, Path(os.environ.pop(STATUS_ENV)), durations, verbosity)
    if seed is not None:
        env = f"PYTHONPATH={shlex.quote(os.environ['PYTHONPATH'])} " if os.environ.get("PYTHONPATH") else ""
        replay = shlex.join(["python3", "factory/ci/unit_batch.py", "--seed", str(seed), *args])
        print(f"unit order: seed {seed}; replay: {env}{replay}", flush=True)
    with tempfile.TemporaryDirectory(prefix="unit-batch-") as tmp:
        status = Path(tmp) / "status"
        env = {**os.environ, STATUS_ENV: str(status)}
        done = subprocess.run([sys.executable, __file__, *sys.argv[1:]], env=env, check=False)
        found = problems(status, names)
    for line in found:
        print(f"unit batch: FAILED: {line}", flush=True)
    return 1 if found or done.returncode != 0 else 0


if __name__ == "__main__":
    sys.exit(main())
