#!/usr/bin/env hart-python
"""The measured build-times feed for the admin pages: wiki/projects/gm-pages.md, lane L5."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import paths  # noqa: E402
import build_times_github as github_checks  # noqa: E402
import build_times_landing as landing  # noqa: E402
import build_times_local as local  # noqa: E402
import build_times_steps as steps_ci  # noqa: E402
import build_times_code  # noqa: E402
import build_times_last  # noqa: E402
import build_times_shards  # noqa: E402
from build_times_log import HOSTS, by_runner, host_index, log_rows, panels_runs, ready_runs  # noqa: E402
from build_times_ready import ReadyRun, attempt_series, read_runs, ready_cpu, ready_series  # noqa: E402
from build_times_runs import runs_block  # noqa: E402
from build_times_series import SERIES, Series  # noqa: E402
from build_times_util import iso  # noqa: E402
from build_times_waits import land_dir, land_runs, wait_points  # noqa: E402
from build_times_whole import whole_series  # noqa: E402

OUT = hartlib.root.REPO_ROOT / "www" / "admin" / "data" / "build-times.json"
# why: series computed from the log on every build: a point of an earlier feed inside the log's window is replaced by the rebuilt one, a point older than the log's first row (the log keeps 30 days) stays
REBUILT = ("docs-checks", "panels-warm", "panels-cold", "change-whole", "hand-tests")
# why: how many of a point's first values say it is the same point, 2 (time and seconds) where not listed. The first four's
# why: old points held waits; a rebuilt point replaces the one at its time. A wait needs its kind too
SAME_POINT = {"ready-total": 1, "ready-tests": 1, "ready-attempts": 1, "ci-time": 1, "change-whole": 1, "waits": 3}
# why: a series whose size depends on what the change touched; compare per test, not in total
SCOPE = {"ready-tests": "affected"}
PATHS = ("full", "docs", "light")


def merge(old: list[list], new: list[list], width: int = 2) -> list[list]:
    # why: width 1 matches a local point by its time alone, so a figure computed anew (net of waits) replaces the old one
    seen = {tuple(p[:width]) for p in new}
    return sorted(new + [p for p in old if tuple(p[:width]) not in seen], key=lambda p: (p[0], p[1] or 0))


def scrub(points: list[list]) -> list[list]:
    # why: the published tree may not name local hosts, and a branch name from an old run did; the name is dropped, the point stays
    return [[None if isinstance(v, str) and "localhost" in v else v for v in p] for p in points]


def with_hosts(points: list[list], index: dict[str, str]) -> list[list]:
    # why: lane T2/T3; the host is a trailing string on the point ("mac", "windows" or "cloud"), after the time, the seconds and any extras (www/admin/build-times.js hostOf); added only when known, a point that has one keeps it
    return [p if any(v in HOSTS for v in p[2:]) or p[0] not in index else [*p, index[p[0]]] for p in points]


def series_entry(
    series: Series, earlier: dict[str, Any], points: list[list], cpu: list[list], hosts: dict[str, str], log_from: str
) -> dict[str, Any] | None:
    # why: one series of the feed from its entry in the earlier feed and the points just read; None when it has no point
    old, old_cpu = earlier.get("points", []), earlier.get("cpu", [])
    if series.id in REBUILT and points:
        old, old_cpu = ([p for p in kept if p[0] < log_from] for kept in (old, old_cpu))
    points = scrub(merge(old, points, SAME_POINT.get(series.id, 2)))
    if series.source == "local log":
        points = with_hosts(points, hosts)
    if not points:
        return None
    entry: dict[str, Any] = {"id": series.id, "label": series.label, "source": series.source, "points": points}
    if series.id in SCOPE:
        entry["scope"] = SCOPE[series.id]
    if cpu := merge(old_cpu, cpu, 1):
        entry["cpu"] = cpu
    return entry


def tag_counts(points: dict[str, list[list]], ready: list[ReadyRun]) -> dict:
    # why: tagged against untagged per tag, so no figure hides a run it could not split ("not split: n")
    def count(values: list[str | None], names: tuple[str, ...]) -> dict[str, int]:
        return {**{n: values.count(n) for n in names}, "untagged": sum(1 for v in values if v not in names)}

    def column(sid: str, at: int) -> list[str | None]:
        return [p[at] if len(p) > at else None for p in points.get(sid, [])]

    paths_of, caches = column("ci-pr", 2), column("ci-pr", 3)
    return {
        "ci_pr_path": count(paths_of, PATHS),
        "ci_pr_runs_path": count(column("ci-pr-runs", 3), PATHS),
        "ci_pr_cache_full": count([c for p, c in zip(paths_of, caches, strict=True) if p == "full"], ("cold", "warm")),
        "ready_path": count([run.path for run in ready], PATHS),
        "ready_golden": count([run.golden for run in ready], ("built", "hit")),
        "ci_time": {"points": len(points.get("ci-time", []))},
    }


def build(previous: dict, days: int, github: bool, log: Path | None, land: Path | None = None) -> dict:
    # why: previous is the earlier feed (build_times_last.prior): a series, block or event with nothing new keeps its own from there
    rows = log_rows(log)
    by = by_runner(rows)
    ready = read_runs(ready_runs(rows), by)
    panels = panels_runs(rows)
    lands = land_runs(land)

    checks, prs, heads = github_checks.Checks({}), [], {}
    landed = landing.landed_prs(by)
    if github:
        cache = github_checks.CACHE
        checks = github_checks.read_checks(days)
        prs = landing.closed_prs(github_checks.gh, github_checks.REPO, checks.runs, cache)
        heads = landing.pr_heads(landed, prs, cache)

    earlier = {entry["id"]: entry for entry in previous.get("series", [])}
    fresh = {
        **checks.series,
        **ready_series(ready),
        **attempt_series(ready, by),
        **local.row_series(by),
        **local.static_series(by),
        **local.panels_series(panels),
        **local.unit_run_series(by),
        **local.docs_series(by),
        "ci-time": landing.ci_time_series(ready, landed, checks.series.get("ci-pr", []), heads),
        "waits": wait_points(lands, by["wait"], checks.series.get("ci-pr-queue-wait", [])),
        "land-total": lands,
        "landing": landing.landing_series(prs, checks.read),
    }
    # why: the landings GitHub no longer lists are in the earlier feed
    landings = merge(earlier.get("landing", {}).get("points", []), fresh["landing"])
    fresh |= whole_series(by, ready, landings, datetime.now(UTC))
    cpu = ready_cpu(ready) | local.local_cpu(by, panels)
    hosts = host_index(rows)
    log_from = rows[0].stamp if rows else ""
    entries = [
        series_entry(s, earlier.get(s.id, {}), fresh.get(s.id, []), cpu.get(s.id, []), hosts, log_from) for s in SERIES
    ]
    series = [entry for entry in entries if entry]

    step_tables = steps_ci.newest_tables(checks.read)
    events = github_checks.merged_events() if github else []
    return {
        "version": 1,
        "built": iso(datetime.now(UTC)),
        "series": series,
        "tags": tag_counts({entry["id"]: entry["points"] for entry in series}, ready),
        "panel_steps": local.panel_steps(by) if rows else previous.get("panel_steps"),
        "station_steps": local.station_steps(rows) if rows else previous.get("station_steps"),
        "ci_steps": steps_ci.summary(step_tables, (previous.get("ci_steps") or {}).get("per_run", [])),
        "test_shards": build_times_shards.latest(
            checks.read, previous.get("test_shards"), github_checks.REPO, github_checks.gh
        ),
        "events": github_checks.named_events(events or previous.get("events", [])),
        "code_size": build_times_code.code_size(hartlib.root.REPO_ROOT, github_checks.CACHE, previous.get("code_size")),
        "code_files": build_times_code.code_files(hartlib.root.REPO_ROOT, previous.get("code_files")),
        "code_runs": runs_block(rows, [run.rows for run in ready], [run for *_, run in panels], datetime.now(UTC))
        or previous.get("code_runs"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--days", type=int, default=github_checks.DAYS)
    parser.add_argument("--no-github", action="store_true")
    args = parser.parse_args()
    # why: the feed file is gitignored; where it is missing, the copy the last build kept carries the older points
    try:
        previous = build_times_last.prior(args.out, hartlib.root.REPO_ROOT)
    except build_times_last.FeedError as err:
        print(f"build-times feed not built: {err}", file=sys.stderr)
        return 1
    feed = build(previous, args.days, not args.no_github, paths.timings_log(), land_dir())
    text = json.dumps(feed, separators=(",", ":")) + "\n"
    build_times_last.write_whole(args.out, text)
    build_times_last.keep(text)
    for s in feed["series"]:
        print(f"{s['id']}: {len(s['points'])} points, {s['points'][0][0]} to {s['points'][-1][0]} ({s['source']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
