"""Step-timings log rows for the build-times tests, from each line's columns."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_times_log import Log, Row, by_runner, ready_runs  # noqa: E402
from build_times_ready import ReadyRun, read_runs  # noqa: E402


def rows_of(lines: list[list[str]]) -> list[Row]:
    return [Row.of(cols) for cols in lines]


def log_of(lines: list[list[str]]) -> Log:
    return by_runner(rows_of(lines))


def ready_of(lines: list[list[str]]) -> list[ReadyRun]:
    return read_runs(ready_runs(rows_of(lines)), log_of(lines))
