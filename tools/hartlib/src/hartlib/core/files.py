"""File helpers several tools wrote for themselves: a read kept while the file is unchanged, an atomic write and the
checkout's tracked files.

files.read_bytes(path)                       # opened once, and again only after the file changed
files.write_atomic(path, text_or_bytes)     # readers see the old file or the new one, never half
files.tracked_files(root, ":(glob)**/*.py")  # git ls-files; GitError when git cannot list them
"""

from __future__ import annotations

import io
import os
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from .errors import HartlibError

SUBMODULE_MODE = "160000"


class GitError(HartlibError, RuntimeError):
    """git could not run or failed; the message says where and why."""


Stamp = tuple[int, int, int, int, int]
_KEPT: dict[str, tuple[Stamp, bytes]] = {}
# why: a file system clock can tick only every few ms, so a write just after a read may leave the stamp as it was
SETTLED_NS = 1_000_000_000


def read_bytes(path: Path | str) -> bytes:
    """The file's bytes, kept for the next call while its inode, size and times stay as they were (the change time
    moves on every write, even one that sets the modification time back). The same object is returned, so a parser
    cached on the bytes costs nothing to call again."""
    key, st = os.path.abspath(path), os.stat(path)
    stamp = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    kept = _KEPT.get(key)
    if kept is not None and kept[0] == stamp:
        return kept[1]
    data = Path(path).read_bytes()
    if time.time_ns() - st.st_ctime_ns > SETTLED_NS:
        _KEPT[key] = (stamp, data)
    return data


def open_text(path: Path | str) -> io.StringIO:
    """The UTF-8 text of read_bytes as an open file, its line ends as written (csv wants them so)."""
    return io.StringIO(read_bytes(path).decode("utf-8"), newline="")


def write_atomic(target: Path | str, data: bytes | str, encoding: str = "utf-8", follow_links: bool = True) -> None:
    """Replace a file through a temporary file in its folder and os.replace, so a reader or a stopped run sees the
    old file or the new one, never a cut-off one. Text is written in `encoding`. The new file keeps the old one's
    mode (0644 for a new file). The folder must exist.

    follow_links=True (Tables.save): a symlink stays a symlink (its target is written), and a hard-linked file is
    rewritten in place so every link sees the new bytes; that in-place write is not atomic. follow_links=False:
    the path itself is replaced, and any other link keeps the old file."""
    if isinstance(data, str):
        data = data.encode(encoding)
    target = Path(os.path.realpath(target)) if follow_links else Path(os.path.abspath(target))
    try:
        hard_linked = follow_links and target.stat().st_nlink > 1
    except OSError:
        hard_linked = False
    if hard_linked:
        with open(target, "r+b") as handle:
            handle.write(data)
            handle.truncate()
        return
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        try:
            os.chmod(tmp, target.stat().st_mode & 0o7777)
        except OSError:
            os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def git_stdout(
    root: Path | str, *args: str, label: str = "", codes: tuple[int, ...] = (0,), timeout: float = 60
) -> bytes:
    label = label or f"git {args[0]}"
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as err:
        raise GitError(f"{label} could not run in {root}: {err}") from err
    if done.returncode not in codes:
        detail = done.stderr.decode("utf-8", "replace").strip() or f"exit {done.returncode}"
        raise GitError(f"{label} failed in {root}: {detail}")
    return done.stdout


def tracked_files(root: Path | str, *pathspecs: str, submodules: bool = True, timeout: float = 60) -> list[str]:
    """The paths git tracks in the checkout at `root`, in git's order, relative to it (git ls-files -z, limited
    to `pathspecs` when given). submodules=False leaves out submodule entries (their contents are never listed).
    No fallback to walking the folder, which would also find untracked and ignored files: GitError when git cannot
    run, fails or times out."""
    staged = () if submodules else ("-s",)
    listed = git_stdout(root, "ls-files", "-z", *staged, "--", *pathspecs, timeout=timeout)
    entries = [e for e in os.fsdecode(listed).split("\0") if e]  # any byte in a name survives
    if submodules:
        return entries
    out = []
    for entry in entries:
        meta, path = entry.split("\t", 1)
        if meta.split()[0] != SUBMODULE_MODE:
            out.append(path)
    return out


BUILD_TIME_ENV = "SOURCE_DATE_EPOCH"  # why: seconds since 1970 UTC; set, two builds of one tree write the same bytes


def build_time() -> datetime:
    fixed = os.environ.get(BUILD_TIME_ENV, "").strip()
    if not fixed:
        return datetime.now(UTC)
    return datetime.fromtimestamp(int(fixed), UTC)
