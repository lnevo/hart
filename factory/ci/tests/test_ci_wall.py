"""factory/ci/ci_wall.py: wiki/projects/test-cleanup.md, lane H2."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import ci_wall


class CiWall(unittest.TestCase):
    JOBS: ClassVar[list[list[str]]] = [
        ["plan", "2026-12-19T01:00:20Z", "2026-12-19T01:00:40Z", "success"],
        ["check shard 1/3: tests", "2026-12-19T01:01:00Z", "2026-12-19T01:05:00Z", "success"],
        ["check shard 2/3: tests", "2026-12-19T01:01:00Z", "2026-12-19T01:07:00Z", "success"],
        ["check shard 3/3: tests", "2026-12-19T01:01:00Z", "2026-12-19T01:09:00Z", "failure"],
    ]

    def test_wall_slowest_ok_shard_and_queue_wait(self) -> None:
        got = ci_wall.measures("2026-12-19T01:00:00Z", "2026-12-19T01:10:00Z", self.JOBS)
        self.assertEqual(got, {"wall": 600, "queue": 20, "slowest": 360})
        self.assertEqual(ci_wall.measures("2026-12-19T01:00:00Z", "2026-12-19T01:01:00Z", []), {"wall": 60})

    def test_a_re_run_starts_at_run_started_at(self) -> None:
        info = {"created_at": "2026-12-19T01:00:00Z", "run_started_at": "2026-12-19T01:05:00Z"}
        self.assertEqual(ci_wall.started(info), "2026-12-19T01:05:00Z")
        self.assertEqual(ci_wall.started({"created_at": "2026-12-19T01:00:00Z"}), "2026-12-19T01:00:00Z")

    def test_the_line_names_each_measure(self) -> None:
        self.assertEqual(
            ci_wall.line({"wall": 600, "queue": 20, "slowest": 360}),
            "build-times: CI wall from run created 600 s; slowest shard 360 s; queue wait 20 s",
        )

    def test_the_script_exits_0_and_writes_nothing_without_a_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp, "summary.md")
            env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_REPOSITORY", "GITHUB_RUN_ID")}
            env["GITHUB_STEP_SUMMARY"] = str(summary)
            done = subprocess.run(
                [sys.executable, str(ROOT / "factory/ci/ci_wall.py")],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(done.returncode, 0)
            self.assertFalse(summary.exists())
            self.assertLessEqual(len(done.stderr.splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
