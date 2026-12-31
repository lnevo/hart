"""The code_runs block of the build-times feed (build_times_runs.py): what runs the most, on the Code Size page."""

import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
from build_times_runs import runs_block  # noqa: E402
from build_times_topics import AREAS  # noqa: E402

NOW = datetime(2026, 12, 31, 12, tzinfo=UTC)


def row(stamp: str, runner: str, step: str, secs: int) -> list[str]:
    return [stamp, runner, step, str(secs), "ok", "", "hart"]


class Runs(unittest.TestCase):
    def test_the_last_day_is_counted_and_the_longest_total_is_first(self) -> None:
        old = row("2026-12-29T00:00:00Z", "deploy", "site", 500)
        site = [row("2026-12-31T01:00:00Z", "deploy", "site", 10), row("2026-12-31T02:00:00Z", "deploy", "site", 20)]
        page = row("2026-12-31T11:00:00Z", "portal", "run", 90)
        ready = [[row("2026-12-31T03:00:00Z", "ready", "start", 1), row("2026-12-31T03:01:00Z", "ready", "tests", 60)]]
        got = runs_block([old, *site, page, *ready[0]], ready, [], NOW)
        by = {r["name"]: r for r in got["rows"]}
        self.assertEqual([r["name"] for r in got["rows"]][:3], ["Status page", "Sending in a change", "Website update"])
        self.assertEqual([by["Website update"][k] for k in ("runs", "typical", "total", "since")], [2, 15, 30, ""])
        self.assertEqual(by["Sending in a change"]["total"], 61)
        self.assertEqual(by["Status page"]["since"], page[0], "recorded for less than the day says from when")
        self.assertIsNone(by["Control panel build"]["since"], "never recorded")
        self.assertLessEqual({r["area"] for r in got["rows"]}, set(AREAS))

    def test_no_log_is_no_block(self) -> None:
        self.assertIsNone(runs_block([], [], [], NOW))


if __name__ == "__main__":
    unittest.main()
