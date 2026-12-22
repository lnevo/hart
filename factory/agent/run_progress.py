#!/usr/bin/env hart-python
"""Progress lines for long runs, ETAs from the step-timings log: wiki/projects/repo-trim.md, lane P1."""

from __future__ import annotations

import importlib.util
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths  # noqa: E402

try:
    import resource
except ImportError:  # why: Windows has no resource module; a row then has no CPU column
    resource = None  # type: ignore[assignment]

PREFIX = "progress:"
NO_HISTORY = "ETA unknown (no past runs)"
LOG_ENV = "HART_STEP_TIMINGS_LOG"  # why: step_timings.sh's switch; set and empty writes and reads nothing
TEST_DEF = re.compile(r"^\s*(?:async\s+)?def test", re.M)
RAN = re.compile(r"^Ran (\d+) tests?", re.M)
TESTS_ENV = "HART_TESTS_RAN_FILE"  # why: changed_tests.py writes how many tests it ran here; record() reads it into the tests row
USAGE = "usage: run_progress.py unit FOLDER PATTERN [PAST_SECONDS]"
# why: D1220-2b96 A log gaps; begin_run names a make ready run, and every row written under it (wait rows from
# why: capacity.py and win_run.sh too) carries run=<id>; each wait's seconds also go into the waits file, so a step row is net of them
RUN_ENV = "HART_RUN_ID"
WAITS_ENV = "HART_RUN_WAITS"
SUB_RUNNER = (
    "ready-step"  # why: the parts of a make ready step (each check, the tests, golden, plan checks, repeat-red)
)
# why: -c keeps the working folder first on sys.path, where a script run would put factory/agent
UNIT_CODE = f"import runpy; runpy.run_path({str(Path(__file__).resolve())!r}, run_name='__main__')"


def children_cpu() -> float | None:
    # why: user plus system seconds of the commands this process has run and waited for; a step's CPU is the difference
    if resource is None:
        return None
    kids = resource.getrusage(resource.RUSAGE_CHILDREN)
    return kids.ru_utime + kids.ru_stime


def cpu_since(before: float | None) -> float | None:
    after = children_cpu()
    return None if before is None or after is None else max(0.0, after - before)


def slug(name: str) -> str:
    # why: timings.py reads a step name only as [a-z0-9][a-z0-9-]*
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "step"


def store() -> Path | None:
    # why: the log check.sh already writes (factory/pipeline/step_timings.sh); no second store
    # why: its home is the main checkout's .cache/hart whatever HART_CACHE_DIR says (step_timings_home)
    if LOG_ENV in os.environ:
        value = os.environ[LOG_ENV].strip()
        return Path(value).expanduser() if value else None
    return paths.main_checkout() / ".cache" / "hart" / "step-timings.tsv"


def past(runner: str, log: Path | None = None, common: float = 0.0) -> dict[str, float]:
    # why: the median of each step's ok runs; {} when the log is off, missing or unreadable
    # why: common=0.5 keeps only steps with at least half the ok rows of the runner's most logged step (skips rare steps)
    path = log if log is not None else store()
    try:
        text = path.read_text(encoding="utf-8", errors="replace") if path else ""
    except OSError:
        return {}
    found: dict[str, list[float]] = {}
    for row in text.splitlines():
        cols = row.split("\t")
        if len(cols) >= 5 and cols[1] == runner and cols[4] == "ok":
            try:
                found.setdefault(cols[2], []).append(float(cols[3]))
            except ValueError:
                continue
    most = max((len(secs) for secs in found.values()), default=0)
    return {step: statistics.median(secs) for step, secs in found.items() if len(secs) >= common * most}


PENDING: dict[
    str, tuple[str, str]
] = {}  # why: "runner:step" to the (mode, detail) its next row carries; note() sets it


def note(step: str, mode: str = "", detail: str = "", runner: str = "ready") -> None:
    # why: a step's row is written when the next step begins; the golden gate's hit or built and the pr row's PR wait here
    PENDING[f"{runner}:{slug(step)}"] = (mode, detail)


