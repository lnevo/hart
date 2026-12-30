#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import os
import posixpath
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/ci", "factory/pipeline")
import capacity  # noqa: E402
import run_progress  # noqa: E402
import timing_rows  # noqa: E402
from unit_env import unit_env  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SCRIPT = "factory/agent/run_tests.py"
USAGE = (
    "PATH is a tests folder (unittest discover -s PATH) or one test file (discover -s its folder -p its name). Without --local it goes through "
    "`capacity.py heavy --remote-ok`: a quiet Mac runs it here; a busy Mac (capacity.py's HART_BUSY_LOAD), a free "
    "Windows slot and a checkout with no uncommitted or untracked files runs this commit on the box, pushed or not "
    "(win_run.sh, log in remote-logs); otherwise it waits for room on the Mac. Exit: 0 passed, 1 a run failed, 2 a bad path, else the remote run's code."
)


class PathError(Exception):
    pass


def repo_paths(paths: Sequence[str], root: Path = ROOT, cwd: Path | None = None) -> list[str]:
    here = Path.cwd() if cwd is None else cwd
    out: list[str] = []
    for raw in paths:
        full = (here / raw).resolve()
        try:
            rel = full.relative_to(root.resolve())
        except ValueError:
            raise PathError(f"{raw}: not in this checkout ({root})") from None
        if not (full.is_dir() or (full.is_file() and full.suffix == ".py")):
            raise PathError(f"{raw}: not a tests folder or a .py test file")
        out.append(rel.as_posix())
    return out


def unittest_argv(path: str, python: str = sys.executable, root: Path = ROOT, past: float | None = None) -> list[str]:
    # why: lane P1; unittest discover -s -p as `python -m unittest` runs it, with a progress line at each tenth
    head = [python, "-c", run_progress.UNIT_CODE, "unit"]
    tail = [] if past is None else [f"{past:.0f}"]
    if (root / path).is_dir():
        return [*head, path, "test_*.py", *tail]
    # why: discover puts the file's folder on sys.path, so a test that imports a sibling helper runs
    folder, name = posixpath.split(path)
    return [*head, folder or ".", name, *tail]


def real_git_first(path: str) -> str:
    # why: macOS's /usr/bin/git is a launcher, 14 ms a start against 4 ms for the git it starts
    if sys.platform != "darwin":
        return path
    try:
        found = subprocess.run(["/usr/bin/xcrun", "-f", "git"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return path
    folder = posixpath.dirname(found.strip())
    parts = path.split(os.pathsep)
    if not folder or "/usr/bin" not in parts:
        return path
    at = parts.index("/usr/bin")
    return os.pathsep.join([*parts[:at], folder, *parts[at:]])


def suite_env() -> dict[str, str]:
    env = unit_env(os.environ)
    return {**env, "PATH": real_git_first(env.get("PATH", os.defpath))}


def run_here(paths: Sequence[str], run: Callable[[list[str]], int] | None = None, root: Path = ROOT) -> int:
    env = suite_env()

    def default(argv: list[str]) -> int:
        return subprocess.run(argv, cwd=root, env=env).returncode

    runner = run or default
    history = timing_rows.past("unit")
    failed = []
    # why: lane T6b; every suite row of one run carries unit-run=<id> and suites=<n>, so the feed sums a whole run
    words = f"unit-run={time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()} suites={len(paths)}"
    for path in paths:
        started = time.monotonic()
        code = runner(unittest_argv(path, root=root, past=history.get(timing_rows.slug(path))))
        if root == ROOT:  # why: a test's temporary tree; its seconds would skew the real ETAs
            timing_rows.note(path, detail=words, runner="unit")
            timing_rows.record("unit", path, time.monotonic() - started, "ok" if code == 0 else "failed")
        if code != 0:
            failed.append(path)
    if failed:
        print(f"run_tests: failed: {' '.join(failed)}", file=sys.stderr, flush=True)
    return 1 if failed else 0


def slot_command(paths: Sequence[str]) -> list[str]:
    # why: python3 by name, so on the box its own .venv Python runs it
    return ["python3", SCRIPT, "--here", *paths]


def route(
    paths: Sequence[str],
    local: bool,
    say: Callable[[str], None],
    probes: capacity.HeavyProbes = capacity.HeavyProbes(),
    run: Callable[[list[str]], int] = lambda argv: subprocess.run(argv).returncode,
    on_mac: Callable[[list[str]], int] | None = None,
) -> int:
    cmd = slot_command(paths)
    mac = on_mac or (lambda c: capacity.run_heavy(c, say))
    if local:
        return mac(cmd)
    return capacity.run_heavy_or_remote(cmd, say, probes, run=run, local=mac)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="make test: unit tests in a heavy slot, on Windows when the Mac is full.", epilog=USAGE
    )
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--local", action="store_true", help="never send it to the Windows box")
    where.add_argument("--here", action="store_true", help="run now in this checkout, no slot")
    parser.add_argument("paths", nargs="+", metavar="PATH")
    opts = parser.parse_args(argv)
    try:
        paths = repo_paths(opts.paths)
    except PathError as err:
        print(f"run_tests: {err}", file=sys.stderr)
        return capacity.EXIT_USAGE
    if opts.here:
        return run_here(paths)
    os.chdir(ROOT)

    def say(line: str) -> None:
        print(line, file=sys.stderr, flush=True)

    return route(paths, opts.local, say)


if __name__ == "__main__":
    sys.exit(main())
