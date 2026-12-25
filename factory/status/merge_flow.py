#!/usr/bin/env hart-python
"""Merged PRs on the portal: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

Run = Callable[..., Any]
CACHE = Path.home() / ".cache" / "hart" / "status" / "github-cache.json"
REPO_SLUG = "lnevo/hart"
REFRESH_DAYS = 1  # why: a PR merged just before midnight is read again the next day
# why: the cron builds every minute; the merged list counts per day, so reading GitHub at most every 5 minutes is enough
TTL = 5 * 60


def _gh(run: Run, args: list[str]) -> list[dict[str, Any]] | None:
    try:
        out = run(["gh", *args], capture_output=True, text=True, check=True, timeout=90).stdout
        data = json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        print(f"merge_flow: gh {args[0]} {args[1]} failed: {e}", file=sys.stderr)
        return None
    return data if isinstance(data, list) else None


def fetch_merged(run: Run, day: date) -> list[dict[str, Any]] | None:
    return _gh(
        run,
        [
            *("pr", "list", "--repo", REPO_SLUG, "--state", "merged", "--search", f"merged:{day.isoformat()}"),
            *("--limit", "1000", "--json", "number,title,headRefName,mergedAt,url,mergeCommit"),
        ],
    )


def load_cache(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def kept(merged: list[dict[str, Any]], since: date) -> tuple[list[dict[str, Any]], bool]:
    keep_from = since.isoformat()
    return [p for p in merged if (p.get("mergedAt") or "")[:10] >= keep_from], True


Flow = tuple[list[dict[str, Any]], bool]


def github(run: Run, today: date, days: int, path: Path = CACHE, now: float | None = None) -> Flow:
    return github_with(run, (today, days), None, path, now)


def github_with(
    run: Run, window_days: tuple[date, int], local: list[dict[str, Any]] | None, path: Path, now: float | None
) -> Flow:
    # why: `local` is the merged PRs read from git; given, no merged-PR search is made and the cache keeps none
    today, days = window_days
    since = today - timedelta(days=days)
    cache = load_cache(path)
    warm = cache.get("since") and cache["since"] <= since.isoformat()
    stamp = time.time() if now is None else now
    read_at = cache.get("read_at")
    fresh = isinstance(read_at, (int, float)) and 0 <= stamp - read_at < TTL and cache.get("today") == today.isoformat()
    if warm and fresh:
        return kept(local if local is not None else cache.get("merged", []), since)
    window = today - timedelta(days=REFRESH_DAYS) if warm else since
    merged: list[dict[str, Any]] = []
    ok = True
    # why: GitHub's search answers at most 1000 results, so each day is its own call; the merges come from git when given
    if local is None:
        for i in range((today - window).days + 1):
            m = fetch_merged(run, window + timedelta(days=i))
            ok = ok and m is not None
            merged += m or []
    by_pr = {str(p["number"]): p for p in cache.get("merged", [])} if warm and local is None else {}
    by_pr.update({str(p["number"]): p for p in (local if local is not None else merged)})
    m, _ok = kept(list(by_pr.values()), since)
    if ok:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            body = {"since": since.isoformat(), "today": today.isoformat(), "read_at": stamp, "merged": m}
            tmp.write_text(json.dumps(body), encoding="utf-8")
            tmp.replace(path)
        except OSError as e:
            print(f"merge_flow: cache not written: {e}", file=sys.stderr)
    return m, ok


def local(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().isoformat(timespec="seconds")


def merge_record(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "number": p["number"],
        "title": p["title"],
        "branch": p["headRefName"],
        "at": local(p["mergedAt"]),
        "url": p["url"],
    }


def build(merged_raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted((merge_record(p) for p in merged_raw if p.get("mergedAt")), key=lambda m: m["at"], reverse=True)
