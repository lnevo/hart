#!/usr/bin/env hart-python
"""One row per test into the test-timings log: wiki/projects/test-cleanup.md, lane G."""

from __future__ import annotations

import os
import sys
import time
import unittest
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import paths  # noqa: E402

hartlib.root.use("factory/pipeline", root=hartlib.root.find_root(__file__))
import timing_rows  # noqa: E402

try:
    import resource
except ImportError:  # why: Windows has no resource module; the row then carries no CPU column
    resource = None  # type: ignore[assignment]

LOG_ENV = "HART_TEST_TIMINGS_LOG"  # why: step_timings.sh's switch, for this log: set and empty writes nothing
TESTS_ENV = (
    "HART_TESTS_RAN_FILE"  # why: set by make ready for its tests step (run_progress), so a row says where it ran
)
OUTCOMES = {"pass", "fail", "error", "skip"}
USAGE = "usage: unit_timings.py unit FOLDER PATTERN [PAST_SECONDS]"
# why: -c keeps the working folder first on sys.path, where a script run would put factory/agent
UNIT_CODE = f"import runpy; runpy.run_path({str(Path(__file__).resolve())!r}, run_name='__main__')"


def cpu_seconds() -> float | None:
    # why: user plus system seconds of this process and of the children it has waited for (git, make, python)
    if resource is None:
        return None
    own, kids = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return own.ru_utime + own.ru_stime + kids.ru_utime + kids.ru_stime


def store() -> Path | None:
    if LOG_ENV in os.environ:
        value = os.environ[LOG_ENV].strip()
        return Path(value).expanduser() if value else None
    return paths.cache_dir("test-timings.tsv")


def test_name(test: unittest.TestCase, files: dict[str, str]) -> str:
    # why: path::Class.method, as pytest names it: a bare module name is the same in two folders (test_x in tools/ and in factory/)
    module = type(test).__module__
    if module not in files:
        path = getattr(sys.modules.get(module), "__file__", None)
        try:
            files[module] = Path(path).resolve().relative_to(Path.cwd().resolve()).as_posix() if path else module
        except ValueError:
            files[module] = str(path or module)
    return f"{files[module]}::{test.id().removeprefix(module + '.')}"


def source() -> str:
    return "ready" if TESTS_ENV in os.environ else "test"


def row(stamp: str, origin: str, tree: str, result: tuple[str, float, float | None, str]) -> str:
    # why: tab-separated like step-timings.tsv: iso time, where it ran (ready or test), test id, wall s, CPU s, outcome, worktree; result is (test id, wall, CPU, outcome)
    test_id, wall, cpu, outcome = result
    took = "" if cpu is None else f"{cpu:.3f}"
    return f"{stamp}\t{origin}\t{test_id}\t{wall:.3f}\t{took}\t{outcome}\t{tree}\n"


class Recorder:
    # why: one list per run, appended to the log once at the end: a few microseconds a test, one write a run
    def __init__(self, log: Path | None | str = "default", clock: Any = time.perf_counter) -> None:
        self.log: Path | None = store() if isinstance(log, str) else log
        self.clock = clock
        self.rows: list[tuple[str, float, float | None, str]] = []
        self.files: dict[str, str] = {}
        self.began: tuple[float, float | None] | None = None
        self.outcome = "pass"

    def start(self) -> None:
        self.outcome = "pass"
        self.began = (self.clock(), cpu_seconds())

    def mark(self, outcome: str) -> None:
        self.outcome = outcome

    def stop(self, test: unittest.TestCase) -> None:
        if self.began is None:
            return
        wall = self.clock() - self.began[0]
        cpu = cpu_seconds()
        used = None if cpu is None or self.began[1] is None else max(0.0, cpu - self.began[1])
        self.rows.append((test_name(test, self.files), wall, used, self.outcome))
        self.began = None

    def flush(self) -> None:
        # why: a record, never a reason a run fails: a log that is off or cannot be written is left alone
        if self.log is None or not self.rows:
            return
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        text = "".join(row(stamp, source(), Path.cwd().name, r) for r in self.rows)
        try:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with self.log.open("a", encoding="utf-8") as out:
                out.write(text)
        except OSError:
            return
        self.rows = []


