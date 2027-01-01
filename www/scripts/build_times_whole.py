"""What one landed change took in all, for the build-times feed: every run on the Mac for it, GitHub's checks, and what follows the merge."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from build_times_log import Log, Row
from build_times_ready import ReadyRun
from build_times_util import iso, parse

# why: the unit-run= word on hand-run tests and the start= word on website updates begin here; an earlier change would read too short
SINCE = "2026-12-22T00:00:00Z"
GITHUB_WORK = ("plan", "schematic_warm", "group", "docs", "gate")
GOLDEN_WITHIN = timedelta(minutes=10)
SITE_WITHIN = timedelta(hours=1)
MAIN_CHECKOUT = ("", "hart")


def began(run: ReadyRun) -> str:
    return iso(parse(run.rows[0].stamp) - timedelta(seconds=run.rows[0].seconds))


def spent(run: ReadyRun) -> int:
    return max(0, run.spent - (0 if run.net else run.waited))


def sent_pr(run: ReadyRun) -> int | None:
    return run.steps["pr"].count("pr") if "pr" in run.steps else None


def attempted(run: ReadyRun) -> bool:
    # why: the runs ready-attempts counts: a start that was refused did no work
    first = run.rows[0]
    return first.step == "start" and first.mode != "refused" and (first.mode == "ran" or first.ok)


def next_send(ready: list[ReadyRun], log: Log) -> Callable[[str, str], int | None]:
    # why: a run in a worktree belongs to the next PR that worktree sent, unless the worktree was made anew in between
    sends: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    made: dict[str, list[str]] = defaultdict(list)
    for run in ready:
        if (pr := sent_pr(run)) is not None:
            sends[run.rows[0].place].append((run.end, began(run), pr))
    for row in log["wt"]:
        if row.step == "created" and row.ok:
            made[row.words.get("topic", "")].append(row.stamp)

    def owner(place: str, stamp: str) -> int | None:
        if place in MAIN_CHECKOUT:
            return None
        found = next((send for send in sorted(sends[place]) if send[0] >= stamp), None)
        if not found or any(stamp < at < found[1] for at in made[place]):
            return None
        return found[2]

    return owner


def hand_tests(log: Log, ready: list[ReadyRun]) -> list[tuple[str, str, int, bool]]:
    # why: a make test outside make ready, as (worktree, time of its last row, wall seconds from the start in its unit-run id, passed)
    # why: rows from before 30 Dec do not say which make ready they ran in, so a run that began inside one of its worktree's is that run's
    groups: dict[str, list[Row]] = defaultdict(list)
    for row in log["unit"]:
        if (name := row.words.get("unit-run")) and not row.words.get("run"):
            groups[name].append(row)
    inside: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for run in ready:
        inside[run.rows[0].place].append((began(run), run.end))
    found = []
    for name, rows in groups.items():
        try:
            start = datetime.strptime(name.split("-")[0], "%Y%m%dT%H%M%S").astimezone(UTC)
        except ValueError:
            continue
        place, end = rows[0].place, rows[-1].stamp
        if any(a <= end <= b for a, b in inside[place]):
            continue
        secs = max(0, int((parse(end) - start).total_seconds()))
        found.append((place, end, secs, len(rows) == rows[0].count("suites") and all(row.ok for row in rows)))
    return found


def first_after(points: list[tuple[str, int, str]], merged: str, within: timedelta) -> tuple[str, int, str] | None:
    at = bisect_left(points, (merged,))
    return points[at] if at < len(points) and parse(points[at][0]) - parse(merged) <= within else None


def whole_series(log: Log, ready: list[ReadyRun], landings: list[list], now: datetime) -> dict[str, list[list]]:
    """change-whole: [merged, seconds in all, PR, its parts]; a part that did not run is not there. hand-tests: [time, seconds] of each that passed.

    "live" is beside the parts: seconds from the PR's first try at sending to the end of the website update that followed the merge.
    """
    owner = next_send(ready, log)
    tests = hand_tests(log, ready)
    mac: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    def add(pr: int | None, part: str, secs: int) -> None:
        if pr is not None:
            mac[pr][part] += secs

    for row in log["static"]:
        if row.step == "run":
            add(owner(row.place, row.stamp), "static", row.seconds)
    for row in log["panels"]:
        add(owner(row.place, row.stamp), "panels", row.seconds)
    for place, end, secs, _ in tests:
        add(owner(place, end), "tests", secs)
    firsts: dict[int, str] = {}
    for run in filter(attempted, ready):
        pr = sent_pr(run) or owner(run.rows[0].place, run.end)
        add(pr, "send", spent(run))
        add(pr, "tries", 1)
        if pr is not None and "pr" in run.steps:
            firsts[pr] = run.steps["pr"].words.get("first") or began(run)

    golden = sorted((row.stamp, row.seconds, "") for row in log["golden-warm"] if row.step == "build" and row.ok)
    sites = sorted(
        (row.words["start"], row.seconds, row.stamp)
        for row in log["deploy"]
        if row.step == "site" and row.ok and row.words.get("start")
    )
    out = []
    for merged, _, pr, split in landings:
        if merged < SINCE or pr not in firsts:
            continue
        site = first_after(sites, merged, SITE_WITHIN)
        # why: what follows the merge is still running, so the change is not whole yet
        if (not site or split.get("main") is None) and now - parse(merged) < SITE_WITHIN:
            continue
        parts = dict(mac[pr])
        parts["github"] = sum(split.get(key) or 0 for key in GITHUB_WORK)
        if split.get("main") is not None:
            parts["main"] = split["main"]
        if copies := first_after(golden, merged, GOLDEN_WITHIN):
            parts["golden"] = copies[1]
        if site:
            parts["site"] = site[1]
        total = sum(secs for part, secs in parts.items() if part != "tries")
        if site:
            parts["live"] = int((parse(site[2]) - parse(firsts[pr])).total_seconds())
        out.append([merged, total, pr, parts])
    passed = sorted([end, secs] for _, end, secs, ok in tests if ok)
    return {"change-whole": out, "hand-tests": passed}
