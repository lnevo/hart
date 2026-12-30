"""build_times_shards.py: a shard job's log gives its check.sh jobs and test files, and only a run with its checks job or all three shards is read."""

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
        "OK (skipped=1)",
        "unit batch: test_b",
        "Ran 1 test in 3.250s",
        "::***::",
        "##[endgroup]",
        "##[group]unit-hosts test_c (5s, passed)",
        "test_slow (test_c.CTest.test_slow) ... ok",
        "test_off (test_c.CTest.test_off)",
        "A docstring line ... skipped 'no plugin'",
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
        jobs, files = shards.parse_log(LOG)
        self.assertEqual(jobs, [["unit-guards tiny", 32], ["unit-jmri", 25], ["unit-hosts test_c", 5]])
        self.assertEqual(
            files,
            [
                [
                    "unit-hosts test_c",
                    "test_c",
                    4,
                    4.0,
                    [["CTest.test_slow", 3.1], ["CTest.test_quick", 0.2], ["CTest.test_off", None, "no plugin"]],
                    0,
                ],
                ["unit-guards tiny", "test_b", 1, 3.25, [], 0],
                ["unit-guards tiny", "test_a", 2, 0.5, [], 1],
            ],
        )

    def test_a_whole_folder_job_is_split_by_module(self) -> None:
        log = "\n".join(
            (
                "##[group]unit-jmri (2s, passed)",
                "test_x (test_d.T.test_x) ... ok",
                "test_y (test_e.T.test_y) ... ok",
                "Ran 2 tests in 0.100s",
            )
        )
        _, files = shards.parse_log(log)
        self.assertEqual([f[1:3] for f in files], [["test_d", 1], ["test_e", 1]])


class LatestTest(unittest.TestCase):
    def test_newest_run_with_three_shards(self) -> None:
        full = [job(f"check shard {i}/3") for i in (1, 2, 3)]
        read = [
            ({"id": 1, "updated_at": "2026-12-28T01:00:00Z", "event": "push", "head_branch": "main"}, full, "full"),
            ({"id": 2, "updated_at": "2026-12-28T02:00:00Z", "head_branch": "main"}, full[:1], "full"),
            ({"id": 3, "updated_at": "2026-12-28T03:00:00Z", "head_branch": "a-branch"}, full, "full"),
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
            one = {**read[0][0], "id": 4, "updated_at": "2026-12-30T01:00:00Z"}
            api["jobs"] = [{**api["jobs"][0], "name": "checks"}, {**api["jobs"][1], "name": "check"}]
            found = shards.latest(
                [*read, (one, [job("checks"), job("check")], "full")], out, "o/r", lambda args: api, lambda repo, i: LOG
            )
            self.assertEqual((found["run"], [(s["shard"], len(s["jobs"])) for s in found["shards"]]), (4, [(1, 3)]))


if __name__ == "__main__":
    unittest.main()
