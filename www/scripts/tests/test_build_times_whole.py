"""What one landed change took in all: which change each run on the Mac belongs to, and what is added up."""

import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
hartlib.root.use("www/scripts/tests")
import build_times_whole as whole  # noqa: E402
from build_times_support import log_of, ready_of  # noqa: E402

DAY = "2026-12-30T"
SPLIT = {"plan": 20, "schematic_warm": 0, "group": 60, "docs": 0, "gate": 10, "wait": 500, "main": 30}
LATER = datetime(2026, 12, 31, tzinfo=UTC)


def row(
    clock: str, runner: str, step: str, secs: int, place: str = "t", words: str = "", result: str = "ok"
) -> list[str]:
    return [f"{DAY}{clock}Z", runner, step, str(secs), result, "", place, "", "", "", words]


def local_id(clock: str) -> str:
    # why: run_tests.py names a run by the Mac's own clock
    at = datetime.fromisoformat(f"{DAY}{clock}+00:00").astimezone()
    return at.strftime("%Y%m%dT%H%M%S") + "-1"


def sending(clock: str, pr: int | None, place: str = "t", first: str = "") -> list[list[str]]:
    # why: a try of 30 s that stops at the tests, or of 40 s that sends the PR
    rows = [row(f"{clock}:00", "ready", "start", 10, place), row(f"{clock}:20", "ready", "checks", 20, place)]
    if pr is None:
        return [*rows, row(f"{clock}:25", "ready", "tests", 0, place, result="failed")]
    words = f"pr={pr}" + (f" first={first}" if first else "")
    return [*rows, row(f"{clock}:30", "ready", "tests", 5, place), row(f"{clock}:35", "ready", "pr", 5, place, words)]


def landing(clock: str, pr: int, **split: int) -> list:
    return [f"{DAY}{clock}Z", 100, pr, {**SPLIT, **split}]


def series(lines: list[list[str]], landings: list[list], now: datetime = LATER) -> dict[str, list[list]]:
    return whole.whole_series(log_of(lines), ready_of(lines), landings, now)


class Whole(unittest.TestCase):
    def test_every_run_and_every_try_before_the_send_is_added(self) -> None:
        tests = f"unit-run={local_id('10:04:00')} suites=2"
        lines = [
            row("10:00:00", "static", "run", 10),
            row("10:01:00", "static", "run", 11, result="failed"),
            row("10:02:00", "panels", "hands", 5),
            row("10:02:20", "panels", "tables", 15),
            row("10:04:20", "unit", "a", 20, words=tests),
            row("10:04:25", "unit", "b", 24, words=tests),
            *sending("10:10", None),
            *sending("10:20", 7, first=f"{DAY}10:09:50Z"),
            row("10:30:20", "golden-warm", "build", 6, "hart"),
            row("10:31:00", "deploy", "site", 13, "hart", f"what=site start={DAY}10:30:47Z"),
        ]
        got = series(lines, [landing("10:30:00", 7)])
        parts = {
            "static": 21,
            "panels": 20,
            "tests": 25,
            "send": 70,
            "tries": 2,
            "github": 90,
            "main": 30,
            "golden": 6,
            "site": 13,
            "live": 1270,
        }
        self.assertEqual(got["change-whole"], [[f"{DAY}10:30:00Z", 275, 7, parts]])
        self.assertEqual(got["hand-tests"], [[f"{DAY}10:04:25Z", 25]])

    def test_a_run_belongs_to_the_next_send_of_its_own_worktree(self) -> None:
        lines = [
            row("09:00:00", "static", "run", 100),
            row("09:30:00", "wt", "created", 4, "hart", "topic=t"),
            row("10:00:00", "static", "run", 1),
            row("10:00:01", "static", "run", 50, "other"),
            row("10:00:02", "static", "run", 60, "hart"),
            *sending("10:10", 7),
            row("10:40:00", "static", "run", 2),
            *sending("10:50", 8),
            row("10:59:00", "static", "run", 70),
        ]
        got = series(lines, [landing("10:30:00", 7), landing("11:00:00", 8)])["change-whole"]
        self.assertEqual([(p[2], p[3]["static"]) for p in got], [(7, 1), (8, 2)])

    def test_tests_inside_a_send_are_counted_once(self) -> None:
        inside = row("10:10:25", "unit", "a", 5, words=f"unit-run={local_id('10:10:20')} suites=1")
        named = row("10:10:26", "unit", "a", 5, words=f"unit-run={local_id('10:10:21')} suites=1 run=r1")
        lines = [inside, named, *sending("10:10", 7)]
        got = series(lines, [landing("10:30:00", 7)])
        self.assertNotIn("tests", got["change-whole"][0][3])
        self.assertEqual(got["hand-tests"], [])

    def test_a_change_waits_for_what_follows_its_merge(self) -> None:
        lines, merged = sending("10:10", 7), [landing("10:30:00", 7)]
        at = datetime.fromisoformat(f"{DAY}10:30:00+00:00")
        self.assertEqual(series(lines, merged, at + timedelta(minutes=5))["change-whole"], [])
        ((_, total, _, parts),) = series(lines, merged, at + timedelta(hours=2))["change-whole"]
        self.assertEqual((total, "site" in parts, "live" in parts), (40 + 90 + 30, False, False))

    def test_a_change_the_log_does_not_cover_gives_no_total(self) -> None:
        early = ["2026-12-21T10:30:00Z", 100, 7, SPLIT]
        self.assertEqual(series(sending("10:10", 7), [early, landing("10:30:00", 9)])["change-whole"], [])


if __name__ == "__main__":
    unittest.main()
