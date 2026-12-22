#!/usr/bin/env hart-python
"""Run a command and add its row to the local step-timings log (make static): wiki/projects/test-cleanup.md, lane G."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import run_progress  # noqa: E402

# why: the row is the one make ready and make panels write (run_progress.record): wall seconds, ok or failed, mode
# why: (step_timings_run_mode), then the CPU seconds of the command and what it ran; the command's exit code is passed on
USAGE = "usage: timed_run.py RUNNER STEP -- COMMAND [ARGS...]"


HELPER = Path(__file__).resolve().parents[2] / "factory/pipeline/step_timings.sh"


def run_mode(via: str, root: Path = HELPER.parents[2]) -> str:
    # why: step_timings_run_mode is the one rule (check.sh's rows of the same run use it); static reads its scan caches
    # why: an empty mode when bash or the helper fails: the row is still written, as step_timings.sh leaves it empty
    script = 'source "$1" 2>/dev/null && step_timings_run_mode "$2" "$3"'
    try:
        out = subprocess.run(
            ["bash", "-c", script, "timed_run", str(HELPER), str(root), via],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    return out if out in ("cold", "warm") else ""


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
    mode, began, cpu0 = run_mode(runner), time.monotonic(), run_progress.children_cpu()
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
