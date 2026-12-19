# why: make cost ranks the step-timings log and GitHub's job times (factory/repo/cost_report.py); waits are timed rows
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import cost_report as C  # noqa: E402
import run_progress  # noqa: E402

LOG = (
    "2026-12-18T10:00:00Z\twait\theavy-slot\t600\tok\t\tx\n"
    "2026-12-18T10:10:00Z\twait\theavy-slot\t20\tok\t\tx\n"
    "2026-12-18T10:20:00Z\tcheck\thabits\t18\tok\twarm\tx\n"
    "2026-12-18T10:21:00Z\tcheck\thabits\t0\tskipped\twarm\tx\n"
    "2026-12-18T10:22:00Z\tcheck\tboundaries\t10\tok\twarm\tx\n"
    "garbage line\n"
    "2026-12-01T10:00:00Z\twait\theavy-slot\t9999\tok\t\tx\n"
)
SINCE = C.timegm((2026, 12, 17, 0, 0, 0))


class Local(unittest.TestCase):
    def test_old_skipped_and_unreadable_rows_are_left_out(self) -> None:
        rows = C.parse(LOG, SINCE)
        self.assertEqual(["heavy-slot", "heavy-slot", "habits", "boundaries"], [r.step for r in rows])

    def test_a_section_ranks_by_total_seconds(self) -> None:
        rows = C.parse(LOG, SINCE)
        [first, *_] = C.ranked(rows, "wait", 5)
        self.assertEqual("| heavy-slot | 2 | 310 | 600 | 10 |", first)
        self.assertIn("| habits |", C.ranked(rows, "check", 5)[0])

    def test_the_land_row_is_not_summed_into_a_section(self) -> None:
        rows = [*C.parse(LOG, SINCE), C.Row(SINCE + 1, "land", "landed", 9999.0, "ok")]
        self.assertNotIn("## land", "\n".join(C.local(rows, 5)))

    def test_only_sections_with_rows_are_printed(self) -> None:
        text = "\n".join(C.local(C.parse(LOG, SINCE), 5))
        self.assertLess(text.index("## wait"), text.index("## check"))
        self.assertNotIn("## unit", text)


class Ci(unittest.TestCase):
    def test_job_times_and_start_delays_are_medians_over_pull_request_runs(self) -> None:
        def ask(args: list[str]) -> object:
            if args[0] == "run" and args[1] == "list":
                return [
                    {"databaseId": 1, "event": "pull_request", "createdAt": "2026-12-18T10:00:00Z"},
                    {"databaseId": 2, "event": "push", "createdAt": "2026-12-18T10:00:00Z"},
                ]
            self.assertEqual("1", args[2])
            return {
                "jobs": [
                    {
                        "name": "guards",
                        "conclusion": "success",
                        "startedAt": "2026-12-18T10:00:10Z",
                        "completedAt": "2026-12-18T10:00:50Z",
                    },
                    {
                        "name": "cancelled",
                        "conclusion": "cancelled",
                        "startedAt": "2026-12-18T10:00:10Z",
                        "completedAt": "2026-12-18T10:00:11Z",
                    },
                ]
            }

        out = "\n".join(C.ci(2, ask))
        self.assertIn("| guards | 1 | 40 | 40 | 10 |", out)
        self.assertNotIn("cancelled", out)


class Timed(unittest.TestCase):
    def test_a_wait_is_recorded_and_a_failure_is_marked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "t.tsv"
            with run_progress.timed("wait", "land-queue", log):
                pass
            with self.assertRaises(ValueError), run_progress.timed("wait", "land-ci", log):
                raise ValueError("x")
            rows = [line.split("\t") for line in log.read_text().splitlines()]
        self.assertEqual(
            [("wait", "land-queue", "ok"), ("wait", "land-ci", "failed")], [(r[1], r[2], r[4]) for r in rows]
        )


if __name__ == "__main__":
    unittest.main()
