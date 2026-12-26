"""What housekeeping deletes once it is KEEP_DAYS old: lane W4d of wiki/projects/rerail.md."""

from __future__ import annotations

import contextlib
import functools
import json
import math
import os
import re
import shutil
import stat
import subprocess
import time
from collections.abc import Callable, Iterator
from fnmatch import fnmatch
from pathlib import Path

from session_registry import running_sessions
from worktree_list import GitCommandError, worktrees

KEEP_DAYS = 30
PROGRESS = ".claude/progress"
ARCHIVE = f"{PROGRESS}/archive"
FEED = "build-times/last-feed.json"  # why: build_times_last.LAST holds the lands of every pair older than it
NOTES = (".md", ".log", ".txt", ".json")  # why: any other file in a dated folder may be saved work
SESSION_FILE = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\.json")
BAD = (OSError, OverflowError, ValueError, RecursionError)  # why: one bad time or file must not stop the other prunes
Items = Iterator[tuple[str, Callable[[], bool]]]
Groups = Callable[[list[str]], list[tuple[str, ...]]]


class LeftAlone(Exception):
    pass


def checked(base: Path, rel: str) -> Path:
    folder = base / rel
    if not os.path.lexists(folder):
        raise LeftAlone(f"no {rel} folder")
    if folder.resolve() != base.resolve() / rel or not folder.is_dir():
        raise LeftAlone(f"{rel} is a link, lies elsewhere or is no folder")
    return folder


def newest(folder: Path) -> float:
    def stop(err: OSError) -> None:
        raise err

    try:
        found = [folder.lstat().st_mtime]
        for top, dirs, names in os.walk(folder, onerror=stop):
            links = [name for name in dirs if os.path.islink(os.path.join(top, name))]
            if any(not name.lower().endswith(NOTES) for name in names + links):
                return math.inf
            found += [os.lstat(os.path.join(top, name)).st_mtime for name in dirs + names]
    except OSError:
        return math.inf  # why: a part that cannot be read keeps the folder
    return max(found)


def job_newest(folder: Path) -> float:
    def stop(err: OSError) -> None:
        raise err

    try:
        latest = part_time(str(folder), True)
        for top, dirs, names in os.walk(folder, onerror=stop):
            if any(name.lower() == ".git" for name in dirs + names):
                return math.inf  # why: a repository holds work that may exist nowhere else
            parts = [(name, True) for name in dirs] + [(name, False) for name in names]
            latest = max([latest, *(part_time(os.path.join(top, name), is_dir) for name, is_dir in parts)])
    except OSError:
        return math.inf  # why: a part that cannot be read keeps the folder
    return latest


def part_time(path: str, is_dir: bool) -> float:
    found = os.lstat(path)
    readable = os.access(path, os.R_OK | os.X_OK if is_dir else os.R_OK)
    return found.st_mtime if readable and not stat.S_ISLNK(found.st_mode) else math.inf


def drop_folder(path: Path, cutoff: float) -> bool:
    if path.is_symlink() or newest(path) >= cutoff:
        return False
    shutil.rmtree(path)
    return True


def day_folders(main: Path, cutoff: float) -> Items:
    last = time.strftime("%Y-%m-%d", time.localtime(cutoff))
    for path in sorted(checked(main, ARCHIVE).iterdir()):
        dated = re.fullmatch(r"\d{4}-\d\d-\d\d", path.name) and path.name < last
        if dated and path.is_dir() and not path.is_symlink() and newest(path) < cutoff:
            yield f"{ARCHIVE}/{path.name}", functools.partial(drop_folder, path, cutoff)


def in_use(main: Path) -> Callable[[Path], bool]:
    # why: a live session or worktree name in the note's name, or its note of that name, is use; no listing: all stay
    try:
        others = worktrees(main)[1:]
        running = running_sessions(strict=True)
    except (GitCommandError, OSError, subprocess.SubprocessError, ValueError) as err:
        raise LeftAlone(f"cannot list the worktrees: {err}") from err
    if running is None:
        raise LeftAlone("cannot tell which sessions run")
    names = {
        *running,
        *(Path(tree.path).name for tree in others),
        *(str(tree.branch).rsplit("/")[-1] for tree in others),
    } - {""}
    return lambda note: (
        any(holds(note.name, name) for name in names)
        or any((Path(tree.path) / PROGRESS / note.name).exists() for tree in others)
    )


def holds(text: str, name: str) -> bool:
    text, name = text.casefold(), name.casefold()
    if len(name) >= 4:
        return name in text
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text) is not None


def move_note(note: Path, day: Path, cutoff: float) -> bool:
    if note.is_symlink() or not note.is_file() or note.lstat().st_mtime >= cutoff:
        return False
    day.mkdir(parents=True, exist_ok=True)
    if day.is_symlink() or day.parent.is_symlink():
        raise OSError(f"{day.name} is a link")
    for tail in ("", *(f"-{n}" for n in range(1, 100))):
        kept = day / f"{note.stem}{tail}{note.suffix}"
        if not os.path.lexists(kept):
            os.rename(note, kept)
            return True
    raise OSError(f"no free name for {note.name} in {day.name}")


def move_unused(main: Path, note: Path, day: Path, cutoff: float) -> bool:
    return not in_use(main)(note) and move_note(note, day, cutoff)


def loose_notes(main: Path, cutoff: float) -> Items:
    folder = checked(main, PROGRESS)
    used = in_use(main)
    day = folder / "archive" / time.strftime("%Y-%m-%d", time.localtime(cutoff + KEEP_DAYS * 86400))
    for note in sorted(folder.iterdir()):
        if note.is_file() and not note.is_symlink() and note.lstat().st_mtime < cutoff and not used(note):
            yield f"{PROGRESS}/{note.name}", functools.partial(move_unused, main, note, day, cutoff)


