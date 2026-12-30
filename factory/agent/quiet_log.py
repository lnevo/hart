"""Quiet command output: a full log and the result lines (archive/history/wiki/projects/platform-modularity-retro.md, PMR-L4)."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path

LOG_ENV = "HART_QUIET_LOGS"  # why: read at each call, so a test points it at a temporary folder


def log_path(command: str, key: str, log_dir: Path | None = None) -> Path:
    log_dir = log_dir or Path(os.environ.get(LOG_ENV) or Path.home() / ".cache/hart/logs")
    return log_dir / f"{command}-{re.sub(r'[^A-Za-z0-9._-]+', '-', key).strip('-') or 'main'}.log"


def save_lines(lines: Sequence[str], path: Path) -> str:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    except OSError as err:
        return str(err)
    return ""


def quiet_report(lines: Sequence[str], path: Path) -> list[str]:
    if err := save_lines(lines, path):
        return [*lines, f"(the full report not saved to {path}: {err})"]
    return [*brief_report(lines), f"full report: {path}"]


OVERLAP_SHOWN = 3
MORE = "(VERBOSE=1 or the full report)"
COUNTED = ("Owner answers", "Lane overlaps")  # why: the heading has the count; an answer given is closed
DEPLOY_ROUTINE = (  # why: deploy_status.sh compare's routine lines; WARNING, NOTE, cannot lines stay in view
    "Same commit as this checkout.",
    "This checkout is ",
    "None of the commits ahead changes a live artifact",
    "Of them, ",
)


def brief_section(head: str, rows: list[str]) -> list[str]:
    if head.startswith(COUNTED):
        notes = [r for r in rows if r.startswith("  NOTE: ")]
        return [head.rstrip(":"), *notes]
    if head.startswith("Worktrees in progress"):
        kept = [r for r in rows if "session running" in r or r.endswith("(this session)")]
        idle = len(rows) - len(kept)
        return [head, *kept, *([f"  and {idle} with no running session {MORE}"] if idle else [])]
    if head.startswith("Last deploys"):
        return [head, *(r for r in rows if not (r.startswith("    ") and r.strip().startswith(DEPLOY_ROUTINE)))]
    if head.startswith("Waiting to ingest"):
        idle_hosts = [r.strip().split(": nothing waiting")[0] for r in rows if ": nothing waiting" in r]
        line = [f"  nothing waiting: {'; '.join(idle_hosts)}"] if idle_hosts else []
        return [head, *line, *(r for r in rows if ": nothing waiting" not in r)]
    if head.startswith("Overlap") and len(rows) > OVERLAP_SHOWN:
        return [head, *rows[:OVERLAP_SHOWN], f"  and {len(rows) - OVERLAP_SHOWN} more {MORE}"]
    return [head, *rows]


def brief_report(lines: Sequence[str]) -> list[str]:
    """make orient's default view: each section's open and current rows, and a count of the rest."""
    sections: list[tuple[str, list[str]]] = []
    for line in lines:
        if line.startswith(" ") and sections:
            sections[-1][1].append(line)
        else:
            sections.append((line, []))
    return [row for head, rows in sections for row in brief_section(head, rows)]
