"""Page measurements kept by what each page serves and loads, for ux_measure.py: wiki/projects/ux-eight.md."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, TypedDict

import ux_cdp
import ux_contrast
import ux_page

# why: a picture, film or font is compared by HEAD validators, not downloaded; a same-size swap in one second is missed

BY_HEAD = {"Image", "Media", "Font"}
STALE_DAYS = 14


class Entry(TypedDict):
    path: str
    html: str
    deps: dict[str, str]
    page: dict[str, Any]


def measure_version(rubric: Mapping[str, Any]) -> str:
    digest = hashlib.sha1(usedforsecurity=False)
    for path in (Path(ux_page.__file__), Path(ux_cdp.__file__), Path(ux_contrast.__file__), ux_page.PROBE):
        digest.update(path.read_bytes())
    digest.update(json.dumps({"run": rubric["run"], "axe": rubric["axe"]}, sort_keys=True).encode())
    return digest.hexdigest()[:12]


def _open(url: str, method: str) -> tuple[int, bytes, dict[str, str]] | None:
    req = urllib.request.Request(url, method=method, headers={"User-Agent": ux_page.AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            heads = {k.lower(): v for k, v in r.headers.items()}
            return int(r.status), r.read() if method == "GET" else b"", heads
    except urllib.error.HTTPError as err:
        return int(err.code), b"", {k.lower(): v for k, v in (err.headers.items() if err.headers else [])}
    except (OSError, urllib.error.URLError, ValueError):
        return None


def served(url: str) -> tuple[int, bytes] | None:
    # why: ux_facts.py reads the pages it checks with the measurer's own GET (same visitor agent and timeout)
    got = _open(url, "GET")
    return None if got is None else (got[0], got[1])


def body_digest(url: str) -> str | None:
    got = _open(url, "GET")
    if got is None or not 200 <= got[0] < 300:
        return None
    return hashlib.sha1(got[1], usedforsecurity=False).hexdigest()


def token(url: str, kind: str) -> str | None:
    if kind in BY_HEAD:
        got = _open(url, "HEAD")
        if got is not None:
            seen = [got[2].get(h) or "" for h in ("etag", "last-modified", "content-length")]
            if seen[0] or (seen[1] and seen[2]):
                return f"{got[0]} head {' '.join(seen)}"
    got = _open(url, "GET")
    if got is None:
        return None
    return f"{got[0]} {hashlib.sha1(got[1], usedforsecurity=False).hexdigest()}"


def tokens(wanted: Mapping[str, str], workers: int) -> dict[str, str | None]:
    todo = sorted(wanted)
    with ThreadPoolExecutor(workers) as pool:
        return dict(zip(todo, pool.map(lambda u: token(u, wanted[u]), todo), strict=True))


def html_digests(base: str, paths: Iterable[str], workers: int) -> dict[str, str | None]:
    todo = sorted(set(paths))
    with ThreadPoolExecutor(workers) as pool:
        return dict(zip(todo, pool.map(lambda p: body_digest(base.rstrip("/") + p), todo), strict=True))


def site_key(html: Mapping[str, str | None], deps: Mapping[str, Mapping[str, str]]) -> str | None:
    if any(v is None for v in html.values()):
        return None
    digest = hashlib.sha1(usedforsecurity=False)
    for path in sorted(html):
        got = deps.get(path, {})
        digest.update(json.dumps([path, html[path], sorted(got.items())]).encode())
    return digest.hexdigest()[:12]


class Store:
    def __init__(self, folder: Path, base: str) -> None:
        self.folder = folder
        self.base = base.rstrip("/")

    def file(self, path: str) -> Path:
        return self.folder / (
            hashlib.sha1((self.base + path).encode(), usedforsecurity=False).hexdigest()[:20] + ".json"
        )

    def load(self, path: str) -> Entry | None:
        try:
            got = json.loads(self.file(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        shape = isinstance(got, dict) and got.get("path") == path and isinstance(got.get("html"), str)
        if not (shape and isinstance(got.get("page"), dict) and isinstance(got.get("deps"), dict)):
            return None
        return got if all(isinstance(t, str) for t in got["deps"].values()) else None

    def prune(self, days: float = STALE_DAYS) -> list[Path]:
        # why: another worktree's code may still use another version's folder, so only one idle for `days` goes
        end = time.time() - days * 86400
        old = [d for d in self.folder.parent.glob("*") if d.is_dir() and d != self.folder and d.stat().st_mtime < end]
        for d in old:
            shutil.rmtree(d, ignore_errors=True)
        return old

    def save(self, entry: Entry) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        out = self.file(entry["path"])
        tmp = out.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(entry, sort_keys=True), encoding="utf-8")
        tmp.replace(out)


def reusable(
    store: Store, html: Mapping[str, str | None], workers: int
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]]]:
    kept: dict[str, Entry] = {}
    for path, digest in html.items():
        entry = store.load(path) if digest else None
        if entry is not None and entry["html"] == digest:
            kept[path] = entry
    # why: a token taken by HEAD is checked by HEAD again; one taken by GET (no validators) falls back to GET again
    wanted = {u: "Image" if " head " in t else "Other" for e in kept.values() for u, t in e["deps"].items()}
    now = tokens(wanted, workers)
    same = {p: e for p, e in kept.items() if all(now.get(u) == t for u, t in e["deps"].items())}
    return {p: e["page"] for p, e in same.items()}, {p: e["deps"] for p, e in same.items()}
