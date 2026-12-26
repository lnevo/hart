from __future__ import annotations

from pathlib import Path

PROGRESS = ".claude/progress"


def notes(worktree: str | Path) -> list[Path]:
    src_dir = Path(worktree) / PROGRESS
    return sorted(p for p in src_dir.glob("*.md") if p.is_file()) if src_dir.is_dir() else []
