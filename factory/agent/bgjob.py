#!/usr/bin/env hart-python
"""make ready BG=1, make panels BG=1 and their -wait commands (wiki/projects/process-reset.md, P-L23b)."""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import FrameType
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LOG_DIR = Path(os.environ.get("HART_JOB_LOGS") or Path.home() / ".cache/hart/jobs")
KEY_ENV = "HART_JOB_KEY"  # why: only the background job writes a result file
LOG_TAIL = 200
STOP_GRACE_SECONDS = 30
EXIT_ALREADY_RUNS = 3
READY = "factory/agent/ready.py"


class Job(NamedTuple):
    script: list[str]
    flags: set[str]
    takes_value: set[str]
    parser: str = ""  # why: its build_parser() names the options, so no second hand-kept list drifts from it
    remote_if: str = ""  # why: with this flag the job writes nothing back, so the Windows box may run it


JOBS: dict[str, Job] = {
    "ready": Job([READY], set(), set(), READY),  # why: BG=1 takes what ready.py takes, --eta included (P-L45)
    "panels": Job(
        ["factory/agent/capacity.py", "heavy", "--", "./jmri/build/schematic/build_panels.sh"],
        {"--check", "--full"},
        set(),
        remote_if="--check",
    ),
}
WAIT_HINT = {"ready": "make ready-wait", "panels": "make panels-wait"}


class JobError(Exception):
    pass


def key(job: str, root: Path = ROOT) -> str:
    return f"{job}-{root.name}"


def script_parser(script: Path) -> argparse.ArgumentParser:
    try:
        spec = importlib.util.spec_from_file_location(f"hart_bgjob_{script.stem}", script)
        if spec is None or spec.loader is None:
            raise ImportError(f"no loader for {script}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod  # why: dataclasses look their module up by name while the class is made
        spec.loader.exec_module(mod)
        parser = mod.build_parser()
    except Exception as e:  # why: fails closed: options that cannot be read refuse the job
        raise JobError(f"the options of {script.name} were not read: {e}") from e
    if not isinstance(parser, argparse.ArgumentParser):
        raise JobError(f"{script.name}: build_parser() gave {type(parser).__name__}, not an ArgumentParser")
    return parser


def parser_options(script: Path) -> tuple[set[str], set[str]]:
    flags: set[str] = set()
    valued: set[str] = set()
    for action in script_parser(script)._actions:  # why: argparse lists its options only here
        names = {o for o in action.option_strings if o.startswith("--")}
        if names and not isinstance(action, argparse._HelpAction):
            (flags if action.nargs == 0 else valued).update(names)
    return flags, valued


def command(job: str, args: list[str]) -> list[str]:
    if job not in JOBS:
        raise JobError(f"unknown job {job!r}: one of {', '.join(sorted(JOBS))}")
    script, flags, valued, parser, remote_if = JOBS[job]
    if parser:
        flags, valued = parser_options(ROOT / parser)
    rest = iter(args)
    for arg in rest:
        name = arg.split("=", 1)[0]
        if (name in flags and "=" not in arg) or (name in valued and "=" in arg):
            continue
        if name in valued:
            value = next(rest, None)
            # why: argparse in ready.py reads a value as an option when it starts with - and has no space
            if value is None or (value.startswith("-") and " " not in value):
                raise JobError(f"{job} {arg} needs a value")
            continue
        raise JobError(
            f"{job} does not take {arg}" if arg.startswith("-") else f"{job} takes only options, not {arg!r}"
        )
    if remote_if and remote_if in args and script[1:3] == ["heavy", "--"]:
        script = [script[0], "heavy", "--remote-ok", *script[2:]]
    return [sys.executable, *script, *args]


def job_pid(name: str, log_dir: Path) -> int | None:
    try:
        pid = int((log_dir / f"{name}.pid").read_text(encoding="utf-8"))
        line = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=30)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return pid if Path(__file__).name in line.stdout else None


