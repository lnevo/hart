"""Owner alarms: lane P-L29 of wiki/projects/process-reset.md, then decision 5 of housekeeping-rest (lane HK-L5)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory")
import events  # noqa: E402
import owner_notify as N  # noqa: E402

NOW = datetime.fromisoformat("2026-12-05T22:00:00-05:00")


def run_of(ident: int, conclusion: str, event: str = "push") -> dict[str, Any]:
    return {"databaseId": ident, "conclusion": conclusion, "status": "completed", "event": event}


class MainRed(unittest.TestCase):
    def test_two_failures_in_a_row_notify_once_per_streak(self) -> None:
        found = N.main_red([run_of(3, "failure"), run_of(2, "failure"), run_of(1, "success")])
        self.assertEqual([n.key for n in found], ["main-red:2"])
        longer = N.main_red([run_of(4, "timed_out"), run_of(3, "failure"), run_of(2, "failure"), run_of(1, "success")])
        self.assertEqual([n.key for n in longer], ["main-red:2"])

    def test_one_failure_or_a_green_between_is_not_red(self) -> None:
        self.assertEqual(N.main_red([run_of(3, "failure"), run_of(2, "success"), run_of(1, "failure")]), [])
        self.assertEqual(N.main_red([run_of(1, "failure")]), [])

    def test_cancelled_running_and_pull_request_runs_do_not_count(self) -> None:
        runs = [run_of(5, ""), run_of(4, "failure"), run_of(3, "cancelled"), run_of(2, "failure")]
        self.assertEqual([n.key for n in N.main_red(runs)], ["main-red:2"])
        self.assertEqual(N.main_red([run_of(2, "failure"), run_of(1, "failure", "pull_request")]), [])


class Check(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for patch in (
            mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.folder)}),
            mock.patch.object(N, "PORTAL_STAMP", self.folder / "last-build.json"),
            mock.patch.object(N, "PORTAL_SEEN", self.folder / "stale-seen.json"),
        ):
            self.enterContext(patch)

    def red(self, args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        runs = json.dumps([run_of(3, "failure"), run_of(2, "failure"), run_of(1, "success")])
        return subprocess.CompletedProcess([], 0, runs if "run list" in " ".join(args) else "", "")

    def raised(self) -> list[str]:
        return [str(e["key"]) for e in events.read(NOW.date() - timedelta(days=1), self.folder, kinds=("notice",))]

    def test_each_alarm_is_raised_once_as_an_event(self) -> None:
        lines = N.check(False, NOW, self.red)
        self.assertEqual(self.raised(), ["main-red:2"], lines)
        self.assertEqual(N.check(False, NOW, self.red), ["owner alarms: none new"])
        self.assertEqual(len(self.raised()), 1)


class SessionLines(unittest.TestCase):
    def setUp(self) -> None:
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(tmp) / "events"
        self.shown = Path(tmp) / "shown"
        self.stamp = Path(tmp) / "last-build.json"

    def lines(self, session: str, code: int = 1, out: str = "") -> list[str]:
        def run(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, code, out if "code-scanning" in " ".join(args) else "", "")

        return N.session_lines(session, NOW, self.folder, self.shown, self.stamp, run)

    def test_an_alert_closed_on_github_is_shown_to_no_later_session(self) -> None:
        fields = {"trigger": "security-alert", "key": "security-alert:code-scanning:42"}
        events.append("notice", "alert 42", at=NOW - timedelta(hours=1), folder=self.folder, **fields)
        self.assertIn("still open at 22:00", self.lines("s1", 0, "42 https://x Bad regexp\n")[1])
        self.assertIn("not rechecked", self.lines("s2")[1], "GitHub did not answer")
        self.assertEqual(self.lines("s3", 0), [])
        self.assertEqual(self.lines("s4"), [], "closed stays closed without asking GitHub")

    def test_an_alarm_is_shown_once_per_session_as_plain_lines(self) -> None:
        fields = {"trigger": "main-red", "key": "main-red:2"}
        events.append("notice", "text of main-red:2", at=NOW - timedelta(hours=1), folder=self.folder, **fields)
        first = self.lines("s1")
        seen = " (seen 2026-12-05 21:00, not rechecked)"
        self.assertEqual(first, [N.SHOWN_HEAD, f"  text of main-red:2{seen}"])
        self.assertNotIn("AskUserQuestion", "\n".join(first))
        self.assertEqual(self.lines("s1"), [], "the same session is not told twice")
        self.assertEqual(self.lines("s2")[1:], [f"  text of main-red:2{seen}"], "another session is told once too")


if __name__ == "__main__":
    unittest.main()
