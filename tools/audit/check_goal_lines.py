#!/usr/bin/env python3
"""Warn when an active project page has no Goal line, or one that is not two sentences of about 25 to 50 words.

The status portal shows a page's Goal line as the project's summary. The owner approved the length on 2026-12-05:
two short sentences, 30 to 45 words. This check allows 25 to 50. It only warns and always exits 0.
A page whose `Status:` line starts with "done" is finished and skipped. `make wt PROJECT=<page>` uses `problem`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECTS = Path(__file__).resolve().parents[2] / "wiki" / "projects"
MIN_WORDS, MAX_WORDS = 25, 50
FORM = "Goal: <what the project does>. <where it stands now>.  (two short sentences, about 30 to 45 words)"
GOAL = re.compile(r"^Goal:\s*(.*\S)\s*$", re.M)
STATUS = re.compile(r"^Status:\s*(.*)$", re.M)


def is_done(text: str) -> bool:
    m = STATUS.search(text)
    return m is not None and m.group(1).strip().lower().startswith("done")


def problem(text: str) -> str:
    """Return what is wrong with the page's Goal line, or an empty string."""
    m = GOAL.search(text)
    if not m:
        return "no Goal line"
    goal = m.group(1)
    words = len(goal.split())
    sentences = len(re.findall(r"[.!?](?=\s|$)", goal))
    if sentences != 2:
        return f"Goal has {sentences} sentences, not 2"
    if not MIN_WORDS <= words <= MAX_WORDS:
        return f"Goal has {words} words, outside {MIN_WORDS} to {MAX_WORDS}"
    return ""


def findings(projects: Path = PROJECTS) -> list[str]:
    out = []
    for page in sorted(projects.glob("*.md")):
        text = page.read_text(encoding="utf-8")
        if is_done(text):
            continue
        why = problem(text)
        if why:
            out.append(f"{page.name}: {why}")
    return out


def main() -> int:
    found = findings()
    for line in found:
        print(f"warning: {line}")
    print(f"check_goal_lines: {len(found)} warning(s); never fails")
    return 0


if __name__ == "__main__":
    sys.exit(main())
