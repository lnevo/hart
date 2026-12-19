#!/usr/bin/env hart-python
"""Clean merges on the portal: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any, Literal, TypedDict

Run = Callable[..., Any]
Kind = Literal["main", "collision", "repeat", "tooling", "stuck"]
KINDS: tuple[Kind, ...] = ("main", "collision", "repeat", "tooling", "stuck")
CACHE = Path.home() / ".cache" / "hart" / "status" / "github-cache.json"
REPO_SLUG = "lnevo/hart"
STUCK_RUN = 3
REAL_SESSION = 8
STUCK_GAP = timedelta(minutes=30)
REPEAT_STOP_GAP = timedelta(minutes=15)  # why: land events before the head was logged; a fix takes longer than this
BREAKS_SHOWN = 60
REFRESH_DAYS = 1  # why: a PR merged just before midnight, or a run finished late, is read again the next day
# why: the cron builds every minute; the merge chart counts per day, so reading GitHub at most every 5 minutes is enough
TTL = 5 * 60

# why: a make land STOP that matches none of these is routine (a review line, a passed ETA), not a break
LAND_KINDS: tuple[tuple[Kind, re.Pattern[str]], ...] = (
    ("collision", re.compile(r"conflicts with main|expected head oid does not match", re.I)),
    ("repeat", re.compile(r"`check` on ([0-9a-f]{7,40}) ended failure", re.I)),
    (
        "tooling",
        re.compile(r"gh pr \w+ failed|GraphQL|internet connection|no `check` check .* registered|signal", re.I),
    ),
)
LAND_START = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) make land PR=(\d+)\b")
REVERT = re.compile(r"^revert\b", re.I)


class DayRow(TypedDict):
    day: str
    merges: int
    clean: int
    broken: int  # why: merges a break touched; merges - clean
    friction: int  # why: CM-1's friction events logged that day, counted only
    breaks: dict[Kind, int]
    broken_by: dict[Kind, int]  # why: broken merges by the kind of the first break that touched each; sums to broken
    median_min: (
        int | None
    )  # why: median minutes from make land to merged, for the PRs merged that day through make land


@dataclass(frozen=True)
class Break:
    at: str
    kind: Kind
    text: str
    pr: int | None = None
    branch: str = ""
    url: str = ""
    key: str = ""  # why: the same failed check seen by CI and by make land is one break
    failure: bool = False  # why: a PR's first failed check is the designed test loop, not a break
    rule: str = ""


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


def fetch_runs(run: Run, day: date | str) -> list[dict[str, Any]] | None:
    # why: a day, or a `>=` stamp for the runs created since the last read
    return _gh(
        run,
        [
            *("run", "list", "--repo", REPO_SLUG, "--workflow", "check.yml", "--created", str(day)),
            *(
                "--limit",
                "1000",
                "--json",
                "databaseId,conclusion,status,attempt,event,headBranch,headSha,createdAt,url",
            ),
        ],
    )


def load_cache(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def kept(
    merged: list[dict[str, Any]], runs: list[dict[str, Any]], since: date
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    keep_from = since.isoformat()
    m = [p for p in merged if (p.get("mergedAt") or "")[:10] >= keep_from]
    r = [x for x in runs if (x.get("createdAt") or "")[:10] >= keep_from]
    return m, r, True


Flow = tuple[list[dict[str, Any]], list[dict[str, Any]], bool]


def runs_from(cache: dict[str, Any]) -> str:
    # why: GitHub keeps createdAt when a run is re-run, so a finished run is read again for REFRESH_DAYS; the start is
    # midnight UTC of that day, or the oldest cached run still running, whichever is earlier
    last = datetime.fromtimestamp(float(cache["read_at"]), UTC)
    midnight = (last - timedelta(days=REFRESH_DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)
    start = min(last - timedelta(hours=1), midnight)
    for r in cache.get("runs", []):
        if r.get("status") != "completed" and r.get("createdAt"):
            start = min(start, datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")))
    return start.strftime("%Y-%m-%dT%H:%M:%SZ")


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
        return kept(local if local is not None else cache.get("merged", []), cache.get("runs", []), since)
    window = today - timedelta(days=REFRESH_DAYS) if warm else since
    merged: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    ok = True
    # why: GitHub's search answers at most 1000 results, so each day is its own call; the merges come from git when given
    days_read: list[Any] = [window + timedelta(days=i) for i in range((today - window).days + 1)]
    if warm and local is not None and isinstance(read_at, (int, float)):
        days_read = [f">={runs_from(cache)}"]  # why: one call for the runs created since the last read
    for day in days_read:
        m = fetch_merged(run, day) if isinstance(day, date) and local is None else []
        r = fetch_runs(run, day)
        ok = ok and m is not None and r is not None
        merged += m or []
        runs += r or []
    by_pr = {str(p["number"]): p for p in cache.get("merged", [])} if warm and local is None else {}
    by_run = {str(r["databaseId"]): r for r in cache.get("runs", [])} if warm else {}
    by_pr.update({str(p["number"]): p for p in (local if local is not None else merged)})
    by_run.update({str(r["databaseId"]): r for r in runs})
    m, r, _ok = kept(list(by_pr.values()), list(by_run.values()), since)
    if ok:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            body = {"since": since.isoformat(), "today": today.isoformat(), "read_at": stamp, "merged": m, "runs": r}
            tmp.write_text(json.dumps(body), encoding="utf-8")
            tmp.replace(path)
        except OSError as e:
            print(f"merge_flow: cache not written: {e}", file=sys.stderr)
    return m, r, ok


def local(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().isoformat(timespec="seconds")


def same_stop(e: dict[str, Any], prev: dict[str, Any] | None) -> bool:
    if prev is None or e.get("head") != prev.get("head"):
        return False
    gap = datetime.fromisoformat(e["at"]) - datetime.fromisoformat(prev["at"])
    return bool(e.get("head")) or gap <= REPEAT_STOP_GAP


def land_breaks(evs: Iterable[dict[str, Any]]) -> list[Break]:
    out = []
    last: dict[Any, dict[str, Any]] = {}
    for e in sorted(evs, key=lambda e: datetime.fromisoformat(e["at"])):
        text = str(e.get("text", ""))
        if e.get("kind") not in ("land", "merge") or not text.startswith("STOP"):
            continue
        for kind, pat in LAND_KINDS:
            m = pat.search(text)
            if not m:
                continue
            if kind == "collision":
                if same_stop(e, last.get(e.get("pr"))):
                    break
                last[e.get("pr")] = e
            key = f"repeat:{m.group(1)[:12]}" if kind == "repeat" else ""
            out.append(Break(e["at"], kind, text[:200], pr=e.get("pr"), key=key, failure=kind == "repeat"))
            break
    return out


BOX_DOWN = 3  # why: win_run.sh's exit when the box was not used; it ran no code, so it broke nothing


def remote_breaks(evs: Iterable[dict[str, Any]]) -> list[Break]:
    return [
        Break(
            e["at"], "repeat", str(e.get("text", "make remote failed")), branch=str(e.get("branch", "")), failure=True
        )
        for e in evs
        if e.get("kind") == "remote" and e.get("exit") not in (0, None, BOX_DOWN)
    ]


def run_breaks(runs: Iterable[dict[str, Any]], merged: Iterable[dict[str, Any]]) -> list[Break]:
    by_commit = {(p.get("mergeCommit") or {}).get("oid", ""): p for p in merged}
    out = []
    for r in runs:
        at, sha, branch = local(r["createdAt"]), str(r.get("headSha", "")), str(r.get("headBranch", ""))
        failed = r.get("status") == "completed" and r.get("conclusion") == "failure"
        if r.get("event") == "push" and branch == "main":
            if failed:
                p = by_commit.get(sha)
                pr = p["number"] if p else None
                out.append(Break(at, "main", f"main's check failed on {sha[:7]}", pr=pr, url=r.get("url", "")))
            continue
        if r.get("event") != "pull_request":
            continue
        if failed:
            out.append(Break(at, "repeat", f"CI check failed on {sha[:7]}", branch=branch, url=r.get("url", ""),
                             key=f"repeat:{sha[:12]}", failure=True))  # fmt: skip
        elif (r.get("attempt") or 1) > 1:
            out.append(Break(at, "repeat", f"CI check run again on {sha[:7]}", branch=branch, url=r.get("url", "")))
    return out


def revert_breaks(merged: Iterable[dict[str, Any]]) -> list[Break]:
    return [
        Break(local(p["mergedAt"]), "main", f"revert: {p['title']}"[:200], url=p.get("url", ""))
        for p in merged
        if REVERT.search(p.get("title", ""))
    ]


def read_blocks(path: Path, since: datetime) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                b = json.loads(line)
            except ValueError:
                continue
            # why: guard tests wrote fake sessions (s1) to the real log until 652e1bc48; real ids are UUIDs
            real = len(str(b.get("session", ""))) >= REAL_SESSION if isinstance(b, dict) else False
            if real and b.get("at") and datetime.fromisoformat(b["at"]) >= since:
                out.append(b)
    return out


def stuck_breaks(blocks: Iterable[dict[str, Any]]) -> list[Break]:
    by_session: dict[str, list[dict[str, Any]]] = {}
    for b in blocks:
        by_session.setdefault(str(b.get("session", "")), []).append(b)
    out = []
    for bs in by_session.values():
        bs.sort(key=lambda b: datetime.fromisoformat(b["at"]))
        n, prev = 0, None
        for b in bs:
            same = (
                prev is not None
                and (b.get("hook"), b.get("rule")) == (prev.get("hook"), prev.get("rule"))
                and datetime.fromisoformat(b["at"]) - datetime.fromisoformat(prev["at"]) <= STUCK_GAP
            )
            n = n + 1 if same else 1
            if n == STUCK_RUN:
                rule = f"{b.get('hook', '')} {b.get('rule', '')}"
                out.append(Break(b["at"], "stuck", f"{rule}: {STUCK_RUN}+ blocks in a row", rule=rule))
            prev = b
    return out


def dedupe(breaks: Iterable[Break]) -> list[Break]:
    seen: set[str] = set()
    out = []
    for b in sorted(breaks, key=lambda b: datetime.fromisoformat(b.at)):
        if b.key and b.key in seen:
            continue
        seen.add(b.key)
        out.append(b)
    return out


def merge_record(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "number": p["number"],
        "title": p["title"],
        "branch": p["headRefName"],
        "at": local(p["mergedAt"]),
        "url": p["url"],
    }


def attach(breaks: list[Break], merged: list[dict[str, Any]]) -> list[Break]:
    by_branch: dict[str, list[dict[str, Any]]] = {}
    for p in merged:
        by_branch.setdefault(p["branch"], []).append(p)
    out = []
    for b in breaks:
        after = sorted((p for p in by_branch.get(b.branch, []) if p["at"] >= b.at), key=lambda p: p["at"])
        out.append(replace(b, pr=after[0]["number"]) if b.pr is None and after else b)
    return out


def past_first_failure(breaks: list[Break]) -> list[Break]:
    seen: set[str] = set()
    out = []
    for b in sorted(breaks, key=lambda b: datetime.fromisoformat(b.at)):
        if b.failure:
            owner = f"pr:{b.pr}" if b.pr is not None else f"branch:{b.branch}"
            if owner not in seen:
                seen.add(owner)
                continue
        out.append(b)
    return out


def stuck_rules(breaks: Iterable[Break]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for b in breaks:
        if b.kind == "stuck":
            counts[b.rule] = counts.get(b.rule, 0) + 1
    return [{"rule": r, "n": n} for r, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


def read_land_starts(folder: Path, since: datetime) -> dict[int, list[datetime]]:
    out: dict[int, list[datetime]] = {}
    for path in folder.glob("*.log") if folder.is_dir() else []:
        try:
            if datetime.fromtimestamp(path.stat().st_mtime).astimezone() < since:
                continue  # why: a log last written before the window holds no merge inside it
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            m = LAND_START.match(line)
            if m:
                out.setdefault(int(m.group(2)), []).append(datetime.fromisoformat(m.group(1)).astimezone())
    return out


def minutes_to_merge(merged: list[dict[str, Any]], starts: dict[int, list[datetime]]) -> dict[int, float]:
    out: dict[int, float] = {}
    for p in merged:
        at = datetime.fromisoformat(p["at"])
        before = [s for s in starts.get(p["number"], []) if s <= at]
        if before:
            out[p["number"]] = (at - max(before)).total_seconds() / 60
    return out


def median_minutes(values: list[float]) -> int | None:
    return round(median(values)) if values else None


def friction_days(evs: Iterable[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for e in evs:
        out[str(e["at"])[:10]] = out.get(str(e["at"])[:10], 0) + 1
    return out


def add_friction(flow: dict[str, Any], by_day: dict[str, int]) -> dict[str, Any]:
    for r in flow["days"]:
        r["friction"] = by_day.get(r["day"], 0)
    flow["friction_today"] = flow["days"][-1]["friction"]
    flow["friction_week"] = sum(r["friction"] for r in flow["days"][-7:])
    return flow


def first_kinds(breaks: Iterable[Break]) -> dict[int, Kind]:
    out: dict[int, Kind] = {}
    for b in sorted(breaks, key=lambda b: datetime.fromisoformat(b.at)):
        if b.pr is not None:
            out.setdefault(b.pr, b.kind)
    return out


def day_row(
    d: str, merged: list[dict[str, Any]], breaks: list[Break], broke: dict[int, Kind], mins: dict[int, float]
) -> DayRow:
    day_merges = [p for p in merged if p["at"][:10] == d]
    kinds = {k: sum(1 for b in breaks if b.at[:10] == d and b.kind == k) for k in KINDS}
    clean = sum(1 for p in day_merges if p["number"] not in broke)
    broken_by = {k: sum(1 for p in day_merges if broke.get(p["number"]) == k) for k in KINDS}
    timed = [mins[p["number"]] for p in day_merges if p["number"] in mins]
    return DayRow(
        day=d,
        merges=len(day_merges),
        clean=clean,
        broken=len(day_merges) - clean,
        friction=0,
        breaks=kinds,
        broken_by=broken_by,
        median_min=median_minutes(timed),
    )


def summarize(
    merged: list[dict[str, Any]], breaks: list[Break], today: date, days: int, mins: dict[int, float] | None = None
) -> dict[str, Any]:
    mins = mins or {}
    broke = first_kinds(breaks)
    rows = [
        day_row((today - timedelta(days=i)).isoformat(), merged, breaks, broke, mins) for i in range(days - 1, -1, -1)
    ]
    week = rows[-7:]
    week_days = {r["day"] for r in week}
    week_mins = [mins[p["number"]] for p in merged if p["at"][:10] in week_days and p["number"] in mins]
    wm, wc = sum(r["merges"] for r in week), sum(r["clean"] for r in week)
    t = rows[-1]
    return {
        "days": rows,
        "rate_today": round(100 * t["clean"] / t["merges"]) if t["merges"] else None,
        "rate_week": round(100 * wc / wm) if wm else None,
        "median_today": t["median_min"],
        "median_week": median_minutes(week_mins),
        "merges_today": t["merges"],
        "merges_week": wm,
        "broken_today": t["broken"],
        "broken_week": sum(r["broken"] for r in week),
        "repeat_today": t["breaks"]["repeat"],
        "repeat_week": sum(r["breaks"]["repeat"] for r in week),
        "main_today": t["breaks"]["main"],
        "main_week": sum(r["breaks"]["main"] for r in week),
        "breaks": [asdict(b) for b in sorted(breaks, key=lambda b: b.at, reverse=True)[:BREAKS_SHOWN]],
        "stuck_rules": stuck_rules(breaks),
    }


def build(
    evs: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    merged_raw: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    today: date,
    days: int,
    starts: dict[int, list[datetime]] | None = None,
    friction: Iterable[dict[str, Any]] = (),
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    merged = sorted((merge_record(p) for p in merged_raw if p.get("mergedAt")), key=lambda m: m["at"], reverse=True)
    found = [
        *land_breaks(evs),
        *remote_breaks(evs),
        *run_breaks(runs, merged_raw),
        *revert_breaks(merged_raw),
        *stuck_breaks(blocks),
    ]
    breaks = past_first_failure(attach(dedupe(found), merged))
    since = (today - timedelta(days=days - 1)).isoformat()
    breaks = [b for b in breaks if b.at[:10] >= since]
    flow = summarize(merged, breaks, today, days, minutes_to_merge(merged, starts or {}))
    return merged, add_friction(flow, friction_days(friction))
