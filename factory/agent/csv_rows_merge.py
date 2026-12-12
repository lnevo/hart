#!/usr/bin/env hart-python
"""Merge driver by CSV row (wiki/projects/clean-merges.md, CM-3); see its map node."""

from __future__ import annotations

import csv
import io
import subprocess
import sys
from pathlib import Path

TIMEOUT = 60
KEY_FIELDS = 3  # why: boundaries_baseline.csv's key is from, to and kind; its reason may differ per side


def rows(text: str) -> tuple[str, dict[str, list[str]]] | None:
    lines = text.splitlines()
    if not lines:
        return None
    body: dict[str, list[str]] = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        if line.count('"') % 2:
            return None  # why: a quoted field across lines; csv.reader on one of its lines returns a partial row
        parsed = next(csv.reader(io.StringIO(line)), None)
        if not parsed:
            return None
        body[line] = parsed
    return lines[0], body


def merge_rows(base: str, ours: str, theirs: str) -> str | None:
    sides = [rows(base), rows(ours), rows(theirs)]
    if any(side is None for side in sides):
        return None
    (b_head, b), (o_head, o), (t_head, t) = (side for side in sides if side is not None)
    if o_head != t_head:
        return None
    gone = (b.keys() - o.keys()) | (b.keys() - t.keys())
    kept = {line: fields for line, fields in {**o, **t}.items() if line not in gone}
    keys = [tuple(fields[:KEY_FIELDS]) for fields in kept.values()]
    if len(set(keys)) != len(keys):
        return None
    ordered = sorted(kept, key=lambda line: kept[line])
    return "\n".join([o_head, *ordered]) + "\n"


def line_merge(ours: Path, base: Path, theirs: Path, size: str, name: str) -> subprocess.CompletedProcess[bytes]:
    args = ["git", "merge-file", "-p", f"--marker-size={size}"]
    for label in (f"ours:{name}", f"base:{name}", f"theirs:{name}"):
        args += ["-L", label]
    return subprocess.run([*args, str(ours), str(base), str(theirs)], capture_output=True, timeout=TIMEOUT)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 3:
        print("usage: csv_rows_merge.py BASE OURS THEIRS [MARKER_SIZE] [PATH]", file=sys.stderr)
        return 2
    base, ours, theirs = (Path(a) for a in args[:3])
    size = args[3] if len(args) > 3 else "7"
    name = args[4] if len(args) > 4 else ours.name
    try:
        merged = merge_rows(*(p.read_text(encoding="utf-8") for p in (base, ours, theirs)))
    except (OSError, UnicodeDecodeError):
        merged = None
    if merged is not None:
        ours.write_text(merged, encoding="utf-8")
        return 0
    try:
        line = line_merge(ours, base, theirs, size, name)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"csv_rows_merge: git merge-file did not run ({err}); {name} left as ours, conflicted", file=sys.stderr)
        return 1
    if 0 <= line.returncode < 128:
        ours.write_bytes(line.stdout)
    return 0 if line.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