def marks(runner: str, step: str, result: str) -> tuple[str, str]:
    # why: a make ready start row's mode is ran or refused (a failed start is a refusal, not an attempt)
    mode, detail = PENDING.pop(f"{runner}:{slug(step)}", ("", ""))
    if runner == "ready" and slug(step) == "start":
        mode = "ran" if result == "ok" else "refused"
    if run := os.environ.get(RUN_ENV, "").strip():
        detail = f"{detail} run={run}".strip()
    return mode, detail


KIND: dict[str, str] = {}  # why: the CI path of this checkout's change, asked of changed_kind.py once a run


def ready_path() -> str:
    # why: JOB 23: full, docs or light, the path check.yml would take for this change ("full: no changed paths" is full); empty when it cannot be read
    if "path" not in KIND:
        script = paths.REPO_ROOT / "factory/ci/changed_kind.py"
        try:
            done = subprocess.run(
                [sys.executable, str(script), "--git"], capture_output=True, text=True, timeout=30, check=False
            )
            word = done.stdout.split(":", 1)[0].strip() if done.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            word = ""
        KIND["path"] = word if word in ("full", "docs", "light") else ""
    return KIND["path"]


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


OSRELEASE = Path("/proc/sys/kernel/osrelease")  # why: holds "microsoft" under WSL (the Windows box's runs)
# why: Claude Code sets CLAUDE_CODE_REMOTE=true in a cloud session; the repo has no other cloud signal
CLOUD_ENV = "CLAUDE_CODE_REMOTE"
# why: set, HART_TIMINGS_HOST names the host (mac, windows or cloud; any other value is none); tests pin it
HOST_ENV = "HART_TIMINGS_HOST"
HOSTS = ("mac", "windows", "cloud")


def host(env: Mapping[str, str] | None = None, platform: str | None = None, release: str | None = None) -> str:
    # why: the machine a row's step ran on, the detail word host=; "" when it is none of the three (never guessed)
    env = os.environ if env is None else env
    if HOST_ENV in env:
        return env[HOST_ENV].strip() if env[HOST_ENV].strip() in HOSTS else ""
    if env.get(CLOUD_ENV, "").strip().lower() not in ("", "0", "false"):
        return "cloud"
    if release is None:
        try:
            release = OSRELEASE.read_text(encoding="utf-8", errors="replace")
        except OSError:
            release = ""
    platform = sys.platform if platform is None else platform
    if env.get("WSL_DISTRO_NAME") or "microsoft" in release.lower() or platform in ("win32", "cygwin", "msys"):
        return "windows"
    return "mac" if platform == "darwin" else ""


def extras(runner: str, step: str, detail: str = "", cpu: float | None = None) -> str:
    # why: columns 8 to 12 of a row: via (empty), tests run (make ready's tests step only), 1-minute load, detail (k=v words), CPU seconds; timings.parse_line drops them
    # why: the detail always ends with host=mac|windows|cloud when host() knows it (step_timings.sh's rows too)
    if where := host():
        detail = f"{detail} host={where}".strip()
    tail = "" if cpu is None else f"\t{cpu:.1f}"
    if runner != "ready":
        return (f"\t\t\t\t{detail}" if detail or tail else "") + tail
    if path := ready_path():
        detail = f"{detail} path={path}".strip()
    ran, file = "", os.environ.pop(TESTS_ENV, "")
    if file and slug(step) == "tests":
        try:
            ran = Path(file).read_text(encoding="utf-8").strip()
        except OSError:
            ran = ""
    if file:
        Path(file).unlink(missing_ok=True)
    try:
        load = f"{os.getloadavg()[0]:.2f}"
    except OSError:
        load = ""
    return f"\t\t{ran}\t{load}" + (f"\t{detail}" if detail or tail else "") + tail


@dataclass(frozen=True)
class Took:
    seconds: float
    cpu: float | None = (
        None  # why: the children's CPU seconds (cpu_since); None where the platform has no resource module
    )


def record(runner: str, step: str, seconds: float, result: str, log: Path | None = None) -> None:
    write_row(runner, step, Took(seconds), result, log)


TAIL_BYTES = 1 << 20  # why: about two days of rows; a start row older than that counts as not found
DETAIL_COL = 10  # why: the detail column of a row from extras(): stamp ... worktree, via, tests run, load, detail


def detail_words(cols: Sequence[str]) -> dict[str, str]:
    words = cols[DETAIL_COL].split() if len(cols) > DETAIL_COL else []
    return dict(w.split("=", 1) for w in words if "=" in w)


