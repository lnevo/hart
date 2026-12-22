"""make land's phase rows in the step-timings log: wiki/projects/timings.md, lane T6b."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from land_case import LAND, FakeGitHub, lander  # noqa: E402

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule


class PhaseRows(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.log = self.tmp / "timings.tsv"  # why: the test's own log, never the real one
        env = mock.patch.dict(os.environ, {"HART_STEP_TIMINGS_LOG": str(self.log), "HART_TIMINGS_HOST": "mac"})
        env.start()
        self.addCleanup(env.stop)

    def rows(self, gh: FakeGitHub) -> tuple[int, list[list[str]]]:
        with contextlib.redirect_stdout(io.StringIO()):
            code = LAND.run_job(lander(gh), 12, log_dir=self.tmp / "land")
        text = self.log.read_text() if self.log.exists() else ""
        return code, [line.split("\t") for line in text.splitlines()]

    def test_a_merged_land_writes_each_phase_in_order_with_its_pr_and_host(self) -> None:
        code, rows = self.rows(FakeGitHub())
        self.assertEqual(code, 0)
        phases = [(c[1], c[2]) for c in rows if c[1] in ("land", "wait") and c[2] != "landed"]
        self.assertEqual(
            phases,
            [("land", "gates"), ("wait", "land-queue"), ("land", "merge"), ("wait", "land-ci"), ("land", "post-merge")],
        )
        for cols in rows:
            self.assertEqual(cols[4], "ok", cols)
            self.assertIn("pr=12", cols[10].split(), cols)
            self.assertIn("host=mac", cols[10].split(), cols)

    def test_a_refused_land_writes_no_phase_after_the_refusal(self) -> None:
        gh = FakeGitHub()
        gh.pr["state"] = "CLOSED"
        code, rows = self.rows(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT)
        self.assertEqual([c[2] for c in rows if c[1] in ("land", "wait") and c[2] != "landed"], [])


if __name__ == "__main__":
    unittest.main()
