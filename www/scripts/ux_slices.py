#!/usr/bin/env hart-python
"""The Website UX slices (page lists) that ux_measure.py measures, read from wiki/report-cards.md at a commit."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
WIKI = "wiki/report-cards.md"
SCORES = "docs/report-cards/scores.json"
SLICE = re.compile(r"^\s+- Slice (\d+), (.+?) \((\d+) pages\): (.+?)\.?$")
ALSO = re.compile(r"Slice (\d+) also takes (.+?)\.(?= Slice \d+ also takes|$)")


class SliceError(Exception):
    pass


def read(commit: str | None, path: str) -> str:
    if commit is None:
        return (REPO / path).read_text(encoding="utf-8")
    done = subprocess.run(
        ["git", "-C", str(REPO), "show", f"{commit}:{path}"], capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise SliceError(f"git show {commit}:{path}: {done.stderr.strip()}")
    return done.stdout


def measure_lines(wiki: str, title: str) -> list[str]:
    # why: the lines under "How to measure again:" in the card's "## <title>" section, to the first blank line
    section: list[str] | None = None
    for line in wiki.splitlines():
        if line.startswith("## "):
            if section is not None:
                break
            section = [] if line[3:].strip() == title else None
        elif section is not None:
            section.append(line)
    if section is None:
        raise SliceError(f'{WIKI} has no "## {title}" section')
    if "How to measure again:" not in section:
        return []
    out: list[str] = []
    for line in section[section.index("How to measure again:") + 1 :]:
        if not line.strip():
            break
        out.append(line)
    return out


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
                raise SliceError(f"{WIKI}: Website UX adds pages to slice {n}, which it does not list")
            found[n]["also"].append(m.group(2))
    return [found[n] for n in sorted(found)]


def load(commit: str | None) -> list[dict[str, Any]]:
    cards = json.loads(read(commit, SCORES))["categories"]
    title = next((c["title"] for c in cards if c["id"] == "ux"), None)
    if title is None:
        raise SliceError(f"{SCORES} has no ux card")
    found = slices(measure_lines(read(commit, WIKI), title))
    if not found:
        raise SliceError(f'{WIKI}: "{title}" lists no "Slice N, <name> (K pages): ..." under How to measure again')
    return found
