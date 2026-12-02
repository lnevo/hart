#!/usr/bin/env python3
"""How often each repo skill was loaded, from the session transcripts: the input to merging or retiring one.

    python3 tools/agent/skill_usage.py              the last 30 days (make skill-usage)
    python3 tools/agent/skill_usage.py --days 90

A load is a Skill tool call naming the skill, or a typed /<name> command. The skills are every SKILL.md under a
.claude/skills/ folder of the repo (top-level ones and a folder's own); a folder skill may be called with its folder
as a prefix (`tools/wiring:lcos-signals`), and only the last part is matched. A skill with no load is listed as
such: going unused is no fault on its own (the agent-docs check catches one whose paths moved). Read-only.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from friction import ROOT, transcript_files, transcript_folders  # noqa: E402

DEFAULT_DAYS = 30
SKILL_CALL = '"name":"Skill"'       # a cheap test per line before parsing it
COMMAND = re.compile(r"<command-name>/?([\w:/.-]+)</command-name>")


def repo_skills(root: Path = ROOT) -> dict[str, str]:
    """Skill name -> its SKILL.md path, relative to `root`, for every skill folder in the repo."""
    found = {}
    for path in sorted(root.glob("**/.claude/skills/*/SKILL.md")):
        rel = path.relative_to(root)
        if ".claude/worktrees" not in rel.as_posix():
            found[path.parent.name] = rel.as_posix()
    return found


def loads(lines: Iterable[str]) -> Counter[str]:
    """Skill names loaded in transcript `lines`, each name as its last `:`-separated part."""
    out: Counter[str] = Counter()
    for line in lines:
        if SKILL_CALL in line.replace(" ", ""):
            try:
                message = json.loads(line).get("message", {})
            except json.JSONDecodeError:
                continue
            for part in message.get("content", []) if isinstance(message, dict) else []:
                if isinstance(part, dict) and part.get("type") == "tool_use" and part.get("name") == "Skill":
                    out[str(part.get("input", {}).get("skill", "")).rsplit(":", 1)[-1]] += 1
        for name in COMMAND.findall(line):
            out[name.rsplit(":", 1)[-1]] += 1
    return out


def report(skills: dict[str, str], counts: Counter[str], days: int) -> str:
    rows = sorted(skills, key=lambda name: (-counts[name], name))
    lines = [f"Skill loads in the last {days} days (Skill calls and typed commands):"]
    lines += [f"  {counts[name]:5d}  {name}  ({skills[name]})" for name in rows]
    unused = [name for name in rows if not counts[name]]
    lines.append(f"Not loaded: {', '.join(unused)}" if unused else "Every skill was loaded at least once.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=DEFAULT_DAYS, help=f"how far back (default {DEFAULT_DAYS})")
    args = ap.parse_args(argv)
    since = datetime.date.today() - datetime.timedelta(days=args.days)
    counts: Counter[str] = Counter()
    for folder in transcript_folders():
        for path in transcript_files(folder, since):
            try:
                with path.open(encoding="utf-8", errors="replace") as handle:
                    counts += loads(handle)
            except OSError:
                continue        # removed while the walk ran
    print(report(repo_skills(), counts, args.days))
    return 0


if __name__ == "__main__":
    sys.exit(main())
