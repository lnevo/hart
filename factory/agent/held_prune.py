#!/usr/bin/env hart-python
"""Deletes a worktree in ship_tidy.HELD at KEEP_DAYS by its folder's date, and a clean scratch_tree.py leftover at a day."""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

hartlib.root.use("factory", "factory/repo", "factory/agent")
import ship_locks  # noqa: E402
import ship_tidy  # noqa: E402
from age_prune import KEEP_DAYS  # noqa: E402
from scratch_tree import PREFIXES  # noqa: E402
from ship_base import ShipError, say  # noqa: E402

STAMP = re.compile(r"(.+)-(\d{8}-\d{6})", re.ASCII)
BAD = (OSError, ValueError, subprocess.SubprocessError, ShipError)


class Stuck(Exception):
    pass


def moved_at(name: str) -> datetime:
    stamp = STAMP.fullmatch(name)
    if stamp is None:
        raise ValueError("its name does not end in a date")
    return datetime.strptime(stamp[2], "%Y%m%d-%H%M%S").replace(tzinfo=UTC)


def record(main: Path, spot: Path) -> tuple[ship_tidy.Tree, Path, str | None]:
    """The held tree, git's folder for it and its lock, as hold() left them; an error says what is not."""
    work, note = spot / "tree", spot / ship_tidy.NOTE
    if why := ship_tidy.bad_place(spot) or ship_locks.linked(work):
        raise ShipError(why)
    if set(os.listdir(spot)) != {work.name, note.name}:
        raise ShipError(f"it does not hold just {note.name} and {work.name}")
    trees = [t for t in ship_tidy.registered(main) if t.path == work]
    if len(trees) != 1:
        raise ShipError(f"git has {len(trees)} records of it")
    gitdir = ship_tidy.git_dir(trees[0])
    for file in (note, work / ".git", gitdir / "gitdir", gitdir / "locked"):
        if not stat.S_ISREG(file.lstat().st_mode):
            raise ShipError(f"{file} is not a plain file")
    named = (gitdir / "gitdir").read_bytes().rstrip(b"\n") == os.fsencode(work / ".git")
    if not named or not ship_tidy.owns(work, gitdir) or gitdir.parent != main.resolve() / ".git/worktrees":
        raise ShipError("its .git file and git's record do not name each other")
    return trees[0], gitdir, ship_tidy.lock_now(trees[0])


def inside(tree: ship_tidy.Tree, gitdir: Path) -> str:
    repos = ship_tidy.stored_repos(gitdir / "modules")
    for dot in (tree.path / rel / ".git" for rel in ship_tidy.gitlinks(tree.path)):
        if dot.is_dir():
            repos.add(dot)
        elif dot.is_file() and f"/.git/worktrees/{gitdir.name}/modules/" not in dot.read_text(encoding="utf-8"):
            return f"{dot.parent} is a checkout of another repository"
    for repo in repos:
        if found := (ship_tidy.STOPPED | {"worktrees", "modules"}).intersection(os.listdir(repo)):
            return f"its submodule's repository {repo} has {min(found)}"
    return ship_tidy.inner_repository(tree)


def look(main: Path, spot: Path) -> tuple[ship_tidy.Tree, Path]:
    try:
        tree, gitdir, lock = found = record(main, spot)
    except BAD as exc:
        raise Stuck(exc) from exc
    if lock != f"{ship_tidy.HELD_LOCK} was {main / '.claude/worktrees' / STAMP.sub(r'\1', spot.name)}":
        raise ShipError(f"locked ({(lock or '')[:80]})")
    held = tree._replace(hold=spot.name)
    why = ship_tidy.why_kept(main, held, Path.cwd().resolve()) or ship_tidy.process_in(gitdir, mine="HEAD")
    if why := why or inside(held, gitdir):
        raise ShipError(why)
    if why := "it changed after the check" if record(main, spot) != found else ship_tidy.late_why(held, lock):
        raise ShipError(why)
    return tree, gitdir


