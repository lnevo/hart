"""When a website deploy waits for main's push run: owner decision D1214-1fbf (docs/hosts/DEPLOY.md, G0c)."""

from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

LIST = Path(__file__).resolve().with_suffix(".csv")
GATE = "the deploy script or its gate"
BUILDER = "code that builds pages or data"
SERVER = "server config"
FEED = "a new data feed"
SITE = "www/"


@dataclass(frozen=True)
class Change:
    path: str
    added: bool = False


@dataclass(frozen=True)
class Patterns:
    by_kind: dict[str, tuple[str, ...]]

    @classmethod
    def read(cls, path: Path = LIST) -> Patterns:
        rows: dict[str, list[str]] = {}
        with path.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                rows.setdefault(row["kind"], []).append(row["pattern"])
        return cls({k: tuple(v) for k, v in rows.items()})

    def has(self, kind: str, text: str) -> bool:
        return any(fnmatchcase(text, p) for p in self.by_kind.get(kind, ()))


def kind(change: Change, old_dirs: frozenset[str], pats: Patterns | None = None) -> str | None:
    pats = pats or Patterns.read()
    path = change.path
    p = PurePosixPath(path)
    if pats.has("never", path):
        return None
    if pats.has("gate", path):
        return GATE
    if pats.has("builder", path):
        return BUILDER
    if not path.startswith(SITE):
        return None
    if pats.has("server_name", p.name) or pats.has("server", path):
        return SERVER
    # why: a file added to an existing feed's folder (a new speed-match run) is not a new feed; one at the top is
    if change.added and pats.has("feed", p.name) and not pats.has("unpublished", path):
        folder = str(p.parent)
        if pats.has("feed_top", folder) or folder not in old_dirs:
            return FEED
    return None


def reasons(changes: Iterable[Change], old_dirs: frozenset[str]) -> list[tuple[str, str]]:
    pats = Patterns.read()
    return [(c.path, k) for c in changes if (k := kind(c, old_dirs, pats)) is not None]
