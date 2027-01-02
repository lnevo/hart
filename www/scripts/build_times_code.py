"""Code and test lines and files at the end of each day and at main's tip, for the build-times feed."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

from build_times_last import write_whole
from build_times_topics import area_of, topic_of

FIRST_DAY = date(2026, 12, 23)
REF = "origin/main"  # why: the main checkout can be behind it; the feed does not fetch
CACHE_NAME = "code-size.json"  # why: counts by commit, so a finished day is counted once
CODE = re.compile(r"\.(py|sh|js|mjs|ts|php|mk|html|css|astro)$|(^|/)Makefile$")
# why: the HTML under docs/, build/files/ and sheets/ is printed documents, mostly written by a script
LEFT_OUT = re.compile(
    r"^(archive|external|private)/|/vendor/|node_modules|\.min\.js$"
    r"|^(docs|www/docs|www/build/files|www/scripts/sheets)/.*\.html$"
)
FACTORY = re.compile(r"factory/|\.claude/|\.github/|Makefile$")
TESTS = re.compile(r"/tests/|/test_|_test\.js$|_test\.py$|/fixtures/")

KINDS = ["factory_code", "factory_tests", "railroad_code", "railroad_tests"]


def git(repo: Path, *args: str, feed: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], cwd=repo, input=feed, capture_output=True, check=True, timeout=120).stdout


@lru_cache(maxsize=1)  # why: the tip is read once for its counts and its files
def code_rows(repo: Path, sha: str) -> list[tuple[str, int, str]]:
    # why: each code file as path, lines and its kind, a key of KINDS
    files = []
    for entry in git(repo, "ls-tree", "-r", "-z", sha).split(b"\0")[:-1]:
        meta, name = entry.split(b"\t", 1)
        _mode, kind, blob = meta.split()
        path = name.decode(errors="replace")
        if kind == b"blob" and CODE.search(path) and not LEFT_OUT.search(path):
            files.append((blob, path))
    data = git(repo, "cat-file", "--batch", feed=b"".join(blob + b"\n" for blob, _ in files))
    rows = []
    at = 0
    for _blob, path in files:
        start = data.index(b"\n", at) + 1
        size = int(data[at:start].split()[2])
        side = "factory" if FACTORY.match(path) else "railroad"
        kind = f"{side}_{'tests' if TESTS.search(path) else 'code'}"
        rows.append((path, data.count(b"\n", start, start + size), kind))
        at = start + size + 1
    return rows


def count(repo: Path, sha: str) -> dict:
    # why: lines by kind, "files" the number of files by kind, and "parts" both for each area and topic:
    # the lines in the order of KINDS, then the files
    found, files = dict.fromkeys(KINDS, 0), dict.fromkeys(KINDS, 0)
    parts: dict[str, dict[str, list[int]]] = {}
    for path, lines, kind in code_rows(repo, sha):
        found[kind] += lines
        files[kind] += 1
        area, at = area_of(path), KINDS.index(kind)
        part = parts.setdefault(area, {}).setdefault(topic_of(path, area), [0] * 2 * len(KINDS))
        part[at] += lines
        part[at + len(KINDS)] += 1
    return {**found, "files": files, "parts": parts}


def rules() -> str:
    # why: a change to what is counted, or to an area or topic, counts every day again
    here = Path(__file__).resolve().parent
    names = ("build_times_code.py", "build_times_topics.py")
    return hashlib.sha256(b"".join((here / name).read_bytes() for name in names)).hexdigest()


def code_files(repo: Path, previous: dict | None) -> dict | None:
    # why: every code file at main's tip under its area and topic, for the Code Size page: [path, lines, index in kinds]
    try:
        tip = git(repo, "rev-parse", REF).decode().strip()
        areas: dict[str, dict[str, list]] = {}
        for path, lines, kind in code_rows(repo, tip):
            area = area_of(path)
            areas.setdefault(area, {}).setdefault(topic_of(path, area), []).append([path, lines, KINDS.index(kind)])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return previous
    return {"commit": tip, "kinds": KINDS, "areas": areas}


def code_size(repo: Path, cache_dir: Path, previous: dict | None) -> dict | None:
    # why: any git or cache fault keeps the last feed's block, never fails the feed
    store = cache_dir / CACHE_NAME
    try:
        kept = json.loads(store.read_text(encoding="utf-8"))
        counts = kept["counts"] if kept.get("rules") == rules() else {}
    except (OSError, ValueError, KeyError):
        counts = {}

    def counted(sha: str) -> dict:
        if sha not in counts:
            counts[sha] = count(repo, sha)
        return counts[sha]

    try:
        tip = git(repo, "rev-parse", REF).decode().strip()
        log = git(repo, "log", "--format=%ct %H", f"--since={FIRST_DAY} 00:00:00", tip).decode().splitlines()
        commits = [(int(at), sha) for at, sha in map(str.split, log)]
        days, day = [], FIRST_DAY
        while day < date.today():
            end = datetime.combine(day, time(23, 59, 59)).timestamp()
            if sha := next((sha for at, sha in commits if at <= end), None):
                days.append({"day": day.isoformat(), **counted(sha)})
            day += timedelta(days=1)
        found = {"days": days, "current": counted(tip)}
        cache_dir.mkdir(parents=True, exist_ok=True)
        write_whole(store, json.dumps({"rules": rules(), "counts": counts}, separators=(",", ":")) + "\n")
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return previous
    return found
