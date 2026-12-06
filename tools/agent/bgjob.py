#!/usr/bin/env python3
"""make ready BG=1, make panels BG=1 and their -wait commands (wiki/projects/process-reset.md, P-L23b)."""

from __future__ import annotations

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

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LOG_DIR = Path(os.environ.get("HART_JOB_LOGS") or Path.home() / ".cache/hart/jobs")
KEY_ENV = "HART_JOB_KEY"  # why: only the background job writes a result file
LOG_TAIL = 200
READY_OPTIONS = {
    "--files",
    "--msg",
    "--msg-file",
    "--title",
    "--body",
    "--body-file",
    "--branch",
    "--topic",
    "--remote",
    "--replace-body",
    "--new-pr",
    "--pr",
    "--escaped",
}
JOBS: dict[str, tuple[list[str], set[str]]] = {
    "ready": (["tools/agent/ready.py"], READY_OPTIONS),
    "panels": (["tools/agent/capacity.py", "heavy", "--", "./tools/schematic/build_panels.sh"], {"--check", "--full"}),
}
WAIT_HINT = {"ready": "make ready-wait", "panels": "make panels-wait"}


class JobError(Exception):
    pass


def key(job: str, root: Path = ROOT) -> str:
    return f"{job}-{root.name}"


def command(job: str, args: list[str]) -> list[str]:
    if job not in JOBS:
        raise JobError(f"unknown job {job!r}: one of {', '.join(sorted(JOBS))}")
    script, allowed = JOBS[job]
    wrong = [a for a in args if a.startswith("-") and a.split("=", 1)[0] not in allowed]
    if wrong:
        raise JobError(f"{job} does not take {' '.join(wrong)}")
    if job == "panels" and any(not a.startswith("-") for a in args):
        raise JobError("panels takes only --check and --full")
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


def run(job: str, args: list[str], log_dir: Path = LOG_DIR, root: Path = ROOT) -> int:
    argv = command(job, args)
    name = os.environ.get(KEY_ENV, "")
    if not name:
        return subprocess.run(argv, cwd=root).returncode
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, on_signal)
    code, proc = 1, None
    try:
        proc = subprocess.Popen(argv, cwd=root)
        code = proc.wait()
    except JobError as e:
        print(f"{job}: {e}", flush=True)
        if proc is not None and proc.poll() is None:
            proc.terminate()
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
        print(f"{name} already runs (PID {pid}); log: {log}. Nothing new was started; {WAIT_HINT[job]} waits for it.")
        return 0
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
