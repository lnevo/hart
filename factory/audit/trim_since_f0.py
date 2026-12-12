"""Criterion 12 of make trim-score (wiki/projects/repo-trim.md, E1): Factory lines added since F0, by reason row."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import ratchet_base

SINCE_F0 = "factory/audit/factory_since_f0.csv"
SINCE_COLUMNS = ["path", "lines_at_f0", "lines_now", "project", "reason"]
FACTORY = "factory"


class Facts(Protocol):
    root: Path
    lines: Mapping[str, int]
    owner: Mapping[str, str]

    def text(self, path: str) -> str: ...


@dataclass(frozen=True)
class SinceF0:
    counted: int
    rows: int
    reported: tuple[str, ...]


def since_f0(
    f: Facts,
    commit: str,
    is_test: Callable[[str], bool],
    count_lines: Callable[[str], int],
    git_text: Callable[..., str | None],
) -> SinceF0 | None:
    reader = csv.DictReader(io.StringIO(f.text(SINCE_F0)))
    if reader.fieldnames != SINCE_COLUMNS:
        return None
    rows = list(reader)
    # why: without the F0 commit (a shallow clone) every file would look new at F0
    if git_text(f.root, "cat-file", "-e", f"{commit}^{{commit}}") is None:
        return None
    try:
        was = ratchet_base.texts(f.root, commit, [r["path"] for r in rows if r["path"]])
    except ratchet_base.BaseError:
        return None
    counted, reported = 0, []
    for n, r in enumerate(rows, start=2):
        p = r["path"] or ""
        try:
            claim = int(r["lines_now"] or "") - int(r["lines_at_f0"] or "")
        except ValueError:
            reported.append(f"line {n} {p}: lines_at_f0 or lines_now is not a whole number")
            continue
        if p not in f.lines:
            reported.append(f"{p}: gone")
            continue
        if f.owner[p] != FACTORY or is_test(p):
            reported.append(f"{p}: not a Factory non-test file")
            continue
        text = was.get(p)
        real = f.lines[p] - (count_lines(text) if text is not None else 0)
        if claim > real:
            reported.append(f"{p}: claims {claim:+,}, grew {real:+,}")
        counted += max(0, min(claim, real))
    return SinceF0(counted, len(rows), tuple(reported))
