"""Land phases, test runs and merge-main in the build-times feed: wiki/projects/timings.md, lane T6b."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_phases as phases  # noqa: E402


def row(t: str, runner: str, step: str, secs: str, result: str = "ok", words: str = "") -> list[str]:
    return [t, runner, step, secs, result, "", "wt", "", "", "", words]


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


if __name__ == "__main__":
    unittest.main()
