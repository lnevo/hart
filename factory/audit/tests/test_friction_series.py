"""The friction event series: wiki/projects/clean-merges.md (CM-1)."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import events  # noqa: E402
import merge_flow  # noqa: E402


def friction(folder: Path) -> list[dict[str, Any]]:
    return list(events.read(date.min, events.friction_dir(folder)))


class FrictionSeries(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_each_kind_writes_one_event_in_its_own_folder(self) -> None:
        for sub in events.FRICTION_KINDS:
            events.friction(sub, f"{sub} seen", pr=7, folder=self.tmp)
        got = friction(self.tmp)
        self.assertEqual([(e["kind"], e["sub"], e["pr"]) for e in got],
                         [("friction", s, 7) for s in events.FRICTION_KINDS])  # fmt: skip
        self.assertTrue(all(e["at"] for e in got))
        self.assertEqual(list(events.read(date.min, self.tmp)), [], "the portal's log never sees them")

    def test_once_writes_one_event_per_pr(self) -> None:
        for _ in range(3):
            events.friction("check_failed", "x", pr=7, folder=self.tmp, once=True)
        events.friction("check_failed", "x", pr=8, folder=self.tmp, once=True)
        self.assertEqual([e["pr"] for e in friction(self.tmp)], [7, 8])

    def test_an_unknown_kind_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            events.friction("other", folder=self.tmp)

    def test_events_off_writes_nothing(self) -> None:
        with mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}):
            self.assertIsNone(events.friction("conflict", "x"))

    def test_an_unwritable_folder_is_no_error(self) -> None:
        (self.tmp / "file").write_text("x")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(events.friction("conflict", "x", folder=self.tmp / "file"))
        self.assertIn("friction not written", err.getvalue())

    def test_friction_events_leave_the_clean_merge_rows_unchanged(self) -> None:
        day = date(2026, 12, 8)
        merged = [{"number": n, "title": "w", "headRefName": f"b{n}", "mergedAt": "2026-12-08T15:00:00Z",
                   "url": "u", "mergeCommit": {"oid": f"{n:040x}"}} for n in (1, 2)]  # fmt: skip
        land = {"at": "2026-12-08T10:00:00-05:00", "kind": "land", "pr": 1, "exit": 1,
                "text": "STOP: PR #1 conflicts with main: merge origin/main"}  # fmt: skip
        for sub in events.FRICTION_KINDS:
            events.friction(sub, f"STOP: PR #2 conflicts with main ({sub})", pr=2, folder=self.tmp)
        noisy = [land, *friction(self.tmp)]
        _, plain = merge_flow.build([land], [], merged, [], day, 14)
        _, with_friction = merge_flow.build(noisy, [], merged, [], day, 14)
        self.assertEqual(with_friction["days"], plain["days"])
        self.assertEqual((plain["days"][-1]["merges"], plain["days"][-1]["clean"]), (2, 1))


if __name__ == "__main__":
    unittest.main()
