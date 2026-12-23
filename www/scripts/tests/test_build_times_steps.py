"""Per-step CI times in the build-times feed (JOB 26)."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_feed as feed  # noqa: E402

PIN = "3d3c42e5aac5ba805825da76410c181273ba90b1"


def step(name: str, start: str, end: str, conclusion: str = "success") -> dict:
    return {"name": name, "conclusion": conclusion, "started_at": start, "completed_at": end}


def payload() -> dict:
    return {
        "jobs": [
            {
                "name": "check shard 2/3: audit tests, portal tests",
                "started_at": "2026-12-21T18:00:00Z",
                "completed_at": "2026-12-21T18:03:00Z",
                "conclusion": "success",
                "steps": [
                    step(f"Run actions/checkout@{PIN}", "2026-12-21T18:00:01Z", "2026-12-21T18:00:07Z"),
                    step("Run the checks step", "2026-12-21T18:00:10Z", "2026-12-21T18:02:48Z"),
                    step("Set up job", "2026-12-21T18:00:00Z", "2026-12-21T18:00:01Z"),
                    step("Warm the schematic cache", "2026-12-21T18:02:48Z", "2026-12-21T18:02:48Z", "skipped"),
                ],
            }
        ]
    }


class Steps(unittest.TestCase):
    def test_the_jobs_call_stores_the_steps_beside_the_ones_tag_run_reads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(feed, "CACHE", Path(tmp)):
            with mock.patch.object(feed, "gh", return_value=payload()) as gh:
                jobs = feed.cached_jobs(7, 1, True)
                feed.cached_jobs(7, 1, True)
            self.assertEqual(gh.call_count, 1)  # why: one jobs call per run, as before
        self.assertEqual(jobs[0][5], [["actions/checkout", 6], ["the checks step", 158]])
        self.assertEqual(feed.tag_run(jobs), ("full", "warm"))


if __name__ == "__main__":
    unittest.main()
