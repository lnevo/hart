#!/usr/bin/env hart-python
"""Rename normalisation for the golden check: Lane G0d of wiki/projects/repo-trim.md (D1213-81b2)."""

from __future__ import annotations

import html
import posixpath
import re
import urllib.parse
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

EXPLAINED = "renames explain:"  # why: the note prefix the golden check counts and lists


def rename_rows(text: str) -> list[tuple[str, str]]:
    # why: git diff --name-status -z: a status field, then one path, or two for a rename or copy row
    fields = text.split("\0")
    if fields and fields[-1] == "":
        fields.pop()
    rows, i = [], 0
    while i < len(fields):
        status = fields[i]
        width = 3 if status[:1] in ("R", "C") else 2
        if not status or i + width > len(fields) or not all(fields[i + 1 : i + width]):
            raise ValueError(f"cannot read the row at field {i}: {fields[i : i + width]!r}")
        if status[0] == "R":
            rows.append((fields[i + 1], fields[i + 2]))
        i += width
    return rows


def _under(files: Iterable[str], folder: str) -> list[str]:
    return [f for f in files if f.startswith(f"{folder}/")]


def folder_moves(rows: Iterable[tuple[str, str]], base: Iterable[str], head: Iterable[str]) -> dict[str, str]:
    # why: a folder maps only when every base file under it was renamed to the same place and the head has none left
    moved = dict(rows)
    base, head = sorted(set(base)), set(head)
    found: dict[str, set[str]] = {}
    for old, new in moved.items():
        od, nd = posixpath.dirname(old), posixpath.dirname(new)
        while od and nd and od != nd:
            found.setdefault(od, set()).add(nd)
            if posixpath.basename(od) != posixpath.basename(nd):
                break
            od, nd = posixpath.dirname(od), posixpath.dirname(nd)
    folders = {}
    for od, targets in found.items():
        if len(targets) != 1:
            continue
        nd = next(iter(targets))
        inside = _under(base, od)
        if inside and all(moved.get(f) == nd + f[len(od) :] for f in inside) and not _under(head, od):
            folders[od] = nd
    return folders


def shadowed(olds: Iterable[str], base: Iterable[str], moved: Iterable[str]) -> set[str]:
    # why: an unmoved path ending in a moved one (docs/README.md when README.md moved) maps to itself, kept whole
    olds, moved = set(olds), tuple(moved)
    out: set[str] = set()
    for f in base:
        if f in olds or any(f.startswith(f"{m}/") for m in moved):
            continue
        parts = f.split("/")
        for k in range(2, len(parts) + 1):
            name = "/".join(parts[:k])
            if name not in olds and any("/".join(parts[j:k]) in olds for j in range(1, k)):
                out.add(name)
    return out


# why: how outputs write a repo path: plain, JSON with escaped slashes, URL path, URL query value, HTML text
FORMS: tuple[Callable[[str], str], ...] = (
    lambda p: p,
    lambda p: p.replace("/", "\\/"),
    lambda p: urllib.parse.quote(p, safe="/"),
    lambda p: urllib.parse.quote(p, safe=""),
    lambda p: html.escape(p, quote=True),
)


class Renames:
    def __init__(
        self, files: Mapping[str, str] | None = None, folders: Mapping[str, str] | None = None, keep: Iterable[str] = ()
    ) -> None:
        self.files, self.folders = dict(files or {}), dict(folders or {})
        table: dict[str, str] = {}
        # why: a folder or file under a moved folder maps the same way through that folder, so it is left out
        inside = {p for p in [*self.folders, *self.files] if any(p.startswith(f"{f}/") for f in self.folders)}
        for old, new in [*self.folders.items(), *self.files.items(), *((k, k) for k in keep)]:
            if old in inside:
                continue
            for form in FORMS:
                table.setdefault(form(old), form(new))
        self.table = table
        olds = sorted(table, key=lambda s: (-len(s), s))  # why: longest first, so a/b/c is never read as a/b
        # why: a path starts after a slash, a quote or a space, never inside a longer name, and ends before one
        self.pattern = re.compile(rf"(?<![\w.\-])(?:{'|'.join(map(re.escape, olds))})(?![\w\-]|\.\w)") if olds else None

    @classmethod
    def from_git(cls, diff: str, base: Iterable[str], head: Iterable[str]) -> Renames:
        rows, base = rename_rows(diff), tuple(base)
        files, folders = dict(rows), folder_moves(rows, base, head)
        return cls(files, folders, shadowed([*files, *folders], base, folders))

    def __bool__(self) -> bool:
        return bool(self.files or self.folders)

    def map_text(self, text: str) -> str:
        return self.pattern.sub(lambda m: self.table[m.group(0)], text) if self.pattern else text

    def pairs(self, a: Iterable[str], b: Iterable[str]) -> dict[str, str]:
        # why: a base output gone from the head, whose path the renames map to a head output new in the head
        a, b = set(a), set(b)
        return {p: q for p in sorted(a - b) if (q := self.map_text(p)) != p and q in b and q not in a}

    def explains(self, old: Path, new: Path) -> bool:
        try:
            a, b = old.read_bytes(), new.read_bytes()
            if b"\0" in a or b"\0" in b:
                return False  # why: binary; only text is rewritten
            return self.map_text(a.decode("utf-8")) == b.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return False

    def recheck(self, pair: Any, kind: str, same: bool, note: str) -> tuple[bool, str]:
        # why: pair is a snapshot_outputs.Pair; only the bytes kind is text, the other kinds keep their verdict
        # why: compare appends " <head path> (<kind>)" to each note, so a note ends with "in" or "to"
        moved = pair.pa != pair.path
        if not same and kind == "bytes" and (both := pair.both()) is not None and self.explains(*both):
            return True, f"{EXPLAINED} the same text after the renames" + (
                f", moved from {pair.pa} to" if moved else " in"
            )
        if not moved:
            return same, note
        if same:
            return True, f"{EXPLAINED} " + (f"{note}, " if note else "") + f"moved from {pair.pa} to"
        return False, f"compared with the base's {pair.pa}" + (f", {note}" if note else "")

    def summary(self, notes: Iterable[str]) -> str:
        n = sum(1 for line in notes if line.startswith(EXPLAINED))
        return (
            f"renames: {n} difference{'s' * (n != 1)} explained by the PR's own moves "
            f"({len(self.files)} renamed files, {len(self.folders)} moved folders, git diff -M); only bytes-kind text "
            "is rewritten, and lines a move reorders still differ"
        )
