"""Lock, session, idle and progress-note rules of the worktree sweep (ship_tidy.py), as the old sweep had them."""

from __future__ import annotations

import csv
import filecmp
import functools
import hashlib
import itertools
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

HART_LOCK, WAS = "hart:", "; was: "  # why: make ready's lane lock, whose "was" part is Claude Code's earlier lock
LOCK_IDLE = timedelta(hours=1)  # why: a worktree of a dead session must also be untouched this long
IDLE_SHORT, IDLE_OTHER = timedelta(hours=1), timedelta(hours=6)
SHORT_LIVED = ("agent-", "wf_", "review-")  # why: a subagent's, a workflow's and a lane review's folder
PROGRESS = ".claude/progress"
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
LOCK_PID = re.compile(r"\bpid (\d{1,9})\b")
LOCK_START = re.compile(r"\bstart (\w{3} \w{3} +\d{1,2} \d{2}:\d{2}:\d{2} \d{4})\b")
STAMP = "%a %b %d %H:%M:%S %Y"
SAVE_IDLE = 3600  # why: a session may still write in a worktree whose branch merged long ago
SAVE_CAP = 5 * 1024 * 1024
# why: a patch that git apply reads, whatever the user's git config says
PATCH = ("-r", "-p", "--binary", "--full-index", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color")
PREFIXES = ("--src-prefix=a/", "--dst-prefix=b/")
WHO = {f"GIT_{who}_{key}": "worktree-sweep" for who in ("AUTHOR", "COMMITTER") for key in ("NAME", "EMAIL")}


class Saved(NamedTuple):
    state: tuple[str, str]
    where: str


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


def lock_check(lock: str, last: datetime | None) -> tuple[str, str]:
    """(why the lock keeps a merged worktree, or an empty string; the rule that released it, or an empty string).

    The lane lock "hart: lane branch ..." keeps it only when its "was" part names a session that runs. Any other
    lock keeps it unless it names a dead session and nothing in the worktree changed since `last` (touched()) for LOCK_IDLE."""
    hart = lock.startswith(HART_LOCK)
    seen = session(lock.partition(WAS)[2] if hart else lock)
    kept = f"locked ({lock[:80]})"
    if seen is None:
        return ("", "") if hart else (kept, "")
    pid, alive = seen
    if alive:
        return kept, ""
    if not hart and (last is None or datetime.now(timezone.utc) - last < LOCK_IDLE):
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


def read_git(path: Path, *args: str, env: dict[str, str] | None = None, deadline: float = math.inf) -> str:
    """git's output; OSError when it fails or warns, since a warning means it could not read everything."""
    argv = ["git", "--no-optional-locks", *args]
    limit = 120.0 if deadline == math.inf else max(0.0, min(120.0, deadline - time.monotonic()))
    try:
        done = subprocess.run(argv, cwd=path, capture_output=True, text=True, timeout=limit, env=env)
    except ValueError as exc:
        raise OSError(f"git {args[0]}: {exc}") from exc
    if done.returncode or done.stderr.strip():
        raise OSError(f"git {args[0]}: {' '.join(done.stderr.split())[:200] or f'exit {done.returncode}'}")
    return done.stdout


def changes(path: Path) -> list[str]:
    return read_git(path, "status", "--porcelain", "--untracked-files=normal").splitlines()


def drafts(path: Path) -> dict[Path, bytes]:
    """The untracked pr-body*.md files left by make ready, with their content."""
    found = [path / m.group(1) for line in changes(path) if (m := LEFTOVER.fullmatch(line))]
    return {file: file.read_bytes() for file in found}


def drop_leftovers(files: dict[Path, bytes]) -> None:
    for file, text in files.items():
        if file.read_bytes() == text:
            file.unlink()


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


def fits(file: Path, name: str) -> None:
    """OSError when a changed file is too large to save or changed in the last hour; a deleted one passes."""
    try:
        stat = file.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return
    if stat.st_size > SAVE_CAP and not file.is_dir():
        raise OSError(f"{name} is over {SAVE_CAP // 2**20} MB")
    if time.time() - stat.st_mtime < SAVE_IDLE:
        raise OSError(f"{name} changed in the last hour")


def tree_state(path: Path, deadline: float = math.inf) -> tuple[str, str]:
    """(the tree staged in the index, the tree of every file as it is now), stored as git objects; the worktree's own
    index is not touched. OSError when git would leave something out."""
    git = functools.partial(read_git, path, deadline=deadline)
    for row in filter(None, git("ls-files", "-v", "-z").split("\0")):
        if row[0] != "H":
            how = "unmerged" if row[0] == "M" else "marked assume-unchanged or skip-worktree"
            raise OSError(f"{row[2:]} is {how}")

    def fail(exc: OSError) -> None:
        raise exc

    others = ("ls-files", "-z", "--others", "--exclude-standard")
    for name in (n for n in git(*others, "--directory").split("\0") if n.endswith("/")):
        for folder, dirs, files in os.walk(path / name, onerror=fail):
            if ".git" in [*dirs, *files]:
                raise OSError(f"{os.path.relpath(folder, path)}/ holds a repository")
    for name in filter(None, git(*others, "--modified").split("\0")):
        fits(path / name, name)
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy2(Path(git("rev-parse", "--absolute-git-dir").rstrip("\n")) / "index", f"{tmp}/index")
        env = {**os.environ, "GIT_INDEX_FILE": f"{tmp}/index"}
        staged = git("write-tree", env=env).strip()
        git("add", "-A", env=env)
        return staged, git("write-tree", env=env).strip()


def check_held(path: Path, git: Callable[..., str], base: str, trees: tuple[str, str]) -> None:
    """OSError unless the last tree holds each changed file byte for byte, and a patch can hold both trees."""
    for tree in trees:
        out = git("diff-tree", "-r", "-z", "--raw", "--no-abbrev", "--no-renames", base, tree).split("\0")
        for meta, name in zip(out[::2], out[1::2]):
            old, mode, _, blob, kind = meta.split()
            if "160000" in (old[1:], mode):
                raise OSError(f"{name} is a submodule change")
            if kind == "D":
                continue
            if int(git("cat-file", "-s", blob)) > SAVE_CAP:
                raise OSError(f"{name} is over {SAVE_CAP // 2**20} MB")
            if tree == trees[-1]:
                file = path / name
                fits(file, name)
                data = os.fsencode(os.readlink(file)) if file.is_symlink() else file.read_bytes()
                if hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest() != blob:
                    raise OSError(f"git does not store {name} as it is on disk")


def save_patch(git: Callable[..., str], patch: Path, base: str, tree: str) -> None:
    """Write the patch from `base` to `tree`, never over a file that exists, and check that it gives `tree`."""
    patch.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=patch.parent) as tmp:
        if not patch.exists():
            git("diff-tree", *PATCH, *PREFIXES, f"--output={tmp}/patch", base, tree)
            os.link(f"{tmp}/patch", patch)
        env = {**os.environ, "GIT_INDEX_FILE": f"{tmp}/index"}
        git("read-tree", base, env=env)
        git("apply", "--cached", "--whitespace=nowarn", str(patch), env=env)
        if git("write-tree", env=env).strip() != tree:
            raise OSError(f"{patch} does not hold the changes")


