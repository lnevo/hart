from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from ship_report import doubt

sys.path.append(str(Path(__file__).resolve().parent / "agent"))  # why: worktree_mirrors, for ship.py and ship_tests.py

PY = sys.executable
MAKE_VARS = frozenset("MAKEFLAGS MFLAGS MAKELEVEL MAKEOVERRIDES PR TITLE BODY_FILE FILES MSG MSG_FILE TOPIC".split())


class ShipError(Exception):
    pass


def cause(exc: Exception) -> str:
    return " ".join(str(exc).splitlines()[1:]) or str(exc)


def say(text: str) -> None:
    print(text, flush=True)


def run(repo: Path, *argv: str, env: dict[str, str] | None = None, timeout: float | None = 900) -> str:
    return run_raw(repo, *argv, env=env, timeout=timeout).strip()


def clean_env(**extra: str) -> dict[str, str]:
    # why: make puts its command-line values in the environment; check.sh and CI do not have them
    return {**{k: v for k, v in os.environ.items() if k not in MAKE_VARS}, **extra}


def run_raw(repo: Path, *argv: str, env: dict[str, str] | None = None, timeout: float | None = 900) -> str:
    env = env or clean_env()
    try:
        done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ShipError(doubt(f"{' '.join(argv[:3])} did not finish: {exc}")) from exc
    if done.returncode != 0:
        raise ShipError(
            f"{' '.join(argv[:3])} failed ({done.returncode}):\n{(done.stdout + done.stderr).strip()[-4000:]}"
        )
    return done.stdout


def events_run(kind: str, text: str, fields: dict[str, object]) -> subprocess.CompletedProcess[str]:
    argv = [PY, str(Path(__file__).resolve().parent / "agent/events.py"), kind, text]
    return subprocess.run([*argv, *(f"{k}={v}" for k, v in fields.items())], capture_output=True, text=True, timeout=60)


def git(repo: Path, *args: str) -> str:
    return run(repo, "git", *args, timeout=120)


def paths(repo: Path, *args: str) -> list[str]:
    # why: unstripped; git status -z starts with a space for an unstaged change, and strip() would eat it
    # why: -z goes right after the subcommand; after a "--" git would read it as a pathspec
    return [p for p in run_raw(repo, "git", args[0], "-z", *args[1:], timeout=120).split("\0") if p]


def gh(repo: Path, *args: str, check: bool = True, timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    try:
        done = subprocess.run(["gh", *args], cwd=repo, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:  # why: a sweep must not hang on one slow GitHub call
        done = subprocess.CompletedProcess(["gh", *args], 124, "", f"gh timed out after {timeout} s")
    if check and done.returncode != 0:
        raise ShipError(f"gh {' '.join(args[:2])} failed:\n{done.stdout}{done.stderr}")
    return done