def codex_jobs(cache: Path, cutoff: float) -> Items:
    for job in sorted(checked(cache, "codex-jobs").iterdir()):
        if job.is_dir() and not job.is_symlink() and job.name.lower() != ".git" and job_newest(job) < cutoff:
            yield f"codex-jobs/{job.name}", functools.partial(drop_job, cache, job, cutoff)


def drop_job(cache: Path, job: Path, cutoff: float) -> bool:
    fd = os.open(checked(cache, "codex-jobs"), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if job.is_symlink() or job_newest(job) >= cutoff:
            return False
        shutil.rmtree(job.name, dir_fd=fd)
        return True
    finally:
        os.close(fd)


def changed(name: str, folder: int) -> float:
    try:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except FileNotFoundError:
        return 0.0
    except OSError:
        return math.inf  # why: a link, or a file this user cannot read, is never old
    try:
        found = os.fstat(handle)
    finally:
        os.close(handle)
    return found.st_mtime if stat.S_ISREG(found.st_mode) else math.inf


def drop_files(group: tuple[str, ...], folder: int, cutoff: float) -> bool:
    gone = False
    for name in group:
        if any(changed(each, folder) >= cutoff for each in group):  # why: make land takes no lock and may write now
            break
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name, dir_fd=folder)
            gone = True
    return gone


def files(base: Path, rel: str, groups: Groups, cutoff: float) -> Items:
    folder = os.open(checked(base, rel), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for group in groups(sorted(os.listdir(folder))):
            if all(changed(name, folder) < cutoff for name in group):
                yield f"{rel}/{' '.join(group)}", functools.partial(drop_files, group, folder, cutoff)
    finally:
        os.close(folder)


def pairs(names: list[str]) -> list[tuple[str, ...]]:
    # why: the result goes first: a retry of make land drops it anyway, and the second look then keeps its fresh log
    numbers = [name[: -len(".result")] for name in names if re.fullmatch(r"\d+\.result", name)]
    return [(f"{n}.result", f"{n}.log") for n in numbers if f"{n}.log" in names]


def named(pattern: str, names: list[str]) -> list[tuple[str, ...]]:
    return [(name,) for name in names if fnmatch(name, pattern)]


def sessions(names: list[str]) -> list[tuple[str, ...]]:
    # why: plan-usage.json and claude-weekly.json lie beside them; only a name that is a session id may go
    return [(name,) for name in names if SESSION_FILE.fullmatch(name)]


def refuse_constant(name: str) -> None:
    raise ValueError(f"{name} is no number in the feed")


def timed(point: object) -> bool:
    # why: a point is [time, seconds, ...] (build_times_feed.py): the timing is its second item
    secs = point[1] if isinstance(point, list) and len(point) > 1 else None
    return (
        isinstance(secs, int | float) and not isinstance(secs, bool) and (isinstance(secs, int) or math.isfinite(secs))
    )


def has_series(feed: Path) -> bool:
    try:
        data = json.loads(feed.read_text(encoding="utf-8"), parse_constant=refuse_constant)
    except (OSError, ValueError, RecursionError):
        return False
    series = data.get("series") if isinstance(data, dict) else None
    return isinstance(series, list) and any(
        isinstance(s, dict) and isinstance(s.get("points"), list) and any(map(timed, s["points"])) for s in series
    )


def land_pairs(cache: Path, cutoff: float) -> Items:
    feed = cache / FEED
    if not feed.is_file() or feed.stat().st_mtime < cutoff or not has_series(feed):
        raise LeftAlone(f"no build-times feed built in the last {KEEP_DAYS} days holds their times")
    yield from files(cache, "land", pairs, cutoff)


def prune(main: Path, cache: Path, now: float, dry_run: bool) -> tuple[bool, list[str]]:
    cutoff = now - KEEP_DAYS * 86400
    jobs = (
        ("old progress notes", day_folders(main, cutoff)),
        ("old land logs", land_pairs(cache, cutoff)),
        ("old reconcile logs", files(cache, "housekeeping", functools.partial(named, "reconcile-land-*.log"), cutoff)),
        ("old orient logs", files(cache, "logs", functools.partial(named, "orient-agent-*.log"), cutoff)),
        ("old context readings", files(cache, "statusline", sessions, cutoff)),
        ("old context trends", files(cache, "context-monitor", sessions, cutoff)),
        ("old loose notes", loose_notes(main, cutoff), "move"),
        ("old codex jobs", codex_jobs(cache, cutoff)),
    )
    results = [run_job(name, items, dry_run, *verb) for name, items, *verb in jobs]
    return all(ok for ok, _ in results), [line for _, lines in results for line in lines]


def run_job(name: str, items: Items, dry_run: bool, verb: str = "delete") -> tuple[bool, list[str]]:
    ok, count, lines = True, 0, list[str]()
    try:
        for label, delete in items:
            if dry_run:
                lines.append(f"would {verb} {label}")
            try:
                count += dry_run or delete()
            except BAD as err:
                ok = False
                lines.append(f"{name}: kept {label}: {err}")
    except LeftAlone as why:
        after = f" after {count}" if count and not dry_run else ""
        return ok, [*lines, f"{name}: left alone{after}: {why}"]
    except BAD as err:
        return False, [*lines, f"{name}: stopped: {err}"]
    done = f"would {verb}" if dry_run else f"{verb}d"
    return ok, [*lines, f"{name}: {done} {count} over {KEEP_DAYS} days old"]
