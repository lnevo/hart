"""The AX card's orient measure is CPU time, not wall time: wiki/projects/process-followups.md F20."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
BURN = "x = 0\nfor i in range(6_000_000):\n    x += i\n"


class CpuSeconds(unittest.TestCase):
    def test_a_child_that_sleeps_scores_near_zero_cpu_and_the_wall_time_is_kept(self) -> None:
        cpu, wall = m2.cpu_seconds([sys.executable, "-c", "import time; time.sleep(1)"], ROOT)
        self.assertLess(cpu, 0.5)
        self.assertGreaterEqual(wall, 1.0)

    def test_a_child_that_computes_counts_its_cpu_time(self) -> None:
        cpu, _ = m2.cpu_seconds([sys.executable, "-c", BURN], ROOT)
        self.assertGreater(cpu, 0.1)

    def test_a_grandchild_is_counted_with_its_parent(self) -> None:
        spawn = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {BURN!r}])"
        cpu, _ = m2.cpu_seconds([sys.executable, "-c", spawn], ROOT)
        self.assertGreater(cpu, 0.1)

    def test_machine_gives_the_median_of_three_cpu_runs_and_the_wall_time_unscored(self) -> None:
        runs = iter([(3.0, 9.0), (1.0, 1.5), (2.0, 4.0)])
        with mock.patch.object(m2, "cpu_seconds", side_effect=lambda *a, **k: next(runs)):
            with (
                mock.patch.object(m2, "housekeeping", return_value={}),
                mock.patch.object(m2, "memory", return_value={}),
                mock.patch.object(m2, "trim", return_value={}),
                mock.patch.object(m2.capacity, "worktrees_live", return_value=0),
            ):
                got = m2.machine(ROOT)
        self.assertEqual((2.0, 4.0), (got["orient_cpu_seconds"], got["orient_wall_seconds"]))
        self.assertIn("orient_load_1min", got)
        self.assertNotIn("orient_seconds", got)


class Rubric(unittest.TestCase):
    def test_session_start_stays_retired_after_the_card_split(self) -> None:
        # why: owner D1213-4854 retired Session start (10 on the last three v2 days); D1213-7668 split the cards only
        rubric, _ = v2.load()
        self.assertNotIn("Session start", rubric["project"])
        self.assertNotIn("Session start", rubric["ax"])
        self.assertNotIn("orient_cpu_seconds", v2.RUBRIC.read_text(encoding="utf-8"))

    def test_a_quiet_value_scores_full_marks_and_a_runaway_does_not(self) -> None:
        # why: the Agent experience points keep their rubric, which still scores Session start
        rubric, _ = v2.load(v2.KEPT / "rubrics" / "ae51066fc0e7.toml")
        band = rubric["ax"]["Session start"]
        self.assertEqual({"orient_cpu_seconds"}, set(band))
        self.assertEqual(10, v2.table_score(6.0, band["orient_cpu_seconds"]))
        self.assertLess(v2.table_score(60.0, band["orient_cpu_seconds"]), 5)

    def test_the_wall_time_and_load_have_no_band(self) -> None:
        text = v2.RUBRIC.read_text(encoding="utf-8")
        self.assertFalse("orient_wall_seconds" in text or "orient_load_1min" in text)

    def test_no_reader_of_the_old_name_is_left(self) -> None:
        keep = ":!factory/audit/tests/test_report_cards_v2_orient.py"
        cmd = ["git", "grep", "-lw", "orient_seconds", "--", "factory", "tools", "www", keep]
        files = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False).stdout.split()
        self.assertEqual([], files)


if __name__ == "__main__":
    unittest.main()
