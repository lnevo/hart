"""site_timing.py: one step-timings row per part, never the real log."""

from __future__ import annotations

import os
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
import site_timing  # noqa: E402


class SiteTiming(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "log.tsv"
        env = mock.patch.dict(os.environ, {"HART_STEP_TIMINGS_LOG": str(self.log), "HART_RUN_ID": "r1"})
        env.start()
        self.addCleanup(env.stop)

    def rows(self) -> list[list[str]]:
        return [r.split("\t") for r in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_an_always_part_is_a_row_with_its_run_id(self):
        with site_timing.part("photo-early", always=True):
            pass
        (row,) = self.rows()
        self.assertEqual(row[1:3], ["site-check", "photo-early"])
        self.assertEqual(row[4], "ok")
        self.assertIn("run=r1", row[10])

    def test_a_quick_part_leaves_no_row(self):
        with site_timing.part("nojs"):
            pass
        self.assertEqual(self.rows(), [])

    def test_a_slow_part_is_a_row_and_a_failure_is_marked(self):
        with mock.patch.object(site_timing, "MIN_SECONDS", 0.0):
            with site_timing.part("copy"):
                pass
            with self.assertRaises(ValueError), site_timing.part("search"):
                raise ValueError
        self.assertEqual([(r[2], r[4]) for r in self.rows()], [("copy", "ok"), ("search", "failed")])

    def test_a_stage_that_returns_a_failure_is_marked_failed(self):
        with site_timing.part("leak-check", always=True) as stage:
            stage.ok(False)
        with site_timing.part("build-total", always=True) as total:
            total.status(1)
        with site_timing.part("check-total", always=True) as total:
            total.status(0)
        self.assertEqual([r[4] for r in self.rows()], ["failed", "failed", "ok"])

    def test_no_log_writes_nothing(self):
        with mock.patch.dict(os.environ, {"HART_STEP_TIMINGS_LOG": ""}), site_timing.part("x", always=True):
            pass
        self.assertEqual(self.rows(), [])


if __name__ == "__main__":
    unittest.main()
