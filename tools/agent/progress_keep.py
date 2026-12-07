from __future__ import annotations

import filecmp
import shutil
from pathlib import Path

PROGRESS = ".claude/progress"


def same(src: Path, dest: Path) -> bool:
    return dest.exists() and filecmp.cmp(src, dest, shallow=False)


def target(src: Path, dest_dir: Path, worktree: str) -> Path | None:
    dest = dest_dir / src.name
    if not dest.exists():
        return dest
    if same(src, dest):
        return None
    suffixed = dest_dir / f"{src.stem}-{worktree}{src.suffix}"
    return None if same(src, suffixed) else suffixed


def notes(worktree: str | Path) -> list[Path]:
    src_dir = Path(worktree) / PROGRESS
    return sorted(p for p in src_dir.glob("*.md") if p.is_file()) if src_dir.is_dir() else []


def save(worktree: str | Path, main: str | Path) -> list[Path]:
    dest_dir = Path(main) / PROGRESS
    written = []
    for src in notes(worktree):
        dest = target(src, dest_dir, Path(worktree).name)
        if dest is None:
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        written.append(dest)
    return written
