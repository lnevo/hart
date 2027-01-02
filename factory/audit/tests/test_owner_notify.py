"""Owner alarms: lane P-L29 of archive/history/wiki/projects/process-reset.md, then decision 5 of housekeeping-rest (lane HK-L5)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory")
import events  # noqa: E402
import owner_notify as N  # noqa: E402

NOW = datetime.fromisoformat("2026-12-05T22:00:00-05:00")


class Check(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for patch in (
            mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.folder)}),
            mock.patch.object(N, "PORTAL_STAMP", self.folder / "last-build.json"),
            mock.patch.object(N, "PORTAL_SEEN", self.folder / "stale-seen.json"),
        ):
            self.enterContext(patch)

    def raised(self) -> list[str]:
        return [str(e["key"]) for e in events.read(NOW.date() - timedelta(days=1), self.folder, kinds=("notice",))]

    def test_each_alarm_is_raised_once_as_an_event(self) -> None:
        built = (NOW - timedelta(hours=1)).isoformat()
        N.PORTAL_STAMP.write_text(json.dumps({"built": built}))
        N.PORTAL_SEEN.write_text(json.dumps({"built": built, "at": (NOW - timedelta(minutes=30)).isoformat()}))
        lines = N.check(False, NOW)
        self.assertEqual(self.raised(), [f"portal-stale:{built}"], lines)
        self.assertEqual(N.check(False, NOW), ["owner alarms: none new"])
        self.assertEqual(len(self.raised()), 1)


class SweepStops(unittest.TestCase):
    def test_a_failed_sweep_and_a_refused_worktree_reach_the_bell_and_live_work_does_not(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.assertEqual(N.sweep_stops(NOW, folder), [])
        since = (NOW - timedelta(hours=5)).isoformat()
        rows = [("refused", "kept"), ("reused", "kept"), ("busy", "waiting"), ("merged", "removed")]
        entries = [{"path": f"/w/{r}", "branch": f"agent/claude/{r}", "reason": r, "action": a, "since": since}
                   for r, a in rows]  # fmt: skip
        (folder / "sweep.json").write_text(json.dumps(entries))
        os.utime(folder / "sweep.json", (NOW.timestamp(), NOW.timestamp()))
        last = {"steps": {"sweep": {"ok": False, "time": "2026-12-05T21:07:46-0500"}}}
        (folder / "last.json").write_text(json.dumps(last))
        found = N.sweep_stops(NOW, folder)
        self.assertEqual([s["id"] for s in found], ["sweep-failed-2026-12-05", "sweep-refused"])
        self.assertEqual(found[1]["what"], "The sweep cannot clear worktree refused")


class SessionLines(unittest.TestCase):
    def setUp(self) -> None:
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(tmp) / "events"
        self.shown = Path(tmp) / "shown"
        self.stamp = Path(tmp) / "last-build.json"
        self.stops = Path(tmp) / "stops.json"

    def lines(self, session: str) -> list[str]:
        return N.session_lines(session, NOW, self.folder, self.shown, self.stamp, self.stops)

    def test_an_alarm_is_shown_once_per_session_as_plain_lines(self) -> None:
        fields = {"trigger": "api-balance-old", "key": "api-balance-old:2"}
        events.append("notice", "balance", at=NOW - timedelta(hours=1), folder=self.folder, **fields)
        text = "  balance (seen 2026-12-05 21:00, not rechecked)"
        self.assertEqual(self.lines("s1"), [N.SHOWN_HEAD, text])
        self.assertEqual(self.lines("s1"), [], "the same session is not told twice")
        self.assertEqual(self.lines("s2")[1:], [text], "another session is told once too")
        N.resolve("api-balance-old", NOW, self.folder, self.shown)
        self.assertEqual(self.lines("s3"), [], "a new balance closes the reminder")

    def test_a_failed_site_deploy_is_dropped_once_a_later_deploy_holds_its_commit(self) -> None:
        fields = {"trigger": N.SITE_FAILED, "key": f"{N.SITE_FAILED}:{'a' * 40}"}
        events.append("notice", "failed", at=NOW - timedelta(hours=1), folder=self.folder, **fields)
        main = self.stops.parent
        with mock.patch.object(N, "main_checkout", return_value=main), mock.patch.object(N.subprocess, "run") as git:
            git.return_value.returncode = 0
            for finished, shown in ((NOW - timedelta(hours=2), True), (NOW, False)):
                record = {"deploy": {"commit": "b" * 40, "finished": finished.isoformat()}}
                (main / ".deploy-manifest.json").write_text(json.dumps(record))
                self.assertEqual(bool(self.lines(f"s{shown}")), shown)

    def test_only_what_the_bell_has_open_is_shown(self) -> None:
        stop = {"id": "codeql-42", "what": "CodeQL: x", "at": NOW.isoformat(), "ended": "", "url": "https://e/42"}
        self.stops.write_text(json.dumps({"at": NOW.timestamp(), "stops": [stop]}))
        self.assertIn("CodeQL: x, open on GitHub at", self.lines("s1")[1])
        self.assertEqual(self.lines("s1"), [])
        self.stops.write_text(json.dumps({"at": NOW.timestamp(), "stops": [stop | {"ended": NOW.isoformat()}]}))
        self.assertEqual(self.lines("s2"), [])


if __name__ == "__main__":
    unittest.main()
