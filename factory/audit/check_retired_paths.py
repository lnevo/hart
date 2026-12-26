#!/usr/bin/env hart-python
"""Fails when a tracked file names a path in factory/audit/retired_paths.csv: archive/history/wiki/projects/platform-modularity.md W7."""

from __future__ import annotations

import csv
import os
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.files import GitError, tracked_files  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LIST = "factory/audit/retired_paths.csv"
HISTORY = ("wiki/decisions/", "wiki/projects/", "archive/", ".git-blame-ignore-revs")
SCAN_GLOBS = ("**/*",)  # why: a retired path may sit in any file; factory/pipeline/checks.toml declares the same
KEEP_DAYS = 60  # why: a row whose last word is an older date is no longer checked and may be deleted
EDGE = r"[\w.-]"  # why: a character that would make the hit part of a longer name


def load(root: Path, today: date | None = None) -> dict[str, str]:
    path = root / LIST
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            rows = list(reader)
            header = list(reader.fieldnames or [])
    except OSError as err:
        raise ValueError(f"{LIST} cannot be read: {err}") from err
    if header[:2] != ["old", "new"]:
        raise ValueError(f"{LIST}: the header must start old,new (got {header})")
    found: dict[str, str] = {}
    aged: set[str] = set()
    oldest = (today or date.today()) - timedelta(days=KEEP_DAYS)
    for n, row in enumerate(rows, start=2):
        old, new = (row.get("old") or "").strip(), (row.get("new") or "").strip()
        if not old or not new or old in found:
            raise ValueError(f"{LIST} line {n}: old and new must both be set and old given once ({old!r})")
        found[old] = new
        dated = re.search(r"(?:^|\s)(\d{4}-\d\d-\d\d)$", (row.get("retired") or "").strip())
        if dated and date.fromisoformat(dated[1]) < oldest:
            aged.add(old)
    return {old: new for old, new in found.items() if old not in aged}


def pattern(olds: list[str]) -> re.Pattern[str]:
    alts = "|".join(re.escape(p) for p in sorted(olds, key=len, reverse=True))
    return re.compile(rf"(?<!{EDGE})(?:{alts})(?!\w|[-.]\w)")


def _grep(root: Path, olds: list[str]) -> list[tuple[str, int, str]]:
    cmd = ["git", "-C", str(root), "grep", "-I", "-n", "-z", "--no-color", "-F"]
    for old in olds:
        cmd += ["-e", old]
    cmd += ["--", ".", f":(exclude){LIST}", *(f":(exclude){h}" for h in HISTORY)]
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as err:
        raise GitError(f"git grep could not run in {root}: {err}") from err
    if done.returncode not in (0, 1):  # why: git grep exits 1 when nothing matches
        detail = done.stderr.decode("utf-8", "replace").strip() or f"exit {done.returncode}"
        raise GitError(f"git grep failed in {root}: {detail}")
    hits = []
    for line in filter(None, os.fsdecode(done.stdout).split("\n")):
        name, num, text = line.split("\0", 2)
        hits.append((name, int(num), text))
    return hits


def problems(root: Path, today: date | None = None) -> list[str]:
    retired = load(root, today)
    if not retired:
        return []
    olds = list(retired)
    again = [p for p in tracked_files(root, *olds) if (root / p).exists()]  # why: a delete not yet committed
    found = [f"{p} is tracked again; it is on the retired list" for p in again]
    rx = pattern(olds)
    for name, num, text in _grep(root, olds):
        for hit in dict.fromkeys(m.group(0) for m in rx.finditer(text)):
            found.append(f"{name}:{num}: names {hit} (now {retired[hit]})")
    return found


def main(root: Path = ROOT) -> int:
    try:
        found = problems(root)
    except (GitError, ValueError) as err:
        print(f"FAIL {err}")
        return 1
    for line in found:
        print(f"FAIL {line}")
    if found:
        print(f"Use the new path, or add the file to HISTORY in {Path(__file__).name} when it is a record of the past.")
        return 1
    print("OK: no tracked file names a retired path")
    return 0


if __name__ == "__main__":
    sys.exit(main())
