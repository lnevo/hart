#!/usr/bin/env hart-python
"""Progress lines for long runs, ETAs from the step-timings log: archive/history/wiki/projects/repo-trim.md, lane P1."""

from __future__ import annotations

import sys
import time
import unittest
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", root=hartlib.root.find_root(__file__))
from timing_rows import (  # noqa: E402
    LOG_ENV as LOG_ENV,
    PENDING as PENDING,
    PREFIX,
    RUN_ENV as RUN_ENV,
    WAITS_ENV as WAITS_ENV,
    count,
    detail_words as detail_words,
    eta,
    host as host,
    last_row as last_row,
    note as note,
    pct,
    record as record,
    seconds_since as seconds_since,
    store as store,
    timed as timed,
)

USAGE = "usage: run_progress.py unit FOLDER PATTERN [PAST_SECONDS]"
# why: -c keeps the working folder first on sys.path, where a script run would put factory/agent
UNIT_CODE = f"import runpy; runpy.run_path({str(Path(__file__).resolve())!r}, run_name='__main__')"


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
