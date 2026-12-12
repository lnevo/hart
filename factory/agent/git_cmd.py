from __future__ import annotations

import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import hartlib.root


class GitCommandError(RuntimeError):
    pass


def main_checkout(here: Path = hartlib.root.REPO_ROOT) -> Path:
    # why: an agent worktree sits at <main checkout>/.claude/worktrees/<folder>, so its path names the main checkout
    parts = here.parts
    cut = next((i for i in range(len(parts) - 1) if parts[i : i + 2] == (".claude", "worktrees")), len(parts))
    return Path(*parts[:cut])


def git(*args: str, cwd: str | Path, error: type[Exception] = GitCommandError, strip: bool = True, **run: Any) -> Any:
    # why: a caller that expects a failure (an unset ref, an offline fetch) catches its `error`
    command = f"git {' '.join(args)}"
    try:
        done = git_proc(*args, cwd=cwd, **run)
    except subprocess.TimeoutExpired as err:
        raise error(f"{command} took over {err.timeout:g} s in {cwd}") from err
    except OSError as err:
        raise error(f"{command} could not run in {cwd}: {err}") from err
    if done.returncode != 0:
        detail = done.stderr if isinstance(done.stderr, str) else done.stderr.decode(errors="replace")
        raise error(f"{command} failed in {cwd}: {detail.strip() or f'exit {done.returncode}'}")
    if run.get("binary"):
        return done.stdout
    return done.stdout.strip() if strip else done.stdout


def git_try(*args: str, cwd: str | Path, **run: Any) -> subprocess.CompletedProcess[Any] | None:
    # why: for a caller that reads a git that hangs or cannot start as no answer
    try:
        return git_proc(*args, cwd=cwd, **run)
    except (OSError, subprocess.SubprocessError):
        return None


def git_proc(
    *args: str,
    cwd: str | Path,
    timeout: float | None = 60,
    data: str | bytes | None = None,
    env: Mapping[str, str] | None = None,
    binary: bool = False,
) -> subprocess.CompletedProcess[Any]:
    # why: the exit code is the caller's; OSError and subprocess.TimeoutExpired pass through
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        input=data,
        capture_output=True,
        text=not binary,
        timeout=timeout,
        env=None if env is None else dict(env),
        check=False,
    )
