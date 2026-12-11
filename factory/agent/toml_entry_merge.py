#!/usr/bin/env hart-python
"""Merge driver by TOML [[table]] entry (wiki/projects/platform-modularity-retro.md, PMR-L2); see its map node."""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path

HEADER = re.compile(r"\[\[[A-Za-z0-9_.-]+\]\]\s*(#.*)?$")
KEY_LINE = re.compile(r'(id|from|to|label) = ".*"\s*$')
KEYS = (("id",), ("from", "to"), ("label",))  # why: the first of these an entry has is its key ([[link]], [[preset]])
TIMEOUT = 60
CONFLICT = object()

Entries = list[tuple[str, str]]


def split(text: str) -> tuple[str, Entries] | None:
    head: list[str] = []
    blocks: list[list[str]] = []
    for line in text.splitlines(keepends=True):
        if HEADER.match(line):
            blocks.append([line])
        elif blocks:
            blocks[-1].append(line)
        else:
            head.append(line)
    entries: Entries = []
    for block in blocks:
        found = [(m.group(1), line.strip()) for line in block[1:] if (m := KEY_LINE.match(line))]
        kinds = next((kinds for kinds in KEYS if any(kind in kinds for kind, _ in found)), ())
        keys = [line for kind, line in found if kind in kinds]
        if not keys:
            return None
        # why: the blank lines after an entry are the file's separator, not the entry; joined() puts them back
        entries.append(("|".join([block[0].split("#")[0].strip(), *keys]), "".join(block).rstrip("\n") + "\n"))
    if len({key for key, _ in entries}) != len(entries):
        return None
    return "".join(head), entries


def pick(base: str | None, ours: str | None, theirs: str | None) -> object:
    if ours == theirs:
        return ours
    if ours == base:
        return theirs
    if theirs == base:
        return ours
    return CONFLICT


def order(ours: Entries, theirs: Entries) -> list[str]:
    placed = [key for key, _ in ours]
    have = set(placed)
    ours_only = have - {key for key, _ in theirs}
    for i, (key, _) in enumerate(theirs):
        if key in have:
            continue
        before = next((k for k, _ in reversed(theirs[:i]) if k in have), None)
        at = placed.index(before) + 1 if before is not None else 0
        while at < len(placed) and placed[at] in ours_only:  # why: ours' own additions there stay first
            at += 1
        placed.insert(at, key)
        have.add(key)
    return placed


def joined(head: str, texts: list[str]) -> str:
    return head + "\n".join(texts)


def merge_entries(base: str, ours: str, theirs: str) -> str | None:
    sides = [split(base), split(ours), split(theirs)]
    if any(side is None for side in sides):
        return None
    (b_head, b), (o_head, o), (t_head, t) = (side for side in sides if side is not None)
    shared = {key for key, _ in o} & {key for key, _ in t}
    # why: order() keeps ours' order, so a move made on one side alone would be lost; domains.toml order matters
    if [k for k, _ in o if k in shared] != [k for k, _ in t if k in shared]:
        return None
    head = pick(b_head, o_head, t_head)
    if not isinstance(head, str):
        return None
    texts = dict(b), dict(o), dict(t)
    chosen: dict[str, str] = {}
    for key in set(texts[0]) | set(texts[1]) | set(texts[2]):
        answer = pick(*(side.get(key) for side in texts))
        if answer is CONFLICT:
            return None
        if isinstance(answer, str):
            chosen[key] = answer
    result = joined(head, [chosen[key] for key in order(o, t) if key in chosen])
    try:
        tomllib.loads(result)
    except tomllib.TOMLDecodeError:
        return None
    return result


def line_merge(ours: Path, base: Path, theirs: Path, size: str, name: str) -> subprocess.CompletedProcess[bytes]:
    labels = [f"ours:{name}", f"base:{name}", f"theirs:{name}"]
    args = ["git", "merge-file", "-p", f"--marker-size={size}"]
    for label in labels:
        args += ["-L", label]
    return subprocess.run([*args, str(ours), str(base), str(theirs)], capture_output=True, timeout=TIMEOUT)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 3:
        print("usage: toml_entry_merge.py BASE OURS THEIRS [MARKER_SIZE] [PATH]", file=sys.stderr)
        return 2
    base, ours, theirs = (Path(a) for a in args[:3])
    size = args[3] if len(args) > 3 else "7"
    name = args[4] if len(args) > 4 else ours.name
    try:
        line = line_merge(ours, base, theirs, size, name)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"toml_entry_merge: git merge-file did not run ({err}); {name} left as ours, conflicted", file=sys.stderr)
        return 1
    if line.returncode == 0:
        ours.write_bytes(line.stdout)
        return 0
    if not 0 < line.returncode < 128:
        print(
            f"toml_entry_merge: git merge-file failed on {name}: {line.stderr.decode(errors='replace')}",
            file=sys.stderr,
        )
        return 1
    try:
        merged = merge_entries(*(p.read_text(encoding="utf-8") for p in (base, ours, theirs)))
    except (OSError, UnicodeDecodeError):
        merged = None
    if merged is None:
        ours.write_bytes(line.stdout)
        return 1
    ours.write_text(merged, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
