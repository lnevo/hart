#!/usr/bin/env hart-python
"""Status portal PRs by date: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import gh_gate

Run = Callable[..., Any]
CACHE = Path.home() / ".cache" / "hart" / "status" / "prs-cache.json"
REPO_SLUG = "lnevo/hart"
FIELDS = (
    "number,title,state,headRefName,createdAt,updatedAt,mergedAt,closedAt,url,isDraft,body,statusCheckRollup,headRefOid,"
    "isCrossRepository,labels,mergeable,additions,deletions"
)
SEARCH_CAP = 1000  # why: GitHub's search API answers at most this many results per query
RAW = "Accept: application/vnd.github.raw"
OID = re.compile(r"[0-9a-f]{40}")
PAGE_PATH = re.compile(r"wiki/projects/[a-z0-9][\w-]*\.md")
OVERLAP = timedelta(hours=1)  # why: GitHub's search index can trail a PR's update by some minutes


def stamp(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class PrListError(RuntimeError):
    pass


def pr_list(
    *args: str, fields: str, cwd: str | Path | None = None, timeout: float = 90, run: Run | None = None
) -> list[Any]:
    # why: the factory's one reader of gh pr list; PrListError says why GitHub gave no list
    try:
        done = (run or gh_gate.run)(
            ["gh", "pr", "list", *args, "--json", fields],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            cwd=cwd,
        )
        code, err, out = done.returncode, done.stderr, done.stdout
    except subprocess.CalledProcessError as e:
        code, err, out = e.returncode, e.stderr, ""
    except (OSError, subprocess.SubprocessError) as e:
        raise PrListError(f"gh pr list failed: {e}") from e
    if code != 0:
        raise PrListError(f"gh pr list exit {code}: {(err or '').strip()[:300]}")
    # why: gh prints [] for no PRs, so empty output is a failed read; callers would close a lane whose PR is missing
    if not (out or "").strip():
        raise PrListError("gh pr list gave no output")
    try:
        prs = json.loads(out)
    except ValueError as e:
        raise PrListError(f"gh pr list failed: {e}") from e
    if not isinstance(prs, list):
        raise PrListError("gh pr list gave no list")
    return prs


def gh_list(run: Run, args: list[str], cwd: str) -> list[dict[str, Any]] | None:
    # why: None on failure, the reason on stderr, which cron keeps in its log
    try:
        return pr_list("--repo", REPO_SLUG, *args, fields=FIELDS, cwd=cwd, run=run)
    except PrListError as e:
        print(f"work: {e}", file=sys.stderr)
        return None


def searches(start: datetime, now: datetime) -> list[str]:
    if now - start <= timedelta(days=1):
        return [f"updated:>={stamp(start)}"]
    first, last = start.astimezone(UTC).date(), now.astimezone(UTC).date()
    # why: oldest day first, so a PR updated during the run moves into a day still to be read
    return [f"updated:{first + timedelta(days=i)}" for i in range((last - first).days + 1)]


def load_cache(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_cache(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        print(f"work: PR cache not written: {e}", file=sys.stderr)


FRESH = timedelta(minutes=5)  # why: the portal's cron refreshes the cache every minute
FULL_OPEN_EVERY = timedelta(minutes=30)  # why: a PR deleted or moved changes no search result; a full list drops it
VIEW_FIELDS = FIELDS


def open_from_cache(cache: dict[str, Any], now: datetime) -> list[dict[str, Any]] | None:
    try:
        full = datetime.fromisoformat(str(cache["open_at"]))
        if not isinstance(cache["open"], list) or not timedelta(0) <= now - full < FULL_OPEN_EVERY:
            return None
        return [p for p in cache["open"] if isinstance(p, dict)]
    except (KeyError, TypeError, ValueError):
        return None


def checks_running(pr: dict[str, Any]) -> bool:
    # why: no check yet, or one not finished; GitHub may not change updatedAt when a check finishes
    rollup = pr.get("statusCheckRollup") or []
    return not rollup or any(c.get("status") not in (None, "COMPLETED") or c.get("state") == "PENDING" for c in rollup)


def view(run: Run, number: int, cwd: str) -> dict[str, Any] | None:
    try:
        done = run(
            ["gh", "pr", "view", str(number), "--repo", REPO_SLUG, "--json", VIEW_FIELDS],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            cwd=cwd,
        )
        pr = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        print(f"work: gh pr view {number} failed: {e}", file=sys.stderr)
        return None
    return pr if isinstance(pr, dict) else None


def refreshed_open(
    run: Run, cwd: str, cached_open: list[dict[str, Any]], found: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    # why: an open PR the search returned is current; one whose checks are running is read again, side by side
    numbers = [int(p["number"]) for p in cached_open]
    open_now = {n: found.get(n, p) for n, p in zip(numbers, cached_open, strict=True)}
    open_now.update({n: p for n, p in found.items() if p.get("state") == "OPEN"})
    stale = [n for n, p in open_now.items() if n not in found and checks_running(p)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        views = zip(stale, pool.map(lambda n: view(run, n, cwd), stale), strict=True)
        open_now.update({n: pr for n, pr in views if pr is not None})
    return [p for p in open_now.values() if p.get("state") == "OPEN"]


def read(run: Run, now: datetime, days: int, cwd: str, path: Path = CACHE) -> list[dict[str, Any]] | None:
    since = datetime.combine((now.astimezone(UTC) - timedelta(days=days)).date(), datetime.min.time())
    since = since.replace(tzinfo=UTC)
    cache = load_cache(path)
    try:
        warm = str(cache["since"]) <= stamp(since) and isinstance(cache["prs"], list)
        start = max(since, datetime.fromisoformat(str(cache["at"])) - OVERLAP) if warm else since
    except (KeyError, TypeError, ValueError):
        warm, start = False, since
    # why: cached open PRs (read in full under FULL_OPEN_EVERY ago) are moved on by the search and by a re-read of those whose checks run
    cached_open = open_from_cache(cache, now) if warm else None
    open_prs = (
        cached_open if cached_open is not None else gh_list(run, ["--state", "open", "--limit", str(SEARCH_CAP)], cwd)
    )
    if open_prs is None:
        return None
    by_number = {int(p["number"]): p for p in cache["prs"] if isinstance(p, dict)} if warm else {}
    for term in searches(start, now):
        found = gh_list(run, ["--state", "all", "--search", term, "--limit", str(SEARCH_CAP)], cwd)
        if found is None:
            return None
        if len(found) >= SEARCH_CAP:
            print(f"work: gh search {term!r} hit {SEARCH_CAP} results; older PRs in it are not read", file=sys.stderr)
        by_number.update({int(p["number"]): p for p in found})
    if cached_open is not None:
        open_prs = refreshed_open(run, cwd, cached_open, by_number)
    # why: an open PR missing from the open list closed; its new state comes from the search or the next run
    by_number = {n: p for n, p in by_number.items() if p.get("state") != "OPEN"}
    by_number.update({int(p["number"]): p for p in open_prs})
    cut = stamp(since)
    kept = [p for p in by_number.values() if p.get("state") == "OPEN" or str(p.get("updatedAt") or "") >= cut]
    done = [p for p in kept if p.get("state") != "OPEN"]
    full_at = str(cache.get("open_at")) if cached_open is not None else now.isoformat(timespec="seconds")
    save_cache(
        path,
        {"since": cut, "at": now.isoformat(timespec="seconds"), "prs": done, "open": open_prs, "open_at": full_at},
    )
    return sorted(kept, key=lambda p: int(p["number"]), reverse=True)


def cached(now: datetime, path: Path = CACHE) -> list[dict[str, Any]] | None:
    """The PRs the portal's cron saved in the last FRESH, with no network call; None when there are none."""
    cache = load_cache(path)
    try:
        fresh = timedelta(0) <= now - datetime.fromisoformat(str(cache.get("at"))) <= FRESH
        return [p for p in [*cache["open"], *cache["prs"]] if isinstance(p, dict) and "number" in p] if fresh else None
    except (KeyError, TypeError, ValueError):
        return None


def latest(now: datetime, days: int, cwd: str, run: Run = gh_gate.run, path: Path = CACHE) -> list[Any] | None:
    found = cached(now, path)
    return read(run, now, days, cwd, path) if found is None else found


def page_reader(cwd: str, run: Run = gh_gate.run) -> Callable[[str, str], str]:
    # why: lane F13: a project page that exists only in an open PR, read at the PR's head; "" when gh cannot answer
    def page_at(path: str, oid: str) -> str:
        if not OID.fullmatch(oid) or not PAGE_PATH.fullmatch(path):
            return ""
        try:
            return str(
                run(
                    ["gh", "api", "-H", RAW, f"repos/{REPO_SLUG}/contents/{path}?ref={oid}"],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=30,
                    cwd=cwd,
                ).stdout
            )
        except subprocess.CalledProcessError as e:
            print(f"work: {path} at {oid[:12]} not read (gh exit {e.returncode})", file=sys.stderr)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"work: {path} at {oid[:12]} not read: {e}", file=sys.stderr)
        return ""

    return page_at
