#!/usr/bin/env python3
"""Gitignored data, its size and newest file, and the newest local backup of it, read-only (ADR-035)."""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import paths  # noqa: E402

STAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True)
class Backup:
    label: str
    folder: Path | None = None
    pattern: str = "*"
    stamp: Path | None = None


@dataclass(frozen=True)
class DataSet:
    name: str
    folder: Path
    backups: tuple[Backup, ...]


@dataclass(frozen=True)
class Tree:
    size: int
    files: int
    newest: dt.datetime | None


def scan(folder: Path, pattern: str = "*") -> Tree:
    size = files = 0
    newest = 0.0
    if folder.is_dir():
        for top, dirs, names in os.walk(folder):
            dirs[:] = [d for d in dirs if not Path(top, d).is_symlink()]
            for name in names:
                if pattern != "*" and not Path(name).match(pattern):
                    continue
                try:
                    st = Path(top, name).lstat()
                except OSError:
                    continue
                size += st.st_size
                files += 1
                newest = max(newest, st.st_mtime)
    return Tree(size, files, dt.datetime.fromtimestamp(newest) if files else None)


def read_stamp(path: Path) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(path.read_text(encoding="utf-8").strip(), STAMP_FORMAT)
    except (OSError, ValueError):
        return None


def backup_date(backup: Backup) -> dt.datetime | None:
    if backup.stamp is not None:
        return read_stamp(backup.stamp)
    return scan(backup.folder, backup.pattern).newest if backup.folder is not None else None


def data_sets(main: Path, backup_root: Path, sts_root: Path) -> list[DataSet]:
    win = Backup("Windows weekly push", stamp=backup_root / "win-last-ok")
    pi_copy = sts_root / "pi"
    return [
        DataSet("media", main / "media", (win,)),
        DataSet("car-cards", main / "ops/car-cards", (win,)),
        DataSet("wiring-bench", main / "docs/wiring/bench", (win,)),
        DataSet(
            "sts-pi (live STS)",
            pi_copy,
            (
                Backup("Pi database dump", pi_copy / "db", "sts_db3_*.sql.gz"),
                Backup("Pi web-app backups", pi_copy / "backups"),
                Backup("Windows weekly push", stamp=backup_root / "win-last-ok"),
            ),
        ),
        DataSet("sts-mac database", sts_root / "database", (Backup("Mac web-app backups", sts_root / "backups"),)),
    ]


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    raise AssertionError("unreachable")


def when(stamp: dt.datetime | None) -> str:
    return stamp.strftime("%Y-%m-%d %H:%M") if stamp else "none"


def report(sets: list[DataSet]) -> list[str]:
    lines = []
    for item in sets:
        tree = scan(item.folder)
        if not item.folder.is_dir():
            lines.append(f"{item.name}: MISSING ({item.folder})")
            continue
        lines.append(f"{item.name}: {human_size(tree.size)} in {tree.files} files, newest {when(tree.newest)}")
        dated = [(b, backup_date(b)) for b in item.backups]
        for backup, date in dated:
            lines.append(f"  {backup.label}: {when(date)}")
        newest = max((d for _, d in dated if d), default=None)
        if newest is None:
            lines.append("  NO BACKUP")
        elif tree.newest and tree.newest > newest:
            lines.append(f"  CHANGED SINCE the newest backup ({when(newest)})")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.parse_args(argv)
    main_dir = paths.main_checkout()
    backup_root = Path(os.environ.get("HART_BACKUP_DIR") or Path.home() / "Backups/hart").expanduser()
    sts_root = Path(os.environ.get("STS_DATA_ROOT") or main_dir / "external/sts-docker-data").expanduser()
    print("\n".join(report(data_sets(main_dir, backup_root, sts_root))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
