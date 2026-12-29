"""Lock, session, idle and progress-note rules of the worktree sweep (ship_tidy.py), as the old sweep had them."""

from __future__ import annotations

import contextlib
import csv
import fcntl
import filecmp
import functools
import itertools
import math
import os
import re
import shutil
import stat
import subprocess
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ship_report import doubt

HART_LOCK, WAS = "hart:", "; was: "  # why: make ready's lane lock, whose "was" part is Claude Code's earlier lock
LOCK_IDLE = timedelta(hours=1)  # why: a worktree of a dead session must also be untouched this long
IDLE_SHORT, IDLE_OTHER = timedelta(hours=1), timedelta(hours=6)
SHORT_LIVED = ("agent-", "wf_", "review-")  # why: a subagent's, a workflow's and a lane review's folder
PROGRESS = ".claude/progress"
HELD = ".cache/hart/held-worktrees"  # why: where the sweep moves a merged tree with changes; nothing lists or counts it
MIRRORS = (
    "media",
    "ops/car-cards",
    "ops/hart-ops/.venv",
)  # why: links make wt puts in; the main checkout holds the data
CACHES = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"})
TOOL_OUTPUT = frozenset({".cache", ".claude/logs"})
REGENERABLE_CSV = Path(__file__).parent / "agent" / "regenerable_outputs.csv"
# why: make ready's BODY_FILE, left untracked at the top of a lane's worktree; copied with the progress notes
LEFTOVER = re.compile(r"\?\? (pr-body[^/\"]*\.md)")
# why: the date is the one behind the address, never one from the message
REFLOG = re.compile(
    rb"(?:[0-9a-f]{40} [0-9a-f]{40}|[0-9a-f]{64} [0-9a-f]{64}) "
    rb"[^<>\t\n]*<[^<>\t\n]*> (\d{1,12}) [+-]\d{4}(?:\t[^\n]*)?\n"
)
# why: git's own reflogs in a worktree's git folder, or in a submodule's inside it
GIT_LOG = re.compile(r"(modules/.+/)?logs/(?:HEAD|refs/.+)")
LOCK_PID = re.compile(r"\bpid (\d{1,9})\b")
LOCK_START = re.compile(r"\bstart (\w{3} \w{3} +\d{1,2} \d{2}:\d{2}:\d{2} \d{4})\b")
STAMP = "%a %b %d %H:%M:%S %Y"


def held(path: str | Path) -> bool:
    return Path.home() / HELD in Path(path).parents


class GateShut(OSError):
    """The sweep's gate was not taken: another sweep holds it, or its file cannot be opened."""


@contextlib.contextmanager
def gate(main: Path, dry: bool = False) -> Iterator[None]:
    """One sweep at a time; a killed one frees it. A dry run only looks if it is free."""
    how = os.O_NOFOLLOW | (os.O_RDONLY if dry else os.O_RDWR | os.O_CREAT)
    try:
        fd = os.open(main / ".git/worktree-sweep.lock", how, 0o600)
    except OSError as exc:
        if dry and isinstance(exc, FileNotFoundError):
            yield
            return
        raise GateShut(doubt(f"the sweep's gate cannot be opened: {exc}")) from exc
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise GateShut(doubt(f"another sweep runs: {exc}")) from exc
        if dry:
            fcntl.flock(fd, fcntl.LOCK_UN)
        yield
    finally:
        os.close(fd)


def pid_alive(pid: int) -> bool:
    # why: only a clear "no such process" counts as gone, so an odd answer keeps the worktree
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (OSError, OverflowError, ValueError):
        return True
    return True


def reused(pid: int, recorded: str) -> bool:
    """Whether the process now at `pid` started at another time than the lock records (read as local time or UTC)."""
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
        begun = datetime.strptime(" ".join(out.stdout.split()), STAMP)
        then = datetime.strptime(" ".join(recorded.split()), STAMP)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    begun_utc = begun.astimezone(timezone.utc).replace(tzinfo=None)
    return min(abs((t - then).total_seconds()) for t in (begun, begun_utc)) > 2