def delete(main: Path, spot: Path, tree: ship_tidy.Tree, gitdir: Path) -> None:
    pointer = spot / "removing"  # why: git's record keeps the name until the files are gone, and no .git file names it
    try:
        os.rename(tree.path / ".git", pointer)
        shutil.rmtree(tree.path)
        ship_tidy.worktree_git(main, tree, "remove", "--force", "--force", str(tree.path))
        if os.path.lexists(gitdir):
            raise ShipError(f"git left its record {gitdir}")
        (spot / ship_tidy.NOTE).unlink()
        pointer.unlink()
        spot.rmdir()
    except BAD as exc:
        raise Stuck(f"its deletion stopped: {exc}") from exc


def prune(main: Path, now: datetime, dry: bool) -> bool:
    root, ok = Path.home() / ship_tidy.HELD, True
    for name in sorted(ship_tidy.entries(root)):
        try:
            if now - (when := moved_at(name)) < timedelta(days=KEEP_DAYS):
                continue
            with ship_locks.gate(main, dry):
                found = look(main, root / name)
                if not dry:
                    delete(main, root / name, *found)
            say(f"{'would delete' if dry else 'deleted'} held worktree {name}, moved {when:%Y-%m-%d %H:%M} UTC")
        except (*BAD, Stuck) as exc:
            stuck = isinstance(exc, Stuck)
            ok = ok and not stuck
            why = ship_tidy.cause(exc) or type(exc).__name__
            say(f"{'a person must look at' if stuck else 'kept'} held worktree {name}: {why}")
    return ok


def temp_folders() -> set[Path]:
    mac = os.confstr(65537) if sys.platform == "darwin" else None  # why: its user temp folder; cron sets no TMPDIR
    return {Path(p).resolve() for p in (tempfile.gettempdir(), mac) if p}


def why_scratch_stays(main: Path, tree: ship_tidy.Tree, gitdir: Path) -> str:
    if tree.branch or ship_tidy.lock_now(tree) is not None or not ship_tidy.owns(tree.path, gitdir):
        return "it has a branch or a lock, or its .git file does not name git's record"
    if why := ship_tidy.stopped_in(tree) or ship_tidy.content_why(tree, late=True):
        return why
    if ship_tidy.entries(tree.path / ship_locks.PROGRESS):
        return "it has progress notes"
    ancestor = ["git", "merge-base", "--is-ancestor", tree.head, "origin/main"]
    if code := subprocess.run(ancestor, cwd=main, capture_output=True, timeout=60).returncode:
        return f"{'commit' if code == 1 else 'cannot tell if commit'} {tree.head[:12]} is not on origin/main"
    if why := ship_tidy.process_in(tree.path) or ship_tidy.process_in(gitdir, mine="HEAD"):
        return why
    return "" if tree in ship_tidy.registered(main) else "it changed after the check"


def prune_scratch(main: Path, now: datetime, dry: bool) -> None:
    roots, ours = temp_folders(), re.compile(rf"({'|'.join(PREFIXES)})[a-z0-9_]{{8}}")
    for tree in ship_tidy.registered(main)[1:]:
        spot = tree.path.parent
        if spot.parent not in roots or not ours.fullmatch(spot.name) or tree.path.name != "tree":
            continue
        try:
            gitdir = ship_tidy.git_dir(tree)
            made = max(spot.stat().st_mtime, (gitdir / "HEAD").stat().st_mtime)
            if now.timestamp() - made <= ship_tidy.HOLD_AFTER:
                continue
            with ship_locks.gate(main, dry):
                if why := why_scratch_stays(main, tree, gitdir):
                    raise ShipError(why)
                if not dry:
                    ship_tidy.worktree_git(main, tree, "remove", str(tree.path))
                    with contextlib.suppress(OSError):
                        spot.rmdir()
            say(f"{'would delete' if dry else 'deleted'} leftover worktree {tree.path}")
        except BAD as exc:
            say(f"kept leftover worktree {tree.path}: {ship_tidy.cause(exc)}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="name what would go, change nothing")
    dry, top, now = ap.parse_args(argv).dry_run, main_checkout(Path.cwd()), datetime.now(UTC)
    prune_scratch(top, now, dry)
    return 0 if prune(top, now, dry) else 1


if __name__ == "__main__":
    sys.exit(main())
