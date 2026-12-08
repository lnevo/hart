#!/usr/bin/env python3
"""Rescore measures and UX slices from wiki/report-cards.md, wiki/projects/scores-uplift.md (S-L6)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

REPO = hartlib.root.find_root(__file__)
WIKI = "wiki/report-cards.md"
SCORES = "docs/report-cards/scores.json"
UX = "ux"
SLICE = re.compile(r"^\s+- Slice (\d+), (.+?) \((\d+) pages\): (.+?)\.?$")
ALSO = re.compile(r"Slice (\d+) also takes (.+?)\.(?= Slice \d+ also takes|$)")


class CardError(Exception):
    pass


def sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    lines: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            lines = out.setdefault(line[3:].strip(), [])
        elif lines is not None:
            lines.append(line)
    return out


def measure_lines(lines: list[str]) -> list[str]:
    try:
        start = lines.index("How to measure again:") + 1
    except ValueError:
        return []
    out = []
    for line in lines[start:]:
        if not line.strip():
            break
        out.append(line)
    return out


def bullets(lines: list[str]) -> list[str]:
    return [line[2:].strip() for line in lines if line.startswith("- ")]


def areas(lines: list[str]) -> list[str]:
    start = next((i for i, line in enumerate(lines) if line.startswith("|")), len(lines))
    end = next((i for i in range(start, len(lines)) if not lines[i].startswith("|")), len(lines))
    rows = lines[start:end]
    return [row.split("|")[1].strip() for row in rows[2:]]


def slices(lines: list[str]) -> list[dict[str, Any]]:
    found: dict[int, dict[str, Any]] = {}
    for line in lines:
        m = SLICE.match(line)
        if m:
            n = int(m.group(1))
            found[n] = {"n": n, "name": m.group(2), "count": int(m.group(3)), "pages": m.group(4), "also": []}
    for line in lines:
        text = line.strip()
        if not text.startswith("- ") or SLICE.match(line):
            continue
        for m in ALSO.finditer(text):
            n = int(m.group(1))
            if n not in found:
                raise CardError(f"{WIKI}: Website UX adds pages to slice {n}, which it does not list")
            found[n]["also"].append(m.group(2))
    return [found[n] for n in sorted(found)]


def parse(wiki: str, cards: list[dict[str, Any]]) -> dict[str, Any]:
    secs = sections(wiki)
    out: dict[str, Any] = {"measures": {}}
    # why: a UX section fault goes in ux_error, so the other categories are still read and measured
    for card in cards:
        if not str(card.get("wiki", "")).startswith(WIKI):
            continue
        lines = secs.get(card["title"])
        missing = f'{WIKI} has no "## {card["title"]}" section for card {card["id"]}'
        if card["id"] == UX:
            try:
                if lines is None:
                    raise CardError(missing)
                out[UX] = ux(card["title"], lines)
            except CardError as e:
                out[f"{UX}_error"] = str(e)
                continue
        elif lines is None:
            raise CardError(missing)
        out["measures"][card["id"]] = bullets(measure_lines(lines))
    if UX not in out and f"{UX}_error" not in out:
        out[f"{UX}_error"] = f"{SCORES} has no {UX} card linked to {WIKI}"
    return out


def ux(title: str, lines: list[str]) -> dict[str, Any]:
    how = measure_lines(lines)
    found = slices(how)
    if not found:
        raise CardError(f'{WIKI}: "{title}" lists no "Slice N, <name> (K pages): ..." under How to measure again')
    names = areas(lines)
    if not names:
        raise CardError(f'{WIKI}: "{title}" has no area table')
    tops = bullets(how)
    first = next(i for i, line in enumerate(how) if SLICE.match(line))
    brief = bullets(how[:first])[-1:]
    site_wide = {name: b for name in names for b in tops if b.startswith(f"{name}: ")}
    per_slice = [b for b in tops if b not in brief and b not in site_wide.values()]
    return {"slices": found, "areas": names, "site_wide": site_wide, "per_slice": per_slice}


def read(commit: str | None, path: str) -> str:
    if commit is None:
        return (REPO / path).read_text(encoding="utf-8")
    done = subprocess.run(
        ["git", "-C", str(REPO), "show", f"{commit}:{path}"], capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise CardError(f"git show {commit}:{path}: {done.stderr.strip()}")
    return done.stdout


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="report card measures and UX slices as JSON")
    ap.add_argument("--commit", help="read both files from this commit")
    a = ap.parse_args(argv)
    try:
        cards = json.loads(read(a.commit, SCORES))["categories"]
        print(json.dumps(parse(read(a.commit, WIKI), cards), indent=1))
    except (CardError, OSError, ValueError, KeyError) as e:
        print(f"report_card_measures: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
