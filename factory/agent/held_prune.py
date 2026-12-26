#!/usr/bin/env hart-python
"""Deletes a worktree the sweep moved to ship_tidy.HELD once it is KEEP_DAYS old by the date in its folder's name."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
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


def record(main: Path, spot: Path) -> tuple[ship_tidy.Tree, Path]:
    """The held tree and git's folder for it, whole as hold() left them; an error says what is not."""
    work, note, was = spot / "tree", spot / ship_tidy.NOTE, STAMP.sub(r"\1", spot.name)
    if why := ship_locks.linked(work):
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
    if ship_tidy.lock_now(trees[0]) != f"{ship_tidy.HELD_LOCK} was {main / '.claude/worktrees' / was}":
        raise ShipError("its lock is not the sweep's own")
    return trees[0], gitdir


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


def look(main: Path, spot: Path) -> ship_tidy.Tree | None:
    """The tree that may go, or None when no tree is left; Stuck when it is neither whole nor gone."""
    try:
        if why := ship_tidy.bad_place(spot):
            raise ShipError(why)
        listed = any(t.path == spot / "tree" for t in ship_tidy.registered(main))
        if not listed and set(os.listdir(spot)) <= {ship_tidy.NOTE}:
            return None
        tree, gitdir = found = record(main, spot)
    except BAD as exc:
        raise Stuck(exc) from exc
    held = tree._replace(hold=spot.name)
    why = ship_tidy.why_kept(main, held, Path.cwd().resolve()) or ship_tidy.process_in(gitdir, mine="HEAD")
    if why := why or inside(held, gitdir):
        raise ShipError(why)
    if record(main, spot) != found:
        raise ShipError("it changed after the check")
    if why := ship_tidy.late_why(held, tree.lock):
        raise ShipError(why)
    return tree


def delete(main: Path, spot: Path, tree: ship_tidy.Tree | None) -> None:
    try:
        if tree:  # why: git drops its record even when a file stays, so .git goes last
            for entry in [e for e in os.scandir(tree.path) if e.name != ".git"]:
                shutil.rmtree(entry.path) if entry.is_dir(follow_symlinks=False) else os.unlink(entry.path)
            ship_tidy.worktree_git(main, tree, "remove", "--force", "--force", str(tree.path))
        (spot / ship_tidy.NOTE).unlink(missing_ok=True)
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
                tree = look(main, root / name)
                if not dry:
                    delete(main, root / name, tree)
            what = f"{'would delete' if dry else 'deleted'} {'' if tree else 'what was left of '}"
            say(f"{what}held worktree {name}, moved {when:%Y-%m-%d %H:%M} UTC")
        except (*BAD, Stuck) as exc:
            stuck = isinstance(exc, Stuck)
            ok = ok and not stuck
            why = ship_tidy.cause(exc) or type(exc).__name__
            say(f"{'a person must look at' if stuck else 'kept'} held worktree {name}: {why}")
    return ok


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="name what would go, change nothing")
    return 0 if prune(main_checkout(Path.cwd()), datetime.now(UTC), ap.parse_args(argv).dry_run) else 1


if __name__ == "__main__":
    sys.exit(main())
