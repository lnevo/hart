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
import build_times_github as github  # noqa: E402
import build_times_steps as steps  # noqa: E402
from build_times_util import parse  # noqa: E402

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
    def test_a_job_keeps_its_step_seconds_without_the_run_word_or_the_pin(self) -> None:
        job = payload()["jobs"][0]
        self.assertEqual(steps.slim_steps(job), [["actions/checkout", 6], ["the checks step", 158]])

    def test_a_run_s_jobs_are_asked_for_once_and_keep_their_steps_beside_the_ones_the_tag_reads(self) -> None:
        run = {"id": 7, "created_at": "2026-12-21T18:00:00Z"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(github, "CACHE", Path(tmp)):
            with mock.patch.object(github, "gh", return_value=payload()) as gh:
                for _ in range(2):
                    ((_run, jobs),) = github.read_jobs([run], parse("2026-12-21T00:00:00Z"))
            self.assertEqual(gh.call_count, 1)
        self.assertEqual(jobs[0][5], [["actions/checkout", 6], ["the checks step", 158]])
        self.assertEqual(github.tag_run(jobs), ("full", "warm"))

    def test_a_run_table_names_the_job_without_its_groups_and_skips_old_cache_files(self) -> None:
        jobs = [
            [
                "check shard 2/3: audit tests",
                "2026-12-21T18:00:00Z",
                "2026-12-21T18:02:50Z",
                "success",
                [],
                [["the checks step", 158]],
            ]
        ]
        run = {"id": 7, "updated_at": "2026-12-21T18:03:00Z"}
        self.assertEqual(
            steps.run_table(run, jobs),
            {
                "id": 7,
                "t": run["updated_at"],
                "s": {"check shard 2/3 | the checks step": 158},
                "j": {"check shard 2/3": 170},
            },
        )
        self.assertIsNone(steps.run_table(run, [["guards", "a", "b", "success", []]]))  # why: a jobs2 file from before

    def test_the_summary_is_the_median_of_the_newest_twenty_runs_slowest_first(self) -> None:
        runs = [{"id": i, "t": f"2026-12-{i:02d}T00:00:00Z", "s": {"a | x": i, "b | y": 100}} for i in range(1, 26)]
        got = steps.summary(runs[:10], runs[10:])
        self.assertEqual((got["runs"], got["from"], got["to"]), (20, "2026-12-06T00:00:00Z", "2026-12-25T00:00:00Z"))
        self.assertEqual(got["rows"], [["b", "y", 100, 20], ["a", "x", 15.5, 20]])
        self.assertIsNone(steps.summary([], []))

    def test_the_tables_are_the_newest_pull_request_runs_whose_jobs_have_step_times(self) -> None:
        jobs = [["checks", None, None, "success", [], [["x", 5]]]]
        read = [
            ({"id": i, "event": "pull_request", "updated_at": f"2026-12-{i:02d}T00:00:00Z"}, jobs, "full")
            for i in range(1, 26)
        ]
        read[24][0]["event"] = "push"
        read[23] = (read[23][0], [["guards", None, None, "success", []]], "full")
        self.assertEqual([t["id"] for t in steps.newest_tables(read)], list(range(23, 3, -1)))


if __name__ == "__main__":
    unittest.main()
