#!/usr/bin/env hart-python
"""Rescore measures and UX slices from wiki/report-cards.md, wiki/projects/scores-uplift.md (S-L6)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

REPO = hartlib.root.find_root(__file__)
WIKI = "wiki/report-cards.md"
SCORES = "docs/report-cards/scores.json"
RUBRIC = "factory/agent/report_cards_v2.toml"
CHECKLIST = "factory/agent/ux_content.toml"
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


def parse(
    wiki: str, cards: list[dict[str, Any]], areas: list[str], questions: list[str], scripted: tuple[str, ...] = ()
) -> dict[str, Any]:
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
                out[UX] = ux(card["title"], lines, areas, questions, scripted)
            except CardError as e:
                out[f"{UX}_error"] = str(e)
                continue
        elif lines is None:
            raise CardError(missing)
        out["measures"][card["id"]] = bullets(measure_lines(lines))
    if UX not in out and f"{UX}_error" not in out:
        out[f"{UX}_error"] = f"{SCORES} has no {UX} card linked to {WIKI}"
    return out


def ux(
    title: str, lines: list[str], names: list[str], questions: list[str], scripted: tuple[str, ...] = ()
) -> dict[str, Any]:
    how = measure_lines(lines)
    found = slices(how)
    if not found:
        raise CardError(f'{WIKI}: "{title}" lists no "Slice N, <name> (K pages): ..." under How to measure again')
    if not names:
        raise CardError(f"{RUBRIC} has no [ux] areas")
    if not questions or len(set(questions)) != len(questions):
        raise CardError(f"{CHECKLIST} has no [[question]] ids, or an id twice")
    tops = bullets(how)
    first = next(i for i, line in enumerate(how) if SLICE.match(line))
    brief = bullets(how[:first])[-1:]
    named = {name: b for name in names for b in tops if b.startswith(f"{name}: ")}
    # why: an area the ux-measure run scores (options.ux_scripted, rubric ux-5) gets no judged pass, so it is not site_wide
    site_wide = {name: b for name, b in named.items() if name not in scripted}
    per_slice = [b for b in tops if b not in brief and b not in named.values()]
    return {
        "slices": found,
        "areas": names,
        "site_wide": site_wide,
        "per_slice": per_slice,
        "questions": questions,
        "scripted": [n for n in names if n in scripted],
    }


def read(commit: str | None, path: str) -> str:
    if commit is None:
        return (REPO / path).read_text(encoding="utf-8")
    done = subprocess.run(
        ["git", "-C", str(REPO), "show", f"{commit}:{path}"], capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise CardError(f"git show {commit}:{path}: {done.stderr.strip()}")
    return done.stdout


def load(commit: str | None) -> dict[str, Any]:
    # why: the UX areas are the v2 rubric's and the question ids the checklist's (UC-L4), so the rescore and the v2 card agree
    cards = json.loads(read(commit, SCORES))["categories"]
    rubric = tomllib.loads(read(commit, RUBRIC))
    areas = list(rubric.get(UX, {}))
    scripted = tuple(rubric.get("options", {}).get("ux_scripted", ()))
    questions = [q["id"] for q in tomllib.loads(read(commit, CHECKLIST)).get("question", [])]
    return parse(read(commit, WIKI), cards, areas, questions, scripted)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="report card measures and UX slices as JSON")
    ap.add_argument("--commit", help="read every file from this commit")
    a = ap.parse_args(argv)
    try:
        print(json.dumps(load(a.commit), indent=1))
    except (CardError, OSError, ValueError, KeyError) as e:
        print(f"report_card_measures: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
