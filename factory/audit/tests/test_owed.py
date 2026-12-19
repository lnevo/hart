# why: factory-features L10 and L3, owed.py

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("owed_under_test", ROOT / "factory/agent/owed.py")
assert spec and spec.loader
owed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owed)

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


class AfterMerge(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "after-merge.jsonl"

    def tearDown(self):
        self.dir.cleanup()

    def test_steps_from_body_inline_and_list(self):
        body = "Brief: x\n\nAfter merge: deploy the site\n\nAfter merge:\n- re-upload the sheet\n- desk-state line\n\nOther"
        self.assertEqual(owed.steps_from_body(body), ["deploy the site", "re-upload the sheet", "desk-state line"])
        self.assertEqual(owed.steps_from_body("no steps here"), [])

    def test_add_once_then_done(self):
        self.assertEqual(owed.add(7, "deploy", NOW, self.path), "7-1")
        self.assertIsNone(owed.add(7, "deploy", NOW, self.path))
        self.assertEqual(owed.add(7, "re-upload", NOW, self.path), "7-2")
        self.assertTrue(owed.done("7-1", NOW, self.path))
        self.assertFalse(owed.done("9-9", NOW, self.path))
        self.assertEqual([s["id"] for s in owed.open_steps(self.path)], ["7-2"])

    def test_owed_lines_show_age_and_vanish_when_done(self):
        owed.add(7, "deploy the site", NOW - timedelta(hours=3), self.path)
        lines = owed.owed_lines(NOW, self.path)
        self.assertEqual(lines[0], owed.HEAD)
        self.assertEqual(lines[1], "  7-1 (PR #7, 3h): deploy the site")
        owed.done("7-1", NOW, self.path)
        self.assertEqual(owed.owed_lines(NOW, self.path), [])

    def test_missing_or_bad_file_is_empty(self):
        self.assertEqual(owed.owed_lines(NOW, self.path), [])
        self.path.write_text("not json\n[1]\n")
        self.assertEqual(owed.owed_lines(NOW, self.path), [])

    def test_cap(self):
        for n in range(owed.CAP + 3):
            owed.add(1, f"step {n}", NOW, self.path)
        lines = owed.owed_lines(NOW, self.path)
        self.assertEqual(len(lines), owed.CAP + 2)
        self.assertIn("3 more", lines[-1])


class Inbox(unittest.TestCase):
    def test_recommended_first_age_and_oldest_first(self):
        q = {
            "id": "D1",
            "at": (NOW - timedelta(days=2)).isoformat(),
            "project": "p",
            "lane": "L1",
            "text": "Allow strict=false?",
            "options": ["Yes", "No"],
        }
        t = {"id": "T9", "sent": (NOW - timedelta(minutes=5)).isoformat(), "text": "Check the page"}
        lines = owed.inbox_lines([q], [t], NOW)
        self.assertEqual(lines[0], "Waiting on the owner (2; recommended option first):")
        self.assertEqual(lines[1], "  D1 (2d, p L1): Allow strict=false? -> recommend: Yes")
        self.assertEqual(lines[2], "  ticket T9 (5m): Check the page")

    def test_empty(self):
        self.assertEqual(owed.inbox_lines([], [], NOW), [])

    def test_long_text_clipped(self):
        q = {"id": "D2", "at": NOW.isoformat(), "text": "x" * 300, "options": []}
        self.assertLessEqual(len(owed.inbox_lines([q], [], NOW)[1]), 160)

    def test_overflow_line(self):
        qs = [{"id": f"D{n}", "at": NOW.isoformat(), "text": "q"} for n in range(owed.CAP + 2)]
        lines = owed.inbox_lines(qs, [], NOW)
        self.assertEqual(len(lines), owed.CAP + 2)
        self.assertEqual(lines[-1], "  ... 2 more")

    def test_stale_tickets_dropped(self):
        old = {"id": "T1", "at": (NOW - timedelta(days=9)).isoformat(), "text": "old"}
        new = {"id": "T2", "at": (NOW - timedelta(hours=1)).isoformat(), "text": "new"}
        self.assertEqual(owed.fresh_tickets([old, new], NOW), [new])

    def test_closed_tickets_dropped(self):
        new = {"id": "T2", "at": (NOW - timedelta(hours=1)).isoformat(), "text": "new"}
        self.assertEqual(owed.fresh_tickets([new], NOW, {"T2"}), [])


class NegativeSteps(unittest.TestCase):
    def test_none_is_not_a_step(self):
        for word in ("none.", "None", "n/a", "N/A.", "nothing", "-"):
            self.assertEqual(owed.steps_from_body(f"After merge: {word}"), [], word)

    def test_real_step_kept(self):
        self.assertEqual(owed.steps_from_body("After merge: run deploy"), ["run deploy"])


if __name__ == "__main__":
    unittest.main()
