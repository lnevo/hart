#!/usr/bin/env hart-python
"""Status portal PRs by date: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import gh_gate

Run = Callable[..., Any]
CACHE = Path.home() / ".cache" / "hart" / "status" / "prs-cache.json"
REPO_SLUG = "lnevo/hart"
FIELDS = (
    "number,title,state,headRefName,createdAt,updatedAt,mergedAt,closedAt,url,isDraft,body,statusCheckRollup,headRefOid"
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


def read(run: Run, now: datetime, days: int, cwd: str, path: Path = CACHE) -> list[dict[str, Any]] | None:
    since = datetime.combine((now.astimezone(UTC) - timedelta(days=days)).date(), datetime.min.time())
    since = since.replace(tzinfo=UTC)
    cache = load_cache(path)
    try:
        warm = str(cache["since"]) <= stamp(since) and isinstance(cache["prs"], list)
        start = max(since, datetime.fromisoformat(str(cache["at"])) - OVERLAP) if warm else since
    except (KeyError, TypeError, ValueError):
        warm, start = False, since
    open_prs = gh_list(run, ["--state", "open", "--limit", str(SEARCH_CAP)], cwd)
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
    # why: an open PR missing from the open list closed; its new state comes from the search or the next run
    by_number = {n: p for n, p in by_number.items() if p.get("state") != "OPEN"}
    by_number.update({int(p["number"]): p for p in open_prs})
    cut = stamp(since)
    kept = [p for p in by_number.values() if p.get("state") == "OPEN" or str(p.get("updatedAt") or "") >= cut]
    done = [p for p in kept if p.get("state") != "OPEN"]
    save_cache(path, {"since": cut, "at": now.isoformat(timespec="seconds"), "prs": done})
    return sorted(kept, key=lambda p: int(p["number"]), reverse=True)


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