def last_row(runner: str, step: str = "", log: Path | None = None, **match: str) -> list[str]:
    # why: the newest row of `runner` (of `step` when given, its detail holding every `match` word) in the log's tail;
    # why: [] when there is none or the log is off or unreadable
    path = log if log is not None else store()
    if path is None:
        return []
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - TAIL_BYTES))
            text = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    for row in reversed(text.splitlines()):
        cols = row.split("\t")
        if len(cols) < 5 or cols[1] != runner or (step and cols[2] != step):
            continue
        words = detail_words(cols)
        if all(words.get(k) == v for k, v in match.items()):
            return cols
    return []


def seconds_since(stamp: str) -> float | None:
    # why: a row's iso_time column to now; None when it does not read as one
    try:
        began = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return max(0.0, (datetime.now(timezone.utc) - began).total_seconds())


def write_row(runner: str, step: str, took: Took, result: str, log: Path | None = None) -> None:
    # why: a record, never a reason a run fails: a log that is off or cannot be written is left alone
    path = log if log is not None else store()
    if path is None:
        return
    if runner == "wait" and (waits := os.environ.get(WAITS_ENV, "")):
        try:
            with open(waits, "a", encoding="utf-8") as out:
                out.write(f"{took.seconds:.1f}\n")
        except OSError:
            pass
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    mode, detail = marks(runner, step, result)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as out:
            out.write(
                f"{stamp}\t{runner}\t{slug(step)}\t{took.seconds:.0f}\t{result}\t{mode}\t{Path.cwd().name}{extras(runner, step, detail, took.cpu)}\n"
            )
    except OSError:
        return


@contextmanager
def timed(runner: str, step: str, log: Path | None = None) -> Iterator[None]:
    # why: a wait or phase that costs minutes gets its own row (runner wait or land) beside the steps, so make cost can rank it
    began, cpu0 = time.monotonic(), children_cpu()
    result = "ok"
    try:
        yield
    except BaseException:
        result = "failed"
        raise
    finally:
        write_row(runner, step, Took(time.monotonic() - began, cpu_since(cpu0)), result, log)


def left_text(seconds: float) -> str:
    return f"{round(seconds / 60)}m" if seconds >= 90 else f"{max(0, round(seconds))}s"


def eta(left: float | None, now: datetime | None = None) -> str:
    if left is None:
        return NO_HISTORY
    at = (now or datetime.now()) + timedelta(seconds=max(0.0, left))
    return f"ETA {at:%H:%M} (~{left_text(left)} left, from past runs)"


def count(done: int, total: int, unit: str, about: bool = False) -> str:
    return f"{done} of {'~' if about else ''}{total} {unit}"


def pct(done: float, total: float) -> int:
    return int(100 * done / total) if total > 0 else 0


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

    # why: unit_timings sits beside this file, which -c (UNIT_CODE) does not put on sys.path, and the working folder stays first
    spec = importlib.util.spec_from_file_location("unit_timings", Path(__file__).resolve().with_name("unit_timings.py"))
    assert spec is not None and spec.loader is not None
    unit_timings: Any = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(unit_timings)

    class TimedTenths(unit_timings.TimedMixin, TenthsResult):
        pass

    class Runner(unittest.TextTestRunner):
        def _makeResult(self) -> unittest.TextTestResult:
            return TimedTenths(self.stream, self.descriptions, self.verbosity)

        def run(self, test: unittest.TestSuite | unittest.TestCase) -> unittest.TextTestResult:
            what = folder if pattern == "test_*.py" else f"{folder}/{pattern}"
            TenthsResult.tenths = Tenths(f"make test {what}", test.countTestCases(), past_seconds, say)
            TenthsResult.tenths.ran(0)
            TimedTenths.recorder = unit_timings.Recorder()
            try:
                return super().run(test)
            finally:
                TimedTenths.recorder.flush()
                TimedTenths.recorder = None

    unittest.main(module=None, argv=["python -m unittest", "discover", "-s", folder, "-p", pattern], testRunner=Runner)


if __name__ == "__main__":
    if sys.argv[1:2] != ["unit"] or len(sys.argv) not in (4, 5):
        sys.exit(USAGE)
    unit_main(sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) == 5 else None)
