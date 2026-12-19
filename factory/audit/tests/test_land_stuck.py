from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import land_stuck as q  # noqa: E402

NOW = datetime(2026, 12, 18, 23, 59).timestamp()
LOG = """2026-12-18 23:00:00 make land PR=9
housekeeping after the merge:
PR #9 marked ready
auto-merge armed on #9 at abc; GitHub merges once `check` passes
23:10 #9 waiting for the merge: `check` not registered on abc
kept /x (b): no PR yet
"""


class LandStuckTest(unittest.TestCase):
    def test_phase_and_age_from_first_stamp_of_the_run(self) -> None:
        self.assertEqual(q.classify(LOG, NOW, NOW), ("wait-check", 49 * 60))

    def test_other_phases(self) -> None:
        self.assertEqual(
            q.classify("PR #9 is behind main: gh pr update-branch\n", NOW - 120, NOW), ("update-branch", 120)
        )
        self.assertEqual(q.classify("Merged #9: abc\n", NOW, NOW)[0], "merged")
        self.assertEqual(q.classify("PR #9 conflicts with main: x\n", NOW, NOW)[0], "conflict")
        self.assertEqual(q.classify("waiting: 2nd in line behind #8\n", NOW, NOW)[0], "queued")
        self.assertEqual(q.classify("", NOW, NOW)[0], "starting")

    def test_rerun_without_phase_ignores_the_previous_run(self) -> None:
        old = "2026-12-17 22:10:00 make land PR=9\n22:13 #9 waiting for the merge: `check` not registered\n"
        now = datetime(2026, 12, 18, 0, 30).timestamp()
        new = "2026-12-18 00:29:00 make land PR=9\n"
        self.assertEqual(q.classify(old + new, now, now), ("starting", 60))
        self.assertEqual(q.classify(old + new + "00:29 PR #9 conflicts with main: x\n", now, now)[0], "conflict")

    def test_watch_reports_a_repeat_stall_in_the_same_phase(self) -> None:
        import contextlib
        import io

        def row(stuck: bool) -> dict:
            return {"pr": 9, "phase": "wait-check", "secs": 1000, "log": "l", "stuck": stuck}

        seen: set = set()
        outs = []
        for rs in ([row(True)], [row(True)], [row(False)], [row(True)]):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                q.watch_pass(rs, seen)
            outs.append(buf.getvalue().count("STUCK #9"))
        self.assertEqual(outs, [1, 0, 0, 1])

    def test_rows_flag_stuck_only_for_live_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "9.log").write_text(LOG)
            (tmp / "10.log").write_text(LOG)
            real = q.job_pid
            q.job_pid = lambda n, _d: 1 if n == 9 else None
            try:
                rs = q.rows(tmp, NOW, state=lambda n: "OPEN/BLOCKED")
                self.assertEqual([(r["pr"], r["stuck"]) for r in rs], [(9, True)])
                (tmp / "9.log").write_text("23:55 #9 waiting for the merge: `check` not registered\n")
                self.assertFalse(q.rows(tmp, NOW, state=lambda n: "x")[0]["stuck"])
            finally:
                q.job_pid = real


if __name__ == "__main__":
    unittest.main()
