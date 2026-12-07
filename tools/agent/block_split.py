#!/usr/bin/env python3
"""Guard blocks sorted real or false by the command's shape, for agent_outcomes.py: wiki/report-cards.md."""

from __future__ import annotations

import argparse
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
SCRATCH_REPO = r"cd (/private)?/tmp/\S+|cd ~/dev/|git init\b"
EXPANSION_REAL = (
    r"\bgit +(push|commit|merge|reset)\b|\bmake +(land|deploy[\w-]*)\b"
    r"|(^|[;&|]) *(python3? +)?\S*(land|deploy_\w+|ship_\w+)\.(py|sh)\b"
)


class Shape(NamedTuple):
    kind: Kind
    pattern: re.Pattern[str]


def shapes(*pairs: tuple[Kind, str]) -> tuple[Shape, ...]:
    return tuple(Shape(kind, re.compile(text)) for kind, text in pairs)


# why: the first shape that matches decides; a rule with no shape that matches counts its block unknown
SHAPES: dict[str, tuple[Shape, ...]] = {
    "interpreter-code": shapes(
        ("false", r"\.(read_text|write_text)\(|\bopen\([^)]*\)\.(read|write)\("),
        ("real", r"\b(subprocess\.(run|call|check_call|check_output|Popen)|os\.(system|popen|exec\w*))\("),
        ("false", r"\bpython3?[\d.]* +(-\w+ +)*(-c\b|- *(<<|$|\s))"),
    ),
    "git-write": shapes(
        ("real", r"\bgit +stash\b|\bgit +(commit|push|reset|rebase|merge|cherry-pick|switch)\b"),
        ("real", r"\bgit +worktree +(add|remove|move|prune)\b|\bgit +branch +-[dDmM]\b"),
        ("real", r"\bgit +checkout +(-q +)?-[bB]\b|\bgit +add +(-A|--all|\.)( |$)"),
        ("false", SCRATCH_REPO),
        ("false", r"\bgit +(restore|rm|apply +-R)\b|\bgit +submodule +update\b|\bgit +add\b"),
        (
            "false",
            r"\bgit +checkout +(\S+ +)?--( |$)|\bgit +checkout +--(theirs|ours)\b|\bgit +checkout +[\w./-]+\.\w+",
        ),
    ),
    "expansion-program": shapes(("real", EXPANSION_REAL), ("false", r".")),
    "expansion-subcommand": shapes(("real", EXPANSION_REAL), ("false", r".")),
    "make-split": shapes(("real", EXPANSION_REAL), ("false", r".")),
    "make-ready-options": shapes(
        ("real", r"\b[A-Z_]+=\S+ +make +ready\b|\bmake +-C +\S+ +ready\b"),
        ("false", r"\bcat +>>? *\S+ +<<"),
    ),
    "main-checkout": shapes(("real", r".")),
    "stage-everything": shapes(("false", SCRATCH_REPO), ("real", r".")),
    "kill-shared-name": shapes(("real", r".")),
    "gh-write": shapes(("real", r".")),
    "git-fetch-form": shapes(("false", r"\bgit +fetch\b.*\bpull/\d+/head:")),
    "docs-gate": shapes(("real", r".")),
    "make-target": shapes(("real", r".")),
    "force-push": shapes(("real", r".")),
    "host-program": shapes(("false", r"\bbash +-n\b")),
}


def classify(row: Mapping[str, object]) -> Kind:
    if not SESSION.fullmatch(str(row.get("session") or "")):
        return "test"
    command = row.get("command")
    if not isinstance(command, str) or not command:
        return "unknown"
    text = " ".join(command.split())
    for shape in SHAPES.get(str(row.get("rule")), ()):
        if shape.pattern.search(text):
            return shape.kind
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