def session(text: str) -> tuple[int, bool] | None:
    """(pid, still running) for the session a lock text names, or None when it names none."""
    found = LOCK_PID.search(text)
    if found is None:
        return None
    pid, start = int(found.group(1)), LOCK_START.search(text)
    alive = pid_alive(pid) and not (start and reused(pid, start.group(1)))
    return pid, alive


def touched(gitdir: Path) -> datetime | None:
    """The latest change time of the worktree's own git files (HEAD, index), or None when unreadable."""
    try:
        stamps = [f.stat().st_mtime for f in (gitdir / "HEAD", gitdir / "index") if f.exists()]
    except OSError:
        return None
    return datetime.fromtimestamp(max(stamps), timezone.utc) if stamps else None


def idle_limit(path: Path) -> timedelta:
    return IDLE_SHORT if path.name.startswith(SHORT_LIVED) else IDLE_OTHER


def idle_stamp(path: Path, gitdir: Path) -> str:
    """When the worktree was last touched, as an ISO time, once that is past its idle limit; else an empty string."""
    last = touched(gitdir)
    if last is None or datetime.now(timezone.utc) - last < idle_limit(path):
        return ""
    return last.isoformat()


def owner_part(lock: str) -> str:
    return lock.partition(WAS)[2] if lock.startswith(HART_LOCK) else lock


def lock_check(lock: str, seen: tuple[int, bool] | None, last: datetime | None, now: datetime) -> tuple[str, str]:
    """(why the lock keeps a merged worktree, or an empty string; the rule that released it, or an empty string).

    The lane lock "hart: lane branch ..." does not when its "was" part is missing. That part, or any other lock, does
    unless it names a dead session (`seen`: session() of its owner_part()) and nothing in the worktree changed between
    `last` (touched()) and `now` for LOCK_IDLE."""
    kept = f"locked ({lock[:80]})"
    if seen is None:
        return (kept, "") if owner_part(lock) or not lock.startswith(HART_LOCK) else ("", "")
    pid, alive = seen
    if alive:
        return kept, ""
    if last is None or now - last < LOCK_IDLE:
        return f"{kept}; its session is gone but the worktree changed in the last hour", ""
    return "", f"its session pid {pid} is gone"


def save_progress(path: Path, main: Path, drafts: Iterable[Path]) -> list[Path]:
    """Copy the worktree's .claude/progress/*.md notes and `drafts` to the main checkout's progress folder (a changed
    one of the same name goes beside it as name-<worktree>.md, then -2, -3). OSError when a copy fails: the worktree stays."""
    src_dir, dest_dir, written = path / PROGRESS, main / PROGRESS, []
    for src in [*(sorted(src_dir.glob("*.md")) if src_dir.is_dir() else []), *drafts]:
        dest, beside = dest_dir / src.name, f"{src.stem}-{path.name}"
        for n in itertools.count(2):
            if not dest.exists() or filecmp.cmp(src, dest, shallow=False):
                break
            dest, beside = dest_dir / f"{beside}{src.suffix}", f"{src.stem}-{path.name}-{n}"
        if dest.exists():
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        written.append(dest)
    return written


@functools.cache
def regenerable() -> frozenset[str]:
    # why: gitignored build outputs (ADR-036) that a removal may drop; a bad list raises OSError and keeps the worktree
    try:
        with REGENERABLE_CSV.open(encoding="utf-8", newline="") as f:
            return frozenset(r["path"].strip() for r in csv.DictReader(f) if r["generator"].strip())
    except (KeyError, AttributeError, ValueError, csv.Error) as err:
        raise OSError(f"{REGENERABLE_CSV.name} is malformed: {err}") from err


def read_git(path: Path, *args: str, deadline: float = math.inf) -> str:
    """git's output; OSError when it fails or warns, since a warning means it could not read everything."""
    argv = ["git", "--no-optional-locks", *args]
    limit = max(1.0, min(120.0, deadline - time.monotonic()))
    try:
        done = subprocess.run(argv, cwd=path, capture_output=True, timeout=limit)
        out, err = done.stdout.decode(), done.stderr.decode(errors="replace")  # why: text=True turns \r into \n
    except subprocess.TimeoutExpired as exc:
        doubt(str(exc))
        raise
    except ValueError as exc:
        raise OSError(f"git {args[0]}: {exc}") from exc
    if done.returncode or err.strip():
        raise OSError(f"git {args[0]}: {' '.join(err.split())[:200] or f'exit {done.returncode}'}")
    return out


