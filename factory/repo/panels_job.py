#!/usr/bin/env hart-python
"""make panels BG=1 and make panels-wait: a plain background run (wiki/projects/process-reset.md, P-L23b)."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import FrameType
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = Path(os.environ.get("HART_JOB_LOGS") or Path.home() / ".cache/hart/jobs")
KEY_ENV = "HART_JOB_KEY"  # why: only the background run writes a result file; the name is the one bgjob.py used
LOG_TAIL = 200
STOP_GRACE_SECONDS = 30
EXIT_ALREADY_RUNS = 3
SCRIPT = ["factory/agent/capacity.py", "heavy", "--", "./jmri/build/schematic/build_panels.sh"]
WAIT_HINT = "make panels-wait"


class JobError(Exception):
    pass


def key(root: Path = ROOT) -> str:
    return f"panels-{root.name}"


def command(args: list[str]) -> list[str]:
    for arg in args:
        if arg != "--check":
            raise JobError(
                f"panels does not take {arg}" if arg.startswith("-") else f"panels takes only options, not {arg!r}"
            )
    # why: --check writes nothing back, so the Windows box may run it
    script = [SCRIPT[0], "heavy", "--remote-ok", *SCRIPT[2:]] if args else SCRIPT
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


def run(args: list[str], log_dir: Path = LOG_DIR, root: Path = ROOT) -> int:
    argv = command(args)
    name = os.environ.get(KEY_ENV, "")
    if not name:
        return subprocess.run(argv, cwd=root).returncode
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, on_signal)
    code, proc = 1, None
    try:
        # why: its own process group, so a stop reaches the build's whole tree
        proc = subprocess.Popen(argv, cwd=root, start_new_session=True)
        code = proc.wait()
    except JobError as e:
        print(f"panels: {e}", flush=True)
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
    args: list[str], log_dir: Path = LOG_DIR, root: Path = ROOT, spawn: Callable[..., Any] = subprocess.Popen
) -> int:
    command(args)
    name = key(root)
    log, result = log_dir / f"{name}.log", log_dir / f"{name}.result"
    pid = job_pid(name, log_dir)
    if pid is not None and not result.exists():
        print(
            f"{name} already runs (PID {pid}); log: {log}. Nothing new was started (exit {EXIT_ALREADY_RUNS}); "
            f"{WAIT_HINT} waits for it, then run this again."
        )
        return EXIT_ALREADY_RUNS
    log_dir.mkdir(parents=True, exist_ok=True)
    result.unlink(missing_ok=True)
    with log.open("w", encoding="utf-8") as out:
        out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} panels in {root}\n")
        out.flush()
        proc = spawn(
            [sys.executable, str(Path(__file__).resolve()), "run", *args],
            cwd=root,
            env=dict(os.environ, **{KEY_ENV: name}),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    (log_dir / f"{name}.pid").write_text(str(proc.pid), encoding="utf-8")
    print(
        f"panels runs in the background (PID {proc.pid}); log: {log}. Exit 0 means started, not done: "
        f"{WAIT_HINT} waits and exits with its code."
    )
    return 0


def wait(log_dir: Path = LOG_DIR, root: Path = ROOT, sleep: Callable[[float], None] = time.sleep) -> int:
    name = key(root)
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
    action, args = (argv or [""])[0], argv[1:]
    try:
        if action == "start":
            return start(args)
        if action == "run":
            return run(args)
        if action == "wait" and not args:
            return wait()
    except JobError as e:
        print(f"panels_job.py: {e}", file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
