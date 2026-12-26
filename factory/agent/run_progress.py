#!/usr/bin/env hart-python
"""Progress lines for long runs, ETAs from the step-timings log: wiki/projects/repo-trim.md, lane P1."""

from __future__ import annotations

import os
import re
import sys
import tempfile
import time
import unittest
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", root=hartlib.root.find_root(__file__))
from timing_rows import (  # noqa: E402
    LOG_ENV as LOG_ENV,
    NO_HISTORY as NO_HISTORY,
    PENDING,
    PREFIX,
    RUN_ENV,
    TESTS_ENV,
    WAITS_ENV,
    Took,
    children_cpu,
    count as count,
    cpu_since,
    detail_words as detail_words,
    eta,
    extras as extras,
    host as host,
    last_row as last_row,
    left_text,
    note as note,
    past as past,
    pct,
    record,
    seconds_since as seconds_since,
    slug,
    store as store,
    timed as timed,
    write_row,
)

TEST_DEF = re.compile(r"^\s*(?:async\s+)?def test", re.M)
RAN = re.compile(r"^Ran (\d+) tests?", re.M)
USAGE = "usage: run_progress.py unit FOLDER PATTERN [PAST_SECONDS]"
SUB_RUNNER = (
    "ready-step"  # why: the parts of a make ready step (each check, the tests, golden, plan checks, repeat-red)
)
# why: -c keeps the working folder first on sys.path, where a script run would put factory/agent
UNIT_CODE = f"import runpy; runpy.run_path({str(Path(__file__).resolve())!r}, run_name='__main__')"


def begin_run() -> str:
    # why: the id and the waits file reach every command the run starts through the environment
    run = f"{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}"
    handle, waits = tempfile.mkstemp(prefix="hart-run-waits-")
    os.close(handle)
    os.environ[RUN_ENV], os.environ[WAITS_ENV] = run, waits
    return run


def run_waits() -> float:
    # why: the seconds of every wait row written under this run so far; 0 with no run or an unreadable file
    file = os.environ.get(WAITS_ENV, "")
    try:
        return sum(float(word) for word in Path(file).read_text(encoding="utf-8").split()) if file else 0.0
    except (OSError, ValueError):
        return 0.0


def end_run() -> None:
    if file := os.environ.pop(WAITS_ENV, ""):
        Path(file).unlink(missing_ok=True)
    os.environ.pop(RUN_ENV, None)


@dataclass
class Steps:
    what: str
    runner: str
    names: Sequence[str]
    say: Callable[[str], None]
    history: Mapping[str, float]
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = datetime.now
    log: Callable[[str, str, float, str], None] = record
    current: tuple[str, float] | None = None
    cpu_began: float | None = None  # why: the children's CPU when the current step began (children_cpu)
    started: float = field(default=0.0)
    stopped: str = ""  # why: make ready's run event names the step a failed run stopped in, after finish cleared it
    waits_began: float = 0.0  # why: run_waits() when the current step began; the step's row leaves those seconds out

    def __post_init__(self) -> None:
        self.started = self.clock()

    def _close(self, result: str) -> None:
        if self.current is not None:
            name, began = self.current
            self.stopped = name if result != "ok" else ""
            waited = run_waits() - self.waits_began
            net = max(0.0, self.clock() - began - waited)
            if self.log is record:
                if waited >= 0.5:  # why: only record() pops PENDING (marks), so another log would leave it stale
                    mode, words = PENDING.get(f"{self.runner}:{slug(name)}", ("", ""))
                    PENDING[f"{self.runner}:{slug(name)}"] = (mode, f"{words} wait={waited:.0f}".strip())
                write_row(self.runner, name, Took(net, cpu_since(self.cpu_began)), result)
            else:
                self.log(self.runner, name, net, result)
            self.current = None

    @contextmanager
    def sub(self, name: str) -> Iterator[None]:
        # why: a part of the current step gets its own SUB_RUNNER row, net of the waits inside it; no row from a test's Steps
        began, waits, cpu0, result = self.clock(), run_waits(), children_cpu(), "failed"
        try:
            yield
            result = "ok"
        finally:
            took = Took(max(0.0, self.clock() - began - (run_waits() - waits)), cpu_since(cpu0))
            if self.log is record:
                write_row(SUB_RUNNER, name, took, result)

    def step(self, name: str) -> None:
        # why: ends the step before (recorded ok) and prints the new one's line; an unlisted name counts as the last
        self._close("ok")
        if name == "tests" and self.log is record:
            handle, os.environ[TESTS_ENV] = tempfile.mkstemp(prefix="hart-tests-ran-")
            os.close(handle)
        keys = [slug(n) for n in self.names]
        index = list(self.names).index(name) if name in self.names else len(keys) - 1
        known = all(k in self.history for k in keys)
        whole = sum(self.history[k] for k in keys) if known else 0.0
        share = pct(sum(self.history[k] for k in keys[:index]), whole) if whole else pct(index, len(keys))
        ahead = keys[index:]
        left = sum(self.history[k] for k in ahead) if all(k in self.history for k in ahead) else None
        self.say(f"{PREFIX} {self.what} step {index + 1} of {len(keys)} ({share}%): {name}; {eta(left, self.now())}")
        self.current = (name, self.clock())
        self.cpu_began, self.waits_began = children_cpu(), run_waits()

    def finish(self, ok: bool) -> None:
        self._close("ok" if ok else "failed")
        end_run()
        took = left_text(self.clock() - self.started)
        self.say(f"{PREFIX} {self.what} {'done' if ok else 'stopped'} after {took}")