class TimedMixin:
    recorder: Recorder | None = None  # why: one run per process; the runner sets it before the tests run

    def startTest(self, test: unittest.TestCase) -> None:
        if self.recorder is not None:
            self.recorder.start()
        super().startTest(test)  # type: ignore[misc]

    def addFailure(self, test: unittest.TestCase, err: Any) -> None:
        self._mark("fail")
        super().addFailure(test, err)  # type: ignore[misc]

    def addError(self, test: unittest.TestCase, err: Any) -> None:
        self._mark("error")
        super().addError(test, err)  # type: ignore[misc]

    def addSubTest(self, test: unittest.TestCase, subtest: unittest.TestCase, err: Any) -> None:
        # why: a test that fails only inside self.subTest never reaches addFailure; the run fails, so its row must say so
        if err is not None:
            self._mark("fail" if issubclass(err[0], test.failureException) else "error")
        super().addSubTest(test, subtest, err)  # type: ignore[misc]

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        self._mark("skip")
        super().addSkip(test, reason)  # type: ignore[misc]

    def addUnexpectedSuccess(self, test: unittest.TestCase) -> None:
        self._mark("fail")
        super().addUnexpectedSuccess(test)  # type: ignore[misc]

    def stopTest(self, test: unittest.TestCase) -> None:
        super().stopTest(test)  # type: ignore[misc]
        if self.recorder is not None:
            self.recorder.stop(test)

    def _mark(self, outcome: str) -> None:
        if self.recorder is not None:
            self.recorder.mark(outcome)


class TimedResult(TimedMixin, unittest.TextTestResult):
    pass


class TimedRunner(unittest.TextTestRunner):
    resultclass = TimedResult  # type: ignore[assignment]  # why: a class works where unittest wants a factory

    def run(self, test: unittest.TestSuite | unittest.TestCase) -> Any:
        TimedResult.recorder = Recorder()
        try:
            return super().run(test)
        finally:
            TimedResult.recorder.flush()
            TimedResult.recorder = None


def unittest_command(python: str, root: Path) -> list[str]:
    # why: unit_timings.py is `python -m unittest` that also writes one row per test (HART_TEST_TIMINGS_LOG); -c keeps the working folder first on sys.path as -m does; a checkout without it runs plain
    timed = root / "factory/agent/unit_timings.py"
    if not timed.is_file():
        return [python, "-m", "unittest"]
    return [python, "-c", f"import runpy; runpy.run_path({str(timed)!r}, run_name='__main__')"]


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
        share = timing_rows.pct(done, self.total) if self.total else 100
        self.say(
            f"{timing_rows.PREFIX} {self.what} {timing_rows.count(done, self.total, 'tests')} ({share}%); {timing_rows.eta(left)}"
        )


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

    class TimedTenths(TimedMixin, TenthsResult):
        pass

    class Runner(unittest.TextTestRunner):
        def _makeResult(self) -> unittest.TextTestResult:
            return TimedTenths(self.stream, self.descriptions, self.verbosity)

        def run(self, test: unittest.TestSuite | unittest.TestCase) -> unittest.TextTestResult:
            what = folder if pattern == "test_*.py" else f"{folder}/{pattern}"
            TenthsResult.tenths = Tenths(f"make test {what}", test.countTestCases(), past_seconds, say)
            TenthsResult.tenths.ran(0)
            TimedTenths.recorder = Recorder()
            try:
                return super().run(test)
            finally:
                TimedTenths.recorder.flush()
                TimedTenths.recorder = None

    unittest.main(module=None, argv=["python -m unittest", "discover", "-s", folder, "-p", pattern], testRunner=Runner)


def main(argv: list[str]) -> int:
    # why: `python -m unittest ARGS` with the recorder on; unittest_command runs it with -c so the working folder stays first on sys.path, as -m has it
    # why: "unit FOLDER PATTERN [PAST_SECONDS]" is make test's run, with a progress line at each tenth (run_tests.py)
    if argv[:1] == ["unit"]:
        if len(argv) not in (3, 4):
            sys.exit(USAGE)
        unit_main(argv[1], argv[2], float(argv[3]) if len(argv) == 4 else None)
        return 0
    unittest.main(module=None, argv=["python -m unittest", *argv], testRunner=TimedRunner)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
