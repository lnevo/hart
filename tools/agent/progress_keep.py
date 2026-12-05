from __future__ import annotations

import filecmp
import shutil
from pathlib import Path

PROGRESS = ".claude/progress"


def older_or_same(src: Path, dest: Path) -> bool:
    return filecmp.cmp(src, dest, shallow=False) or dest.stat().st_mtime >= src.stat().st_mtime


def target(src: Path, dest_dir: Path, worktree: str) -> Path | None:
    dest = dest_dir / src.name
    if not dest.exists():
        return dest
    if older_or_same(src, dest):
        return None
    suffixed = dest_dir / f"{src.stem}-{worktree}{src.suffix}"
    if suffixed.exists() and older_or_same(src, suffixed):
        return None
    return suffixed


def save(worktree: str | Path, main: str | Path) -> list[Path]:
    src_dir = Path(worktree) / PROGRESS
    if not src_dir.is_dir():
        return []
    dest_dir = Path(main) / PROGRESS
    written = []
    for src in sorted(p for p in src_dir.glob("*.md") if p.is_file()):
        dest = target(src, dest_dir, Path(worktree).name)
        if dest is None:
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        written.append(dest)
    return written
