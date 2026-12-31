"""Code and test lines at the end of each day and at main's tip, for the build-times feed."""

from __future__ import annotations

import json
import re
import subprocess
from datetime import date, timedelta
from pathlib import Path

from build_times_last import write_whole
from build_times_waits import earlier

FIRST_DAY = date(2026, 12, 23)
REF = "origin/main"  # why: the main checkout can be behind it; the feed does not fetch
CACHE_NAME = "code-size.json"  # why: counts by commit, so a finished day is counted once
CODE = re.compile(r"\.(py|sh|js|php|mk)$|(^|/)Makefile$")
LEFT_OUT = re.compile(r"^(archive|external|private)/|/vendor/|node_modules|\.min\.js$")
FACTORY = re.compile(r"factory/|\.claude/|\.github/|Makefile$")
TESTS = re.compile(r"/tests/|/test_|_test\.js$|_test\.py$|/fixtures/")


def git(repo: Path, *args: str, feed: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], cwd=repo, input=feed, capture_output=True, check=True, timeout=120).stdout


def count(repo: Path, sha: str) -> dict[str, int]:
    files = []
    for entry in git(repo, "ls-tree", "-r", "-z", sha).split(b"\0")[:-1]:
        meta, name = entry.split(b"\t", 1)
        _mode, kind, blob = meta.split()
        path = name.decode(errors="replace")
        if kind == b"blob" and CODE.search(path) and not LEFT_OUT.search(path):
            files.append((blob, path))
    data = git(repo, "cat-file", "--batch", feed=b"".join(blob + b"\n" for blob, _ in files))
    found = dict.fromkeys(("factory_code", "factory_tests", "railroad_code", "railroad_tests"), 0)
    at = 0
    for _blob, path in files:
        start = data.index(b"\n", at) + 1
        size = int(data[at:start].split()[2])
        area = "factory" if FACTORY.match(path) else "railroad"
        found[f"{area}_{'tests' if TESTS.search(path) else 'code'}"] += data.count(b"\n", start, start + size)
        at = start + size + 1
    return found


def code_size(repo: Path, cache_dir: Path, out: Path, today: date | None = None) -> dict | None:
    # why: any git or cache fault keeps the last feed's block, never fails the feed
    store = cache_dir / CACHE_NAME
    try:
        counts = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        counts = {}

    def counted(sha: str) -> dict[str, int]:
        if sha not in counts:
            counts[sha] = count(repo, sha)
        return counts[sha]

    try:
        tip = git(repo, "rev-parse", REF).decode().strip()
        days, day = [], FIRST_DAY
        while day < (today or date.today()):
            sha = git(repo, "rev-list", "-1", f"--before={day} 23:59:59", tip).decode().strip()
            if sha:
                days.append({"day": day.isoformat(), **counted(sha)})
            day += timedelta(days=1)
        found = {"days": days, "current": counted(tip)}
        cache_dir.mkdir(parents=True, exist_ok=True)
        write_whole(store, json.dumps(counts, separators=(",", ":")) + "\n")
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return earlier(out, "code_size")
    return found
