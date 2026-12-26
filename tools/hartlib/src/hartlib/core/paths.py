from __future__ import annotations

import os
import subprocess
from pathlib import Path

from ..root import REPO_ROOT


def _git(root: Path, *args: str) -> str | None:
    """One line of git output from ``root``, or None when git fails or answers with anything but one line."""
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = done.stdout.splitlines()
    return lines[0].strip() if done.returncode == 0 and len(lines) == 1 and lines[0].strip() else None


def main_checkout(root: Path | None = None) -> Path:
    """The main checkout of the repo ``root`` (default: this one) belongs to: the parent of git's common dir, so a
    worktree answers with the checkout it was made from. ``root`` itself where git cannot say (a copied tree, or an
    answer that is not one path). A relative common dir (git before 2.31 has no --path-format, so none is asked for)
    is read against ``root``, where git ran. The shell twin is hart_main_checkout in profile_tables_guard.sh."""
    root = Path(root or REPO_ROOT)
    common = _git(root, "rev-parse", "--git-common-dir")
    if common is None:
        return root
    path = Path(common)
    path = (path if path.is_absolute() else root / path).resolve()
    return path.parent if path.is_dir() else root


def cache_dir(name: str, root: Path | None = None) -> Path:
    """The shared cache folder ``name``: ``HART_CACHE_DIR``/name (spaces trimmed, ~ expanded), else
    hart/name in the main checkout's .cache folder (gitignored), so every worktree shares one warm cache. The shell twin is hart_cache_dir."""
    base = os.environ.get("HART_CACHE_DIR", "").strip()
    return (Path(base).expanduser() if base else main_checkout(root) / ".cache" / "hart") / name


def timings_log(root: Path | None = None) -> Path:
    """The step-timings log, in the main checkout's shared cache; HART_CACHE_DIR does not move it. Shell twin: step_timings_home."""
    return main_checkout(root) / ".cache" / "hart" / "step-timings.tsv"


def land_dir() -> Path:
    """Where make land keeps a PR's .log and .result: ``HART_LAND_LOGS``, else ~/.cache/hart/land."""
    return Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land")


def rel(path: Path | str, root: Path | None = None) -> str:
    """``path`` relative to the checkout (or ``root``) for messages; absolute when outside it."""
    p = Path(path)
    try:
        return str(p.resolve().relative_to((root or REPO_ROOT).resolve()))
    except ValueError:
        return str(p)
