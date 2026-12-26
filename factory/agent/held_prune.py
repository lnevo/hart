#!/usr/bin/env hart-python
"""Deletes a worktree the sweep moved to ship_tidy.HELD once it is KEEP_DAYS old by the date in its folder's name."""

from __future__ import annotations

import argparse
import os
import re
import shutil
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
from ship_base import ShipError  # noqa: E402

GONE = "deleted-git-record"  # why: git's record of the tree, moved here by one rename; the next run then finishes
BAD = (OSError, ValueError, subprocess.SubprocessError, ShipError)


def moved_at(name: str) -> datetime:
    stamp = re.fullmatch(r".+-(\d{8}-\d{6})", name, re.ASCII)
    if stamp is None:
        raise ValueError("its name does not end in a date")
    return datetime.strptime(stamp[1], "%Y%m%d-%H%M%S").replace(tzinfo=UTC)


def record(main: Path, spot: Path) -> tuple[ship_tidy.Tree, Path]:
    work, note = spot / "tree", spot / ship_tidy.NOTE
    if why := ship_locks.linked(work) or ship_locks.linked(note):
        raise ShipError(why)
    if set(os.listdir(spot)) != {work.name, note.name} or not note.is_file():
        raise ShipError(f"it does not hold just {note.name} and {work.name}")
    tree = next((t for t in ship_tidy.registered(main) if t.path == work), None)
    if tree is None:
        raise ShipError("git does not list it")
    gitdir = ship_tidy.git_dir(tree)
    named = (gitdir / "gitdir").read_bytes().rstrip(b"\n") == os.fsencode(work / ".git")
    if not named or not ship_tidy.owns(work, gitdir) or gitdir.parent != main.resolve() / ".git/worktrees":
        raise ShipError("its .git file and git's record do not name each other")
    if not (ship_tidy.lock_now(tree) or "").startswith(ship_tidy.HELD_LOCK):
        raise ShipError("its lock is not the sweep's own")
    return tree, gitdir


def delete(main: Path, spot: Path, dry: bool) -> None:
    with ship_locks.gate(main, dry):
        if why := ship_tidy.bad_place(spot):
            raise ShipError(why)
        inside = os.listdir(spot)
        if inside and GONE not in inside:
            tree, gitdir = record(main, spot)
            if why := ship_tidy.why_kept(main, tree._replace(hold=spot.name), Path.cwd().resolve()):
                raise ShipError(why)
            if record(main, spot) != (tree, gitdir):
                raise ShipError("it changed after the check")
            if not dry:
                os.rename(gitdir, spot / GONE)
        if not dry:
            finish(spot)


def finish(spot: Path) -> None:
    if (spot / "tree").exists():
        shutil.rmtree(spot / "tree")
    (spot / ship_tidy.NOTE).unlink(missing_ok=True)
    if (spot / GONE).exists():  # why: last, since it tells the next run that this deletion has begun
        shutil.rmtree(spot / GONE)
    spot.rmdir()


def prune(main: Path, now: datetime, dry: bool) -> tuple[bool, list[str]]:
    root, ok, lines = Path.home() / ship_tidy.HELD, True, []
    for name in sorted(ship_tidy.entries(root)):
        try:
            if now - (when := moved_at(name)) < timedelta(days=KEEP_DAYS):
                continue
            delete(main, root / name, dry)
            lines.append(
                f"{'would delete' if dry else 'deleted'} held worktree {name}, moved {when:%Y-%m-%d %H:%M} UTC"
            )
        except BAD as exc:
            begun = os.path.lexists(root / name / GONE)
            ok = ok and not begun
            what = "partly deleted, the next run goes on:" if begun else "kept"
            lines.append(f"{what} held worktree {name}: {(str(exc).splitlines() or [type(exc).__name__])[0]}")
    return ok, lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="name what would go, change nothing")
    ok, lines = prune(main_checkout(Path.cwd()), datetime.now(UTC), ap.parse_args(argv).dry_run)
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
