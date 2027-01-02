#!/usr/bin/env hart-python
"""The last build-times feed, kept outside git: archive/history/wiki/projects/timings.md.

The feed (www/admin/data/build-times.json) is gitignored and rebuilt in the main checkout every hour. Its
older points come from the feed before it, so each build also keeps a copy here (LAST). A checkout without the feed
file (a worktree, or the main checkout just after a merge removed it) reads that copy instead. The site build and the
local preview place the newest feed into their tree with place().
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import build_times_views

PORTAL = Path(__file__).resolve().parents[1]  # www/
REL = Path("admin/data/build-times.json")  # its path in the site
TRACKED = "www/admin/data/build-times.json"  # its path in the repo, committed until 2026-12-25
CACHE = Path(os.environ.get("HART_BUILD_TIMES_CACHE") or Path.home() / ".cache" / "hart" / "build-times")
LAST = CACHE / "last-feed.json"


class FeedError(Exception):
    """A feed file is there but no feed could be read from it or from git."""


def write_whole(path: Path, text: str) -> None:
    # why: written to a temp file of its own in the same folder, then renamed, so a reader never sees half a feed
    # and two builds at once never write the same temp file
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp, 0o644)  # why: mkstemp makes it owner-only; the site build copies the feed for the web server
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def keep(text: str, last: Path | None = None) -> None:
    write_whole(last or LAST, text)


def parsed(text: str) -> dict | None:
    # why: a feed is a JSON object with a "series" list, each with its points; anything else gives no older points
    try:
        data = json.loads(text)
        return data if all(isinstance(s["points"], list) and s["id"] for s in data["series"]) else None
    except (ValueError, KeyError, TypeError):
        return None


def read_feed(path: Path) -> dict | None:
    try:
        return parsed(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None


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
            if shown.returncode == 0 and parsed(shown.stdout):
                keep(shown.stdout, last)
                return True
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def prior(out: Path, repo: Path, last: Path | None = None) -> dict:
    """The feed a build takes its older points from: the later written of `out` and the kept copy that reads as a feed,
    the copy seeded from git when neither does; {} when there is none anywhere. FeedError when a file is there, none
    reads as a feed and git has none either."""
    last = last or LAST
    there = sorted((p for p in (out, last) if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in there:
        if feed := read_feed(path):
            return feed
    if seed_from_git(repo, last) and (feed := read_feed(last)):
        return feed
    if there:
        raise FeedError(
            f"no build-times feed could be read from {' or '.join(map(str, there))}, and git has no committed feed to "
            "start from; the feed was not rebuilt, so its older points are not lost. Fix or remove the file, then build "
            "again."
        )
    return {}


def later(*paths: Path) -> Path | None:
    # why: a worktree's copy placed for a preview is older than the copy the main checkout's next build keeps
    found = [path for path in paths if path.is_file()]
    return max(found, key=lambda path: path.stat().st_mtime) if found else None


def newest(portal: Path, last: Path | None = None) -> Path | None:
    # why: the checkout's own feed (the main checkout's is rebuilt after each landing) or the kept copy
    return later(portal / REL, last or LAST)


def place(dest: Path, portal: Path, last: Path | None = None) -> str:
    """Put the newest feed's page files (build_times_views) in `dest`; one line saying what was done. The checkout's own
    build-times.json stays whole, as it holds the older points."""
    last = last or LAST
    src = newest(portal, last)
    if src is None:
        return f"build-times feed: none here (no {portal / REL}, no {last}); the site keeps its copy"
    out = dest / REL
    same = src.resolve() == out.resolve()
    own = dest.resolve() == portal.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if own and not same:
        shutil.copy2(src, out)  # why: copy2 keeps the time it was written, which newest() compares
    feed = read_feed(src)
    if feed and "built" in feed:
        for name, data in build_times_views.views(feed).items():
            if name != build_times_views.PAGE or not own:
                write_whole(out.with_name(name), build_times_views.text(data))
    elif not own and not same:
        shutil.copy2(src, out)
    return f"build-times feed: {out} is the newest" if same else f"build-times feed: copied from {src}"


def main() -> int:
    # why: make site-data: the local preview's admin build-times page reads the feed from www/
    print(place(PORTAL, PORTAL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