def estimate_tests(folder: Path) -> int:
    # why: the count before a suite runs; subTests and mixins make it approximate, so the line shows ~
    total = 0
    for path in folder.rglob("test*.py"):
        try:
            total += len(TEST_DEF.findall(path.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return total


def tests_ran(output: str) -> int | None:
    found = RAN.findall(output)
    return int(found[-1]) if found else None


@dataclass
class Tenths:
    what: str
    total: int
    past_seconds: float | None
    say: Callable[[str], None]
    clock: Callable[[], float] = time.monotonic
    shown: int = -1
    started: float = 0.0

    def __post_init__(self) -> None:
        self.started = self.clock()

    def ran(self, done: int) -> None:
        # why: one line each time the tests run cross another tenth of the total
        tenth = 10 * done // self.total if self.total else 10
        if tenth <= self.shown:
            return
        self.shown = tenth
        left = None if self.past_seconds is None else self.past_seconds - (self.clock() - self.started)
        share = pct(done, self.total) if self.total else 100
        self.say(f"{PREFIX} {self.what} {count(done, self.total, 'tests')} ({share}%); {eta(left)}")


class TenthsResult(unittest.TextTestResult):
    tenths: Tenths | None = None  # why: one run per process; unit_main's runner sets it before the tests run

    def stopTest(self, test: unittest.TestCase) -> None:
        super().stopTest(test)
        if self.tenths is not None:
            self.tenths.ran(self.testsRun)


def unit_main(folder: str, pattern: str, past_seconds: float | None) -> None:
    # why: make test's run; run_tests.py starts it with -c (UNIT_CODE), so the working folder is first on sys.path,
    # why: as `python -m unittest` has it, not this script's folder
    def say(text: str) -> None:
        print(f"\n{text}", file=sys.stderr, flush=True)  # why: after the dots of the tests run so far

    class Runner(unittest.TextTestRunner):
        def _makeResult(self) -> unittest.TextTestResult:
            return TenthsResult(self.stream, self.descriptions, self.verbosity)

        def run(self, test: unittest.TestSuite | unittest.TestCase) -> unittest.TextTestResult:
            what = folder if pattern == "test_*.py" else f"{folder}/{pattern}"
            TenthsResult.tenths = Tenths(f"make test {what}", test.countTestCases(), past_seconds, say)
            TenthsResult.tenths.ran(0)
            return super().run(test)

    unittest.main(module=None, argv=["python -m unittest", "discover", "-s", folder, "-p", pattern], testRunner=Runner)


if __name__ == "__main__":
    if sys.argv[1:2] != ["unit"] or len(sys.argv) not in (4, 5):
        sys.exit(USAGE)
    unit_main(sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) == 5 else None)
