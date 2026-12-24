from __future__ import annotations

import os
import re
import statistics
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths

try:
    import resource
except ImportError:  # why: Windows has no resource module; a row then has no CPU column
    resource = None  # type: ignore[assignment]

LOG_ENV = "HART_STEP_TIMINGS_LOG"  # why: step_timings.sh's switch; set and empty writes and reads nothing
TESTS_ENV = "HART_TESTS_RAN_FILE"  # why: set for make ready's tests step; unit_timings.py labels its rows "ready" by it
# why: D1220-2b96 A log gaps; begin_run names a make ready run, and every row written under it (wait rows from
# why: capacity.py and win_run.sh too) carries run=<id>; each wait's seconds also go into the waits file, so a step row is net of them
RUN_ENV = "HART_RUN_ID"
WAITS_ENV = "HART_RUN_WAITS"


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
    if LOG_ENV in os.environ:
        value = os.environ[LOG_ENV].strip()
        return Path(value).expanduser() if value else None
    return paths.timings_log()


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
    # why: columns 8 to 12 of a row: via (empty), tests run (empty), 1-minute load, detail (k=v words), CPU seconds; timings.parse_line drops them
    # why: the detail always ends with host=mac|windows|cloud when host() knows it (step_timings.sh's rows too)
    if where := host():
        detail = f"{detail} host={where}".strip()
    tail = "" if cpu is None else f"\t{cpu:.1f}"
    if runner != "ready":
        return (f"\t\t\t\t{detail}" if detail or tail else "") + tail
    if path := ready_path():
        detail = f"{detail} path={path}".strip()
    if file := os.environ.pop(TESTS_ENV, ""):
        Path(file).unlink(missing_ok=True)
    try:
        load = f"{os.getloadavg()[0]:.2f}"
    except OSError:
        load = ""
    # why: column 9 (tests run) stays empty; nothing has written a count since the picker went (ci-trim L20)
    return f"\t\t\t{load}" + (f"\t{detail}" if detail or tail else "") + tail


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


PREFIX = "progress:"
NO_HISTORY = "ETA unknown (no past runs)"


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
