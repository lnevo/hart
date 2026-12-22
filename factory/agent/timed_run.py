#!/usr/bin/env hart-python
"""Run a command and add its row to the local step-timings log (make static): wiki/projects/test-cleanup.md, lane G."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import fingerprint, paths  # noqa: E402

import run_progress  # noqa: E402

# why: the row is the one make ready and make panels write (run_progress.record): wall seconds, ok or failed, mode
# why: (static_mode), then the CPU seconds of the command and what it ran; the command's exit code is passed on
USAGE = "usage: timed_run.py RUNNER STEP -- COMMAND [ARGS...]"
AUDIT = Path(__file__).resolve().parents[2] / "factory/audit"
# why: make static never writes the schematic cache, so that cache's state (step_timings_cache_mode) logged every static
# why: run cold. Measured 2026-12-22 on the Mac, job by job, with HART_CACHE_DIR empty and then filled: habits 17.0 s
# why: cold, 1.3 s warm, boundaries 7.5 s against 2.1 s (their ScanCache files), the gap between a 28 s and a 9 s run;
# why: map-imports (pipeline-map, 4.9 against 2.5 s) and an empty __pycache__ (0.1 to 0.2 s a job) add little.
STATIC_SCANS = (("habits", "check_habits.py"), ("boundaries", "check_boundaries.py"))


def static_mode() -> str:
    # why: warm only when each check's file under its current key is there: scan_cache.ScanCache names it from the
    # why: Python version, scan_cache.py and the check's own file, so an edit to one starts that check cold; an older
    # why: key's file in the folder does not count. timed_run runs on the Python make static's checks run on (PY).
    try:
        for name, rule in STATIC_SCANS:
            current = fingerprint.key(sys.version, AUDIT / "scan_cache.py", AUDIT / rule)
            if not (paths.cache_dir(f"scan-{name}") / current).is_file():
                return "cold"
    except OSError:
        return "cold"
    return "warm"


def add_row(runner: str, step: str, took: run_progress.Took, result: str, mode: str) -> None:
    # why: the line run_progress.record writes, with the mode column filled; a log that is off or unwritable is left alone
    log = run_progress.store()
    if log is None:
        return
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as out:
            out.write(
                f"{stamp}\t{runner}\t{run_progress.slug(step)}\t{took.seconds:.0f}\t{result}\t{mode}\t{Path.cwd().name}"
                f"{run_progress.extras(runner, step, cpu=took.cpu)}\n"
            )
    except OSError:
        return


def main(argv: list[str]) -> int:
    if len(argv) < 4 or argv[2] != "--":
        print(USAGE, file=sys.stderr)
        return 2
    runner, step, command = argv[0], argv[1], argv[3:]
    mode, began, cpu0 = static_mode(), time.monotonic(), run_progress.children_cpu()
    # why: check.sh labels its step rows with this run's mode; make static never writes the cache it would read
    code = subprocess.run(command, check=False, env={**os.environ, "HART_RUN_MODE": mode}).returncode
    add_row(
        runner,
        step,
        run_progress.Took(time.monotonic() - began, run_progress.cpu_since(cpu0)),
        "failed" if code else "ok",
        mode,
    )
    return code


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except FileNotFoundError as err:
        print(f"timed_run: {err}", file=sys.stderr)
        sys.exit(127)
