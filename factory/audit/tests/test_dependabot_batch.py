from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import dependabot_batch as DB  # noqa: E402
import events  # noqa: E402

TZ = timezone(timedelta(hours=-5))
MONDAY_9 = datetime(2026, 12, 7, 9, 0, tzinfo=TZ)  # why: 2026-12-07 is a Monday


def pr(number: int, checks: str = "SUCCESS", files: tuple[str, ...] = ("ops/hart-ops/requirements.txt",)) -> dict:
    return {
        "number": number,
        "title": f"PR {number}",
        "state": "OPEN",
        "headRefName": f"dependabot/pip/x{number}",
        "statusCheckRollup": [{"name": "check", "conclusion": checks, "status": "COMPLETED"}],
        "files": [{"path": f} for f in files],
    }


def batch_event(folder: Path, at: datetime) -> None:
    events.append("lane", "batch: landing #1", at=at, folder=folder, project="dependabot", lane="weekly")


class Due(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_the_last_start_is_this_monday_9_or_the_one_before(self) -> None:
        self.assertEqual(DB.last_due(MONDAY_9), MONDAY_9)
        self.assertEqual(DB.last_due(MONDAY_9 + timedelta(hours=3)), MONDAY_9)
        self.assertEqual(DB.last_due(MONDAY_9 - timedelta(minutes=1)), MONDAY_9 - timedelta(days=7))
        self.assertEqual(DB.last_due(MONDAY_9 + timedelta(days=4)), MONDAY_9)

    def test_due_until_a_batch_is_logged_then_not_until_next_monday(self) -> None:
        self.assertTrue(DB.due(MONDAY_9 + timedelta(hours=1), self.folder))
        batch_event(self.folder, MONDAY_9 + timedelta(hours=1))
        self.assertFalse(DB.due(MONDAY_9 + timedelta(hours=2), self.folder))
        self.assertFalse(DB.due(MONDAY_9 + timedelta(days=6), self.folder))
        self.assertTrue(DB.due(MONDAY_9 + timedelta(days=7), self.folder))

    def test_a_mac_asleep_on_monday_runs_it_later_in_the_week(self) -> None:
        batch_event(self.folder, MONDAY_9 - timedelta(days=7))
        self.assertTrue(DB.due(MONDAY_9 + timedelta(days=2), self.folder))

    def test_other_lane_events_do_not_count(self) -> None:
        at = MONDAY_9 + timedelta(hours=1)
        events.append("lane", "batch: x", at=at, folder=self.folder, project="ux-eight", lane="weekly")
        events.append("lane", "note", at=at, folder=self.folder, project="dependabot", lane="weekly")
        self.assertTrue(DB.due(MONDAY_9 + timedelta(hours=2), self.folder))


class Plan(unittest.TestCase):
    def test_green_lands_a_failed_check_and_a_github_bump_are_reported(self) -> None:
        p = DB.plan([pr(1), pr(2, checks="FAILURE"), pr(3, files=(".github/workflows/check.yml",))])
        self.assertEqual([x["number"] for x in p.land], [1])
        self.assertEqual([DB.why_not(x) for x in p.report], ["check fail", "changes .github/: needs a review"])

    def test_land_starts_land_py_per_pr_and_names_one_that_did_not_start(self) -> None:
        calls: list[list[str]] = []

        def run(args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
            calls.append(args)
            code = 0 if args[-1] == "1" else 2
            return subprocess.CompletedProcess(args, code, "", "" if code == 0 else "PR #2 has a commit on #9")

        p = DB.plan([pr(1), pr(2)])
        lines = DB.land(p, Path("/repo"), run)
        self.assertEqual(
            [c[1:] for c in calls], [["/repo/factory/agent/land.py", "1"], ["/repo/factory/agent/land.py", "2"]]
        )
        self.assertEqual(lines, ["#1: land started", "#2: land not started (PR #2 has a commit on #9)"])
        self.assertEqual(DB.status(p, lines), "review")
        self.assertEqual(
            DB.log_text(p, lines), "batch: landing #1; not started: #2: land not started (PR #2 has a commit on #9)"
        )

    def test_land_through_the_real_run_cmd_passes_its_own_timeout(self) -> None:
        # why: run_cmd's 60 s default and land's LAND_TIMEOUT once both reached subprocess.run (TypeError, 2026-12-07)
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(DB.subprocess, "run", return_value=done) as sp:
            lines = DB.land(DB.plan([pr(1)]), Path("/repo"))
            DB.run_cmd(["gh"])
        self.assertEqual(lines, ["#1: land started"])
        self.assertEqual([c.kwargs["timeout"] for c in sp.call_args_list], [DB.LAND_TIMEOUT, 60])

    def test_status_and_log_text(self) -> None:
        p = DB.plan([pr(1), pr(2, checks="FAILURE")])
        self.assertEqual(DB.status(p, ["#1: land started"]), "review")
        self.assertEqual(DB.log_text(p, ["#1: land started"]), "batch: landing #1; needs a look: #2 check fail")
        self.assertEqual(DB.status(DB.plan([pr(1)]), ["#1: land started"]), "running")
        self.assertEqual(DB.status(DB.plan([pr(1)]), None), "running", "a listing alone is not a failed land")
        self.assertEqual(DB.status(DB.plan([]), []), "done")
        self.assertEqual(DB.log_text(DB.plan([]), []), "batch: no open Dependabot PR")

    def test_an_unwritable_events_folder_exits_2_like_a_plan_failure(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        blocker = Path(tmp.name) / "file"
        blocker.write_text("")
        self.enterContext(mock.patch.object(DB, "open_prs", return_value=[]))
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(blocker / "events")}))
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DB.main(["--log"]), 2)
        self.assertIn("dependabot batch: log: ", err.getvalue())


if __name__ == "__main__":
    unittest.main()
