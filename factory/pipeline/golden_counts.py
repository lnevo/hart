#!/usr/bin/env hart-python
"""Inventory count normalisation for the golden check: Lane G0e of wiki/projects/repo-trim.md (D1213-7af2)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import hartlib.root

hartlib.root.use("www/scripts", "factory/pipeline")
import manifest_base
import repo_guide_page as rg

EXPLAINED = "counts explain:"  # why: the note prefix the golden check counts and lists


def added_deleted(text: str) -> tuple[list[str], list[str]]:
    # why: git diff --no-renames --name-status -z: a status field and one path; a move is a D row and an A row
    fields = text.split("\0")
    if fields and fields[-1] == "":
        fields.pop()
    if len(fields) % 2:
        raise ValueError(f"an odd number of fields ({len(fields)})")
    added, deleted = [], []
    for i in range(0, len(fields), 2):
        status, path = fields[i], fields[i + 1]
        if not status or not path or status[0] in "RC":
            raise ValueError(f"cannot read the row at field {i}: {fields[i : i + 2]!r}")
        if status[0] == "A":
            added.append(path)
        elif status[0] == "D":
            deleted.append(path)
    return added, deleted


@dataclass(frozen=True)
class Inventory:
    page: str  # why: the page's path in the site; an output whose path is this or ends in /<page> is the page
    counts: Callable[[Iterable[str]], Mapping[str, int]]  # why: the page's own counting, over a list of tracked files
    regions: Callable[[Mapping[str, int]], Mapping[str, str]]  # why: the text of each filled region, from the counts
    marker: str  # why: how a region is written in the page, % (key, text)

    def holds(self, path: str) -> bool:
        return path == self.page or path.endswith(f"/{self.page}")


def repository_guide() -> Inventory:
    def regions(c: Mapping[str, int]) -> Mapping[str, str]:
        # why: subs is not counted from the file list; the same value on both sides leaves its regions unchanged
        return rg.regions(rg.Facts(subs=0, scripts=c["scripts"], ops=c["ops"]))

    return Inventory(rg.PAGE_REL, rg.counts, regions, "<!--rg:%s-->%s<!--/rg-->")


# why: the outputs that count tracked files; only www/scripts/repo_guide_page.py's page does (D1213-7af2)
INVENTORIES: tuple[Callable[[], Inventory], ...] = (repository_guide,)


class Counts:
    def __init__(
        self,
        base: Iterable[str],
        added: Iterable[str] = (),
        deleted: Iterable[str] = (),
        inventories: Iterable[Callable[[], Inventory]] | None = None,
    ) -> None:
        self.base = {p for p in base if p}
        self.added, self.deleted = sorted(set(added)), sorted(set(deleted))
        self.head = (self.base - set(self.deleted)) | set(self.added)  # why: base's file list with the D/A rows applied
        self.inventories = tuple(INVENTORIES if inventories is None else inventories)

    @classmethod
    def from_git(cls, diff: str, base: Iterable[str]) -> Counts:
        added, deleted = added_deleted(diff)
        return cls(base, added, deleted)

    def __bool__(self) -> bool:
        return bool(self.added or self.deleted)

    def inventory(self, path: str) -> Inventory | None:
        return next((i for i in (make() for make in self.inventories) if i.holds(path)), None)

    def rewrite(self, path: str, text: str) -> tuple[str, list[str]] | None:
        # why: the base page's count regions set to what the page's own counting gives after the PR's D/A rows
        inv = self.inventory(path)
        if inv is None:
            return None
        before, after = inv.counts(self.base), inv.counts(self.head)
        changed = [k for k in before if before[k] != after[k]]
        if not changed:
            return None
        va, vb = inv.regions(before), inv.regions(after)
        for key in sorted(k for k in va if va[k] != vb[k]):
            old = inv.marker % (key, va[key])
            if text.count(old) != 1:
                return None  # why: the base page does not hold the region as the counting writes it
            text = text.replace(old, inv.marker % (key, vb[key]))
        notes = []
        for k in changed:
            files = [f"-{f}" for f in self.deleted if inv.counts([f])[k]]
            files += [f"+{f}" for f in self.added if inv.counts([f])[k]]
            notes.append(f"{k} {before[k]} to {after[k]} ({', '.join(files)})")
        return text, notes

    def recheck(
        self, pair: Any, kind: str, same: bool, note: str, mapper: Callable[[str], str] | None = None
    ) -> tuple[bool, str]:
        # why: pair is a snapshot_outputs.Pair; mapper is golden_renames' map_text, so a page with both still compares
        # why: only an inventory page is read; any other differing output keeps its verdict unread
        if same or kind != "bytes" or self.inventory(pair.path) is None or (both := pair.both()) is None:
            return same, note
        try:
            a, b = both[0].read_bytes(), both[1].read_bytes()
            if b"\0" in a or b"\0" in b:
                return same, note
            got = self.rewrite(pair.path, a.decode("utf-8"))
            head = b.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return same, note
        if got is None:
            return same, note
        text, changes = got
        if (mapper(text) if mapper else text) != head:
            return same, note
        return True, f"{EXPLAINED} {'; '.join(changes)}: the PR's own deleted and added files, in"

    def summary(self, notes: Iterable[str]) -> str:
        n = sum(1 for line in notes if line.startswith(EXPLAINED))
        return (
            f"counts: {n} inventory page{'s' * (n != 1)} whose count changes the PR's own {len(self.deleted)} deleted "
            f"and {len(self.added)} added files explain (git diff --no-renames); any other difference still fails"
        )


class Explain:
    # why: what snapshot_outputs.compare takes as renames: the PR's moves (golden_renames.Renames), then its counts;
    # why: changed is the PR's diff (git diff --name-only --no-renames), which a source kind's globs are matched against
    def __init__(self, renames: Any, counts: Counts, changed: Iterable[str] = ()) -> None:
        self.renames, self.counts, self.changed = renames, counts, tuple(changed)

    def sourced(self, globs: Iterable[str]) -> str:
        # why: the first file of the diff a glob matches, named in the note; "" when none does
        regexes = [manifest_base.glob_regex(g) for g in globs]
        return next((p for p in self.changed if any(r.fullmatch(p) for r in regexes)), "")

    def __bool__(self) -> bool:
        return bool(self.renames or self.counts)

    def pairs(self, a: Iterable[str], b: Iterable[str]) -> dict[str, str]:
        return self.renames.pairs(a, b) if self.renames else {}

    def recheck(self, pair: Any, kind: str, same: bool, note: str) -> tuple[bool, str]:
        if self.renames:
            same, note = self.renames.recheck(pair, kind, same, note)
        if self.counts:
            same, note = self.counts.recheck(pair, kind, same, note, self.renames.map_text if self.renames else None)
        return same, note
