#!/usr/bin/env hart-python
"""Run a command and add its row to the local step-timings log (make static): archive/history/wiki/projects/test-cleanup.md, lane G."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", root=hartlib.root.find_root(__file__))
import timing_rows  # noqa: E402

# why: the row is the one make ready and make panels write (timing_rows.write_row): wall seconds, ok or failed, mode,
# why: then the CPU seconds of the command and what it ran; the command's exit code is passed on
USAGE = "usage: timed_run.py RUNNER STEP -- COMMAND [ARGS...]"
MODE = "warm"  # why: no check of make static keeps a scan cache any more, so a static run is always logged warm


def main(argv: list[str]) -> int:
    if len(argv) < 4 or argv[2] != "--":
        print(USAGE, file=sys.stderr)
        return 2
    runner, step, command = argv[0], argv[1], argv[3:]
    began, cpu0 = time.monotonic(), timing_rows.children_cpu()
    # why: check.sh labels its step rows with this run's mode; make static never writes the cache it would read
    code = subprocess.run(command, check=False, env={**os.environ, "HART_RUN_MODE": MODE}).returncode
    took = timing_rows.Took(time.monotonic() - began, timing_rows.cpu_since(cpu0))
    timing_rows.note(step, MODE, runner=runner)
    timing_rows.write_row(runner, step, took, "failed" if code else "ok")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except FileNotFoundError as err:
        print(f"timed_run: {err}", file=sys.stderr)
        sys.exit(127)
