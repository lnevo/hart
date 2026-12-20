#!/usr/bin/env hart-python
"""Run a command and add its row to the local step-timings log (make static): wiki/projects/test-cleanup.md, lane G."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths  # noqa: E402

import run_progress  # noqa: E402

# why: the row is the one make ready and make panels write (run_progress.record): wall seconds, ok or failed, mode
# why: (step_timings.sh's rule), then the CPU seconds of the command and what it ran; the command's exit code is passed on
USAGE = "usage: timed_run.py RUNNER STEP -- COMMAND [ARGS...]"


def schematic_mode(env: Mapping[str, str] | None = None) -> str:
    # why: cold when the schematic cache folder (SCHEMATIC_CACHE, else the shared cache's) is off, missing or empty
    env = os.environ if env is None else env
    if "SCHEMATIC_CACHE" in env:
        if not env["SCHEMATIC_CACHE"].strip():
            return "cold"
        folder = Path(env["SCHEMATIC_CACHE"]).expanduser()
    else:
        folder = paths.cache_dir("schematic")
    try:
        return "warm" if folder.is_dir() and any(folder.iterdir()) else "cold"
    except OSError:
        return "cold"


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
                f"{run_progress.extras(runner, step, cpu=took.cpu) if took.cpu is not None else ''}\n"
            )
    except OSError:
        return


def main(argv: list[str]) -> int:
    if len(argv) < 4 or argv[2] != "--":
        print(USAGE, file=sys.stderr)
        return 2
    runner, step, command = argv[0], argv[1], argv[3:]
    mode, began, cpu0 = schematic_mode(), time.monotonic(), run_progress.children_cpu()
    code = subprocess.run(command, check=False).returncode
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