def save_work(path: Path, main: Path, branch: str, merged: str, deadline: float) -> Saved:
    """Save a worktree's staged, changed and untracked files as a commit under refs/rescue/ and as patches in the main
    checkout's progress archive. The names come from the content, so a repeated save finds its own. OSError or
    SubprocessError when any part fails."""
    git = functools.partial(read_git, path, deadline=deadline)
    fits(path, "its folder")
    state = staged, work = tree_state(path, deadline)
    base, base_tree = git("rev-parse", "HEAD", "HEAD^{tree}").split()
    apart = staged not in (work, base_tree)
    check_held(path, git, base, state)
    env = {**os.environ, **WHO, "GIT_AUTHOR_DATE": merged, "GIT_COMMITTER_DATE": merged}
    index = git("commit-tree", staged, "-p", base, "-m", f"rescue {branch}: staged", env=env).strip() if apart else ""
    parents = ("-p", base, *(("-p", index) if index else ()))
    commit = git("commit-tree", work, *parents, "-m", f"rescue {branch}: merged {merged}", env=env).strip()
    ref = f"refs/rescue/{branch}-{commit[:12]}"
    find = ("for-each-ref", "--format=%(objectname)", ref)
    if not git(*find).strip():
        git("update-ref", ref, commit, "")
    if git(*find).strip() != commit:
        raise OSError(f"{ref} does not hold the changes")
    stem = main / PROGRESS / "archive" / f"rescue-{path.name}-{commit[:12]}"
    patches = {Path(f"{stem}.patch"): work} if work != base_tree else {}
    patches |= {Path(f"{stem}-staged.patch"): staged} if apart else {}
    for patch, tree in patches.items():
        save_patch(git, patch, base, tree)
    return Saved(state, " and ".join([ref, *map(str, patches)]))
