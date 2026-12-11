#!/usr/bin/env hart-python
"""Warn-only check of the Goal line on active project pages (P-L33, wiki/projects/process-reset.md)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

PROJECTS = hartlib.root.REPO_ROOT / "wiki" / "projects"
MIN_WORDS, MAX_WORDS = 25, 50
FORM = "Goal: <what the project does>. <where it stands now>.  (two short sentences, about 30 to 45 words)"
GOAL = re.compile(r"^Goal:\s*(.*\S)\s*$", re.M)
STATUS = re.compile(r"^Status:\s*(.*)$", re.M)


def is_done(text: str) -> bool:
    m = STATUS.search(text)
    return m is not None and m.group(1).strip().lower().startswith("done")


def problem(text: str) -> str:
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


def form_note(project: str, projects: Path = PROJECTS) -> str:
    page = projects / f"{project}.md"
    why = problem(page.read_text(encoding="utf-8")) if page.is_file() else ""
    return f"note: {project}.md: {why}. Add a line near the top:\n  {FORM}" if why else ""


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["--form"]:  # why: make wt PROJECT=<page> calls this
        note = form_note(args[1]) if len(args) > 1 else ""
        if note:
            print(note, file=sys.stderr)
        return 0
    found = findings()
    for line in found:
        print(f"warning: {line}")
    print(f"check_goal_lines: {len(found)} warning(s); never fails")
    return 0


if __name__ == "__main__":
    sys.exit(main())
