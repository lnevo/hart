"""Land phases, test runs and merge-main in the build-times feed: wiki/projects/timings.md, lane T6b."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_feed as feed  # noqa: E402
import build_times_phases as phases  # noqa: E402
import build_times_waits  # noqa: E402

NEW = ("land-gates", "land-queue", "land-merge", "land-ci", "land-post-merge", "unit-run", "ready-merge-main")


def row(t: str, runner: str, step: str, secs: str, result: str = "ok", words: str = "") -> list[str]:
    return [t, runner, step, secs, result, "", "wt", "", "", "", words]


class LandPhases(unittest.TestCase):
    def test_each_phase_row_is_a_point_with_its_pr_and_a_failed_row_is_left_out(self) -> None:
        rows = [
            row("2026-12-22T10:00:00Z", "land", "gates", "4", words="pr=7 host=mac"),
            row("2026-12-22T10:01:00Z", "wait", "land-queue", "60", words="pr=7 host=mac"),
            row("2026-12-22T10:02:00Z", "land", "merge", "12", words="pr=7 host=mac"),
            row("2026-12-22T10:06:00Z", "wait", "land-ci", "240", words="pr=7 host=mac"),
            row("2026-12-22T10:07:00Z", "land", "post-merge", "50", "failed", "pr=7 host=mac"),
            row("2026-12-21T09:00:00Z", "wait", "land-ci", "30", words="host=mac"),  # why: a row from before pr=
        ]
        got = phases.land_phase_series(rows)
        self.assertEqual(got["land-gates"], [["2026-12-22T10:00:00Z", 4, 7]])
        self.assertEqual(got["land-queue"], [["2026-12-22T10:01:00Z", 60, 7]])
        self.assertEqual(got["land-merge"], [["2026-12-22T10:02:00Z", 12, 7]])
        self.assertEqual(got["land-ci"], [["2026-12-22T10:06:00Z", 240, 7], ["2026-12-21T09:00:00Z", 30]])
        self.assertEqual(got["land-post-merge"], [])


class UnitRuns(unittest.TestCase):
    def test_a_whole_run_is_its_suites_summed_and_a_short_or_failed_run_is_left_out(self) -> None:
        rows = [
            row("2026-12-22T10:00:10Z", "unit", "a", "10", words="unit-run=r1 suites=2 host=mac"),
            row("2026-12-22T10:00:30Z", "unit", "b", "20", words="unit-run=r1 suites=2 host=mac"),
            row("2026-12-22T11:00:00Z", "unit", "a", "9", words="unit-run=r2 suites=2"),  # why: one suite of two
            row("2026-12-22T12:00:00Z", "unit", "a", "9", "failed", "unit-run=r3 suites=1"),
            row("2026-12-22T13:00:00Z", "unit", "a", "9"),  # why: a row from before the unit-run word
        ]
        self.assertEqual(phases.unit_run_series(rows), {"unit-run": [["2026-12-22T10:00:30Z", 30, 2]]})


class MergeMain(unittest.TestCase):
    def test_the_old_ready_row_and_the_sub_step_row_both_count_and_stay_out_of_the_checks_station(self) -> None:
        rows = [
            row("2026-12-13T12:11:12Z", "ready", "merge-main", "1"),
            row("2026-12-22T10:00:00Z", "ready-step", "merge-main", "3"),
            row("2026-12-22T10:00:05Z", "ready-step", "merge-main", "8", "failed"),
        ]
        self.assertEqual(
            phases.merge_main_series(rows)["ready-merge-main"],
            [["2026-12-13T12:11:12Z", 1], ["2026-12-22T10:00:00Z", 3]],
        )
        self.assertNotIn("merge-main", build_times_waits.station_steps(rows)["checks"])


class InTheFeed(unittest.TestCase):
    def test_every_new_series_is_listed_with_a_plain_label(self) -> None:
        for sid in NEW:
            self.assertIn(sid, feed.SERIES_IDS)
            label, source = feed.describe(sid)
            self.assertEqual(label, phases.LABELS[sid])
            self.assertEqual(source, "local log")

    def test_a_series_with_no_row_is_left_out_of_the_feed(self) -> None:
        for sid in NEW:
            self.assertIsNone(feed.series_entry(sid, ({}, {}), (phases.phase_series([]), {}), {}))


if __name__ == "__main__":
    unittest.main()