def git_in(path: Path, *args: str, most: float = 10) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=path, capture_output=True, text=True, timeout=most)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "?"
    return done.stdout.strip() if done.returncode == 0 else "?"


def pin_kept(ask: Callable[..., str], sub: str) -> str:
    """Why a checked-out submodule is not moved to its pin, or an empty string; `ask` runs git in the repository."""
    if (branch := ask("-C", sub, "rev-parse", "--abbrev-ref", "HEAD")) != "HEAD":
        return f"{sub} is on the branch {branch}"
    if ask("-C", sub, "status", "--porcelain", "--untracked-files=no"):
        return f"{sub} has edits"
    if ask("-C", sub, "for-each-ref", "--contains", "HEAD", "--count=1", "refs/remotes"):
        return ""
    # why: git fetches a pin by its id and leaves the remote refs behind; main's first-parent line knows the pin
    pinned = f"--find-object={ask('-C', sub, 'rev-parse', 'HEAD')}"
    was_pin = ask("log", "-1", "--first-parent", "--format=%H", pinned, "refs/remotes/origin/main", "--", sub)
    return "" if was_pin else f"{sub} is at a commit no remote branch holds"


def linked(folder: Path) -> str:
    return f"{folder} has a symbolic link in it" if folder.resolve() != folder else ""


def stray(main: Path, path: Path) -> tuple[str, str]:
    """(action, the sweep's words) for a thing in a worktrees folder that git does not list; no link is followed."""
    if why := linked(path):
        return "kept", f"{why}; look at it"
    try:
        names = os.listdir(path) if path.is_dir() else []
    except OSError as exc:
        return "kept", f"it cannot be read ({exc}); look at it"
    if ".git" not in names:
        return "kept", "not a worktree git knows; look at it, then delete it by hand"
    if linked(path / ".git") or git_in(main, "-C", str(path), "rev-parse", "--git-dir") == "?":
        return "kept", "git cannot read it; look at it"
    return "waiting", "a checkout of another repository; this sweep leaves it alone"


def hidden(path: Path, deadline: float = math.inf) -> list[str]:
    """What git status never shows: a file it was told not to look at."""
    rows = [r for r in read_git(path, "ls-files", "-v", "-z", deadline=deadline).split("\0") if r]
    return [f"{r[2:]} is marked assume-unchanged or skip-worktree" for r in rows if r[0] == "S" or r[0].islower()]


def inner_repository(path: Path, own: set[str], deadline: float) -> str:
    """The first folder under `path` with a .git, or a bare repository, that is not in `own`; no link is followed."""

    def fail(exc: OSError) -> None:
        raise exc

    for folder, dirs, files in os.walk(path, onerror=fail):
        if time.monotonic() > deadline:
            raise TimeoutError("out of time")
        names = {name.lower() for name in (*dirs, *files)}  # why: on the Mac, git takes .GIT for a .git
        inner = ".git" in names and os.path.join(folder, ".git") not in own
        if inner or (names >= {"head", "objects", "refs"} and folder not in own):
            return os.fsencode(os.path.relpath(folder, path)).decode(errors="backslashreplace")
    return ""


def changes(path: Path, deadline: float = math.inf) -> list[str]:
    status = read_git(path, "status", "--porcelain", "--untracked-files=normal", deadline=deadline)
    return status.splitlines() + hidden(path, deadline)


