"""The kind of each changed path, from factory/ci/path_kinds.csv (rerail W2b): full, docs, website or ops.

A row is a glob and a kind; the first row that matches wins. A pattern with no slash matches the file's name, one with a
slash the whole path (a star also crosses slashes), so `tests/*` and `*/tests/*` are every tests folder. A path no row
matches, an empty list, and a path that is not a plain repo path are all `full`: the classifier only narrows what a row
says. A tracked path with no row fails test_path_kinds, so a new folder needs a row.
"""

from __future__ import annotations

import csv
import fnmatch
from collections.abc import Iterable
from pathlib import Path

CSV = Path(__file__).with_name("path_kinds.csv")
KINDS = ("full", "docs", "website", "ops")


class KindError(Exception):
    pass


def load(path: Path = CSV) -> list[tuple[str, str]]:
    rows = [(r["pattern"], r["kind"]) for r in csv.DictReader(path.read_text(encoding="utf-8").splitlines())]
    bad = [f"{p}: {k}" for p, k in rows if not p or k not in KINDS]
    if bad or not rows:
        raise KindError(f"{path.name}: a row with no pattern or a kind not in {', '.join(KINDS)}: {bad}")
    return rows


def plain(path: str) -> str | None:
    path = path.removeprefix("./")
    if not path or path.startswith('"') or any(part in ("", ".", "..") for part in path.split("/")):
        return None
    return path


def row_of(path: str, rows: list[tuple[str, str]]) -> tuple[str, str] | None:
    name = path.rsplit("/", 1)[-1]
    for pattern, kind in rows:
        if fnmatch.fnmatchcase(path if "/" in pattern else name, pattern):
            return pattern, kind
    return None


def kind_of(path: str, rows: list[tuple[str, str]] | None = None) -> str:
    p = plain(path)
    row = row_of(p, rows or load()) if p is not None else None
    return row[1] if row else "full"


def classify(paths: Iterable[str], rows: list[tuple[str, str]] | None = None) -> frozenset[str]:
    rows = rows or load()
    found = frozenset(kind_of(p, rows) for p in paths if p)
    return found or frozenset({"full"})


def unmapped(paths: Iterable[str], rows: list[tuple[str, str]] | None = None) -> list[str]:
    rows = rows or load()
    return [p for p in paths if (q := plain(p)) is None or row_of(q, rows) is None]
