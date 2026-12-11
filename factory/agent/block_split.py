#!/usr/bin/env hart-python
"""Guard blocks sorted real or false by the command's shape, for agent_outcomes.py: wiki/report-cards.md."""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Literal, NamedTuple

Kind = Literal["real", "false", "test", "unknown"]
SESSION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SHAPES_CSV = Path(__file__).with_name("block_shapes.csv")
KINDS = ("real", "false")
# why: block_log.py keeps a command's first COMMAND_CHARS characters; a row that long may have lost what matters
CUT = 1000
OLD_CUT = 300  # why: rows logged before the cut went to 1000 stop at 300; a new uncut row of exactly 300 is miscounted


class Shape(NamedTuple):
    kind: Kind
    pattern: re.Pattern[str]


def load_shapes(path: Path = SHAPES_CSV) -> dict[str, tuple[Shape, ...]]:
    # why: the rows of one rule keep the file's order; the first shape that matches decides
    out: dict[str, list[Shape]] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for line in csv.DictReader(f):
            if line["kind"] not in KINDS:
                raise ValueError(f"{path}: kind {line['kind']!r} for {line['rule']} is not real or false")
            kind: Kind = "real" if line["kind"] == "real" else "false"
            out.setdefault(line["rule"], []).append(Shape(kind, re.compile(line["pattern"])))
    return {rule: tuple(found) for rule, found in out.items()}


SHAPES = load_shapes()


def classify(row: Mapping[str, object]) -> Kind:
    if not SESSION.fullmatch(str(row.get("session") or "")):
        return "test"
    command = row.get("command")
    if not isinstance(command, str) or not command:
        return "unknown"
    text = " ".join(command.split())
    for shape in SHAPES.get(str(row.get("rule")), ()):
        if shape.pattern.search(text):
            # why: a real shape in the kept text stands; a false one may hide a real call past the cut
            return (
                "unknown" if shape.kind == "false" and (len(command) >= CUT or len(command) == OLD_CUT) else shape.kind
            )
    return "unknown"


def split(rows: Iterable[Mapping[str, object]], since: str) -> dict[str, dict[str, int]]:
    out: dict[str, Counter[str]] = {}
    for row in rows:
        try:
            day = datetime.datetime.fromisoformat(str(row["at"])).astimezone().date().isoformat()
        except (KeyError, ValueError):
            continue
        if day >= since:
            out.setdefault(f"{row.get('hook')}: {row.get('rule')}", Counter())[classify(row)] += 1
    return {rule: dict(kinds) for rule, kinds in sorted(out.items(), key=lambda kv: -sum(kv[1].values()))}


def read_rows(path: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    if not path.exists():
        return rows
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("log", type=Path, help="the block log (~/.cache/hart/hooks/blocks.jsonl)")
    ap.add_argument("--since", default="", help="first local day, YYYY-MM-DD (default: every row)")
    a = ap.parse_args(argv)
    print(json.dumps(split(read_rows(a.log), a.since), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