def changed_at(file: str, gitdir: Path) -> float:
    """A file's change time; git gc rewrites every reflog, so one counts by its lines, or when in doubt by its file."""
    info = os.lstat(file)
    inside = Path(file).relative_to(gitdir).as_posix() if gitdir in Path(file).parents else ""
    log = GIT_LOG.fullmatch(inside) if stat.S_ISREG(info.st_mode) else None
    home = gitdir / (log[1] or "") if log else gitdir
    if log and (home / "HEAD").is_file() and (not log[1] or all((home / n).is_dir() for n in ("objects", "refs"))):
        with contextlib.suppress(OSError):
            rows = [REFLOG.fullmatch(line) for line in Path(file).read_bytes().splitlines(keepends=True)]
            if rows and all(rows):
                return max(float(row[1]) for row in rows if row)
    return info.st_mtime


def newest(path: Path, gitdir: Path, deadline: float) -> float:
    """The latest change time of anything in a worktree and of the files in its git folder, whose lock is not counted;
    OSError when a part cannot be read or the time runs out, ValueError when it holds a linked checkout of another
    repository."""
    last, lock = 0.0, os.path.join(gitdir, "locked")

    def fail(exc: OSError) -> None:
        raise exc

    for top, (folder, _, files) in ((top, row) for top in (path, gitdir) for row in os.walk(top, onerror=fail)):
        if time.monotonic() > deadline:
            raise TimeoutError("out of time")
        if ".git" in files and folder != str(path):
            named = Path(folder, ".git").read_text(encoding="utf-8").partition("gitdir:")[2].strip()
            if gitdir not in Path(folder, named).resolve().parents:
                raise ValueError(f"{os.path.relpath(folder, path)} is a checkout of another repository")
        # why: git status makes and drops a lock file, which touches the folders in the git folder
        seen = {os.path.join(folder, name) for name in (files if top == gitdir else (".", *files))} - {lock}
        last = max([last, *(changed_at(file, gitdir) for file in seen)])
    return last


def drafts(path: Path) -> dict[Path, bytes]:
    """The untracked pr-body*.md files left by make ready, with their content."""
    found = [path / m.group(1) for line in changes(path) if (m := LEFTOVER.fullmatch(line))]
    return {file: file.read_bytes() for file in found}


def drop_leftovers(files: dict[Path, bytes]) -> None:
    for file, text in files.items():
        if file.read_bytes() == text:
            file.unlink()


@contextlib.contextmanager
def without_leftovers(path: Path, files: dict[Path, bytes]) -> Iterator[None]:
    """The drafts are gone in the block, and back in the worktree when the block fails to remove it."""
    try:
        drop_leftovers(files)
        yield
    except BaseException:
        for file, text in files.items() if (path / ".git").exists() else ():
            with contextlib.suppress(FileExistsError), file.open("xb") as f:
                f.write(text)
        raise


def unsaved(rel: str, full: str) -> list[str]:
    """The gitignored paths under `rel` that a removal would delete for good (mirror links, caches, tool output and
    saved progress notes are not counted)."""
    if rel in regenerable() and os.path.isfile(full):
        return []
    if rel in MIRRORS:
        return [] if os.path.islink(full) else [rel]
    if rel == PROGRESS and os.path.isdir(full) and not os.path.islink(full):
        return [n for name in sorted(os.listdir(full)) for n in unsaved(f"{rel}/{name}", f"{full}/{name}")]
    note = os.path.dirname(rel) == PROGRESS and rel.endswith(".md") and os.path.isfile(full)
    return [] if note or rel in TOOL_OUTPUT or CACHES.intersection(rel.split("/")) else [rel]


def ignored_why(path: Path) -> str:
    """Why the worktree is kept for gitignored files removal would delete, or an empty string. A failed read keeps it."""
    if not path.is_dir():
        return ""
    try:
        out = read_git(path, "status", "--porcelain", "-z", "--ignored=matching")
        rels = [e[3:].rstrip("/") for e in out.split("\0") if e.startswith("!! ")]
        found = [n for rel in rels for n in unsaved(rel, str(path / rel))]
    except (OSError, subprocess.SubprocessError) as exc:
        return f"its gitignored files could not be read ({type(exc).__name__})"
    if not found:
        return ""
    more = f" and {len(found) - 5} more" if len(found) > 5 else ""
    return f"it has gitignored files that removal would delete: {', '.join(found[:5])}{more}"
