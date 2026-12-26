#!/usr/bin/env hart-python
"""The last build-times feed, kept outside git: wiki/projects/timings.md.

The feed (www/admin/data/build-times.json) is gitignored and rebuilt in the main checkout after each landing. Its
older points come from the feed before it, so each build also keeps a copy here (LAST). A checkout without the feed
file (a worktree, or the main checkout just after a merge removed it) reads that copy instead. The site build and the
local preview place the newest feed into their tree with place().
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

PORTAL = Path(__file__).resolve().parents[1]  # www/
REL = Path("admin/data/build-times.json")  # its path in the site
TRACKED = "www/admin/data/build-times.json"  # its path in the repo, committed until 2026-12-25
CACHE = Path(os.environ.get("HART_BUILD_TIMES_CACHE") or Path.home() / ".cache" / "hart" / "build-times")
LAST = CACHE / "last-feed.json"


def keep(text: str, last: Path | None = None) -> None:
    # why: written whole, then renamed, so a reader never sees half a feed
    last = last or LAST
    last.parent.mkdir(parents=True, exist_ok=True)
    tmp = last.with_name(last.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, last)


def seed_from_git(repo: Path, last: Path | None = None) -> bool:
    # why: the first build after the feed left git finds no file and no copy; the last committed feed is its start
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)

    try:
        sha = git("rev-list", "-1", "HEAD", "--", TRACKED).stdout.strip()
        if not sha:
            return False
        for rev in (sha, sha + "^"):  # why: the newest commit that names it is the one that removed it
            shown = git("show", f"{rev}:{TRACKED}")
            if shown.returncode == 0 and shown.stdout.strip():
                keep(shown.stdout, last)
                return True
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def prior(out: Path, repo: Path, last: Path | None = None) -> Path:
    """The feed a build reads its older points from: the later written of `out` and the kept copy, the copy seeded
    from git when neither is there. The path returned may not exist: a build then starts with no older points."""
    last = last or LAST
    if not out.is_file() and not last.is_file():
        seed_from_git(repo, last)
    return later(out, last) or last


def later(*paths: Path) -> Path | None:
    # why: a worktree's copy placed for a preview is older than the copy the main checkout's next build keeps
    found = [path for path in paths if path.is_file()]
    return max(found, key=lambda path: path.stat().st_mtime) if found else None


def newest(portal: Path, last: Path | None = None) -> Path | None:
    # why: the checkout's own feed (the main checkout's is rebuilt after each landing) or the kept copy
    return later(portal / REL, last or LAST)


def place(dest: Path, portal: Path, last: Path | None = None) -> str:
    """Copy the newest feed to `dest`/REL; one line saying what was done."""
    last = last or LAST
    src = newest(portal, last)
    if src is None:
        return f"build-times feed: none here (no {portal / REL}, no {last}); the site keeps its copy"
    out = dest / REL
    if src.resolve() == out.resolve():
        return f"build-times feed: {out} is the newest"
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, out)  # why: copy2 keeps the time it was written, which newest() compares
    return f"build-times feed: copied from {src}"


def main() -> int:
    # why: make site-data: the local preview's admin build-times page reads the feed from www/
    print(place(PORTAL, PORTAL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
