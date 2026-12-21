#!/usr/bin/env hart-python
"""Guard block log rows for agent_outcomes.py: wiki/report-cards.md."""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Literal

Kind = Literal["real", "false", "test", "unknown"]
SESSION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def classify(row: Mapping[str, object]) -> Kind:
    # why: the hand-kept command shapes are retired (guard cut, DESIGN.md section 2); the transcripts and the
    # why: went-on rows sort a block now, so a row from Claude Code is unknown here and one from a test is test
    return "unknown" if SESSION.fullmatch(str(row.get("session") or "")) else "test"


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