def on_signal(signum: int, _frame: FrameType | None) -> None:
    raise JobError(f"stopped by signal {signal.Signals(signum).name}")


def stop_group(proc: subprocess.Popen[bytes], grace: float = STOP_GRACE_SECONDS) -> None:
    for sig, timeout in ((signal.SIGTERM, grace), (signal.SIGKILL, None)):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, sig)
        try:
            proc.wait(timeout)
            return
        except subprocess.TimeoutExpired:
            continue


def run(job: str, args: list[str], log_dir: Path = LOG_DIR, root: Path = ROOT) -> int:
    argv = command(job, args)
    name = os.environ.get(KEY_ENV, "")
    if not name:
        return subprocess.run(argv, cwd=root).returncode
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, on_signal)
    code, proc = 1, None
    try:
        # why: its own process group, so a stop reaches git, check.sh and the rest of the job's tree
        proc = subprocess.Popen(argv, cwd=root, start_new_session=True)
        code = proc.wait()
    except JobError as e:
        print(f"{job}: {e}", flush=True)
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, signal.SIG_IGN)
        if proc is not None:
            stop_group(proc)
    finally:
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / f"{name}.result").write_text(json.dumps({"code": code, "at": time.time()}), encoding="utf-8")
        (log_dir / f"{name}.pid").unlink(missing_ok=True)
        print(f"{name} ended with exit {code}", flush=True)
    return code


def start(
    job: str, args: list[str], log_dir: Path = LOG_DIR, root: Path = ROOT, spawn: Callable[..., Any] = subprocess.Popen
) -> int:
    command(job, args)
    name = key(job, root)
    log, result = log_dir / f"{name}.log", log_dir / f"{name}.result"
    pid = job_pid(name, log_dir)
    if pid is not None and not result.exists():
        print(
            f"{name} already runs (PID {pid}); log: {log}. Nothing new was started (exit {EXIT_ALREADY_RUNS}); "
            f"{WAIT_HINT[job]} waits for it, then run this again."
        )
        return EXIT_ALREADY_RUNS
    log_dir.mkdir(parents=True, exist_ok=True)
    result.unlink(missing_ok=True)
    with log.open("w", encoding="utf-8") as out:
        out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {job} in {root}\n")
        out.flush()
        proc = spawn(
            [sys.executable, str(Path(__file__).resolve()), "run", job, *args],
            cwd=root,
            env=dict(os.environ, **{KEY_ENV: name}),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    (log_dir / f"{name}.pid").write_text(str(proc.pid), encoding="utf-8")
    print(
        f"{job} runs in the background (PID {proc.pid}); log: {log}. Exit 0 means started, not done: "
        f"{WAIT_HINT[job]} waits and exits with its code."
    )
    return 0


def wait(job: str, log_dir: Path = LOG_DIR, root: Path = ROOT, sleep: Callable[[float], None] = time.sleep) -> int:
    if job not in JOBS:
        raise JobError(f"unknown job {job!r}: one of {', '.join(sorted(JOBS))}")
    name = key(job, root)
    log, result = log_dir / f"{name}.log", log_dir / f"{name}.result"
    while not result.exists() and job_pid(name, log_dir) is not None:
        sleep(5)
    try:
        code = int(json.loads(result.read_text(encoding="utf-8"))["code"])
    except (OSError, ValueError, KeyError, TypeError):
        print(f"no result for {name} in {result}: see {log}")
        return 2
    try:
        print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_TAIL:]))
    except OSError as e:
        print(f"log not read: {e}")
    print(f"{name} ended with exit {code}; log: {log}")
    return code


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    action, job, args = (argv + ["", ""])[0], (argv + ["", ""])[1], argv[2:]
    try:
        if action == "start":
            return start(job, args)
        if action == "run":
            return run(job, args)
        if action == "wait" and not args:
            return wait(job)
    except JobError as e:
        print(f"bgjob.py: {e}", file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
