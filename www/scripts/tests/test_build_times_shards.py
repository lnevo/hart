"""build_times_shards.py: a shard job's log gives its check.sh jobs and test files, and only a run with three shards is read."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_times_shards as shards  # noqa: E402

LOG = "\n".join(
    "2026-12-29T02:03:22.0000000Z " + line
    for line in (
        "##[group]Run ./factory/check.sh",
        "##[endgroup]",
        "##[group]unit-guards tiny (32s, passed)",
        "::stop-commands::***",
        "##[group]not-a-job (99s, passed)",
        "unit batch: test_a",
        "Ran 2 tests in 0.500s",
        "unit batch: test_b",
        "Ran 1 test in 3.250s",
        "::***::",
        "##[endgroup]",
        "##[group]unit-hosts test_c (5s, passed)",
        "Slowest test durations",
        "3.100s     test_slow (test_c.CTest.test_slow)",
        "0.200s     test_quick (test_c.CTest.test_quick)",
        "Ran 4 tests in 4.000s",
        "##[endgroup]",
        "##[group]unit-jmri (25s, passed)",
        "Ran 1180 tests in 23.502s",
        "##[endgroup]",
    )
)


def job(name: str, conclusion: str = "success") -> list:
    return [name, "2026-12-29T02:00:00Z", "2026-12-29T02:02:00Z", conclusion]


class ParseTest(unittest.TestCase):
    def test_jobs_and_test_files(self) -> None:
        jobs, files, tests = shards.parse_log(LOG)
        self.assertEqual(jobs, [["unit-guards tiny", 32], ["unit-jmri", 25], ["unit-hosts test_c", 5]])
        self.assertEqual(
            files,
            [
                ["unit-hosts test_c", "test_c", 4, 4.0],
                ["unit-guards tiny", "test_b", 1, 3.25],
                ["unit-guards tiny", "test_a", 2, 0.5],
            ],
        )
        self.assertEqual(
            tests,
            [
                ["unit-hosts test_c", "test_c.CTest.test_slow", 3.1],
                ["unit-hosts test_c", "test_c.CTest.test_quick", 0.2],
            ],
        )


class LatestTest(unittest.TestCase):
    def test_newest_run_with_three_shards(self) -> None:
        full = [job(f"check shard {i}/3") for i in (1, 2, 3)]
        read = [
            ({"id": 1, "updated_at": "2026-12-28T01:00:00Z", "event": "push", "head_branch": "main"}, full, "full"),
            ({"id": 2, "updated_at": "2026-12-28T02:00:00Z"}, full[:1], "full"),
        ]
        api = {
            "jobs": [
                {
                    "id": i,
                    "name": f"check shard {i}/3",
                    "conclusion": "success",
                    "started_at": "2026-12-29T02:00:00Z",
                    "completed_at": "2026-12-29T02:02:00Z",
                    "steps": [],
                }
                for i in (1, 2, 3)
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "feed.json"
            found = shards.latest(read, out, "o/r", lambda args: api, lambda repo, i: LOG)
            self.assertEqual((found["run"], [s["wall_s"] for s in found["shards"]]), (1, [120, 120, 120]))
            out.write_text(json.dumps({"test_shards": found}), encoding="utf-8")
            self.assertEqual(shards.latest([], out, "o/r", None), found)


if __name__ == "__main__":
    unittest.main()
