from __future__ import annotations

import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn


class GitCommandError(RuntimeError):
    pass


def main_checkout(here: Path | None = None) -> Path:
    # why: an agent worktree sits at <main checkout>/.claude/worktrees/<folder>, so its path names the main checkout
    if here is None:
        import hartlib.root  # why: only this default needs hartlib; the status build's code archive runs git() without it

        here = hartlib.root.REPO_ROOT
    parts = here.parts
    cut = next((i for i in range(len(parts) - 1) if parts[i : i + 2] == (".claude", "worktrees")), len(parts))
    return Path(*parts[:cut])


@dataclass(frozen=True)
class GitFailure:
    # why: `done` when git exited non-zero, `cause` when it hung or could not start; a caller's `say` reads it
    args: tuple[str, ...]
    cwd: str | Path
    done: subprocess.CompletedProcess[Any] | None = None
    cause: BaseException | None = None

    @property
    def command(self) -> str:
        return f"git {' '.join(self.args)}"

    @property
    def code(self) -> int | None:
        return None if self.done is None else self.done.returncode

    @property
    def stdout(self) -> str:
        return _text(None if self.done is None else self.done.stdout)

    @property
    def stderr(self) -> str:
        return _text(None if self.done is None else self.done.stderr)


def _text(out: str | bytes | None) -> str:
    return out.decode(errors="replace") if isinstance(out, bytes) else out or ""


def said(f: GitFailure) -> str | BaseException:
    # why: a text decode error passes through as subprocess.run raised it
    if isinstance(f.cause, subprocess.TimeoutExpired):
        return f"{f.command} took over {f.cause.timeout:g} s in {f.cwd}"
    if isinstance(f.cause, UnicodeDecodeError):
        return f.cause
    if f.cause is not None:
        return f"{f.command} could not run in {f.cwd}: {f.cause}"
    return f"{f.command} failed in {f.cwd}: {f.stderr.strip() or f'exit {f.code}'}"


def raised(f: GitFailure) -> BaseException:
    # why: for a caller that catches what subprocess.run(check=True) raised: the cause, or CalledProcessError on an exit
    if f.done is None:
        return f.cause or RuntimeError(f.command)
    argv = ["git", "-C", str(f.cwd), *f.args]
    return subprocess.CalledProcessError(f.done.returncode, argv, f.done.stdout, f.done.stderr)


Say = Callable[[GitFailure], "str | BaseException"]


def git(
    *args: str,
    cwd: str | Path,
    error: type[Exception] = GitCommandError,
    strip: bool = True,
    say: Say = said,
    check: bool = True,
    **run: Any,
) -> Any:
    # why: `say` keeps a module's own failure text or exception; check=False reads a non-zero exit as None
    try:
        done = git_proc(*args, cwd=cwd, **run)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as err:
        _raise(say(GitFailure(args, cwd, cause=err)), error, err)
    if done.returncode != 0:
        if not check:
            return None
        _raise(say(GitFailure(args, cwd, done=done)), error, None)
    if run.get("binary"):
        return done.stdout
    return done.stdout.strip() if strip else done.stdout


def _raise(what: str | BaseException, error: type[Exception], cause: BaseException | None) -> NoReturn:
    # why: `say` may hand back the cause itself (raised unchanged) or the caller's own exception
    if what is cause:
        raise what
    err = what if isinstance(what, BaseException) else error(what)
    if cause is None:
        raise err  # why: `from None` would hide the exception being handled when git ran
    raise err from cause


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
    env: Mapping[str, str] | Callable[[], Mapping[str, str]] | None = None,
    binary: bool = False,
) -> subprocess.CompletedProcess[Any]:
    # why: the exit code is the caller's; OSError and subprocess.TimeoutExpired pass through
    if callable(env):
        env = env()  # why: a bound helper reads os.environ at each call, not when it was bound
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        input=data,
        capture_output=True,
        text=not binary,
        timeout=timeout,
        env=None if env is None else dict(env),
        check=False,
    )
