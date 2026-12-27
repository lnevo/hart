# why: factory-features L3, owed.py

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest import mock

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


class Inbox(unittest.TestCase):
    def test_a_waiting_question_prints_nothing_in_the_block_and_a_ticket_still_does(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"HART_EVENTS_DIR": f"{tmp}/events", "HART_DECISIONS_FILE": f"{tmp}/decisions/answers.jsonl"}
            with mock.patch.dict(os.environ, env):
                hartlib.root.use("factory/agent")
                import decisions
                import events

                events.append("ask", "Keep it?", at=NOW, id="D1205-aaaa", options=["Yes", "No"])
                self.assertEqual([q["id"] for q in decisions.recent_questions(NOW)], ["D1205-aaaa"])
                self.assertEqual(owed.bulletin_lines(NOW), [])
                path = decisions.side_file("tickets.jsonl")
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps({"id": "T9", "at": NOW.isoformat(), "text": "Check the page"}) + "\n")
                self.assertEqual(
                    owed.bulletin_lines(NOW), ["Owner tickets waiting (1):", "  ticket T9 (0m): Check the page"]
                )

    def test_a_ticket_list_that_cannot_be_read_never_breaks_the_start(self):
        hartlib.root.use("factory/agent")
        import decisions_side

        for err in (OSError("gone"), ValueError("bad"), KeyError("id")):
            with mock.patch.object(decisions_side, "open_tickets", side_effect=err):
                self.assertEqual(owed.bulletin_lines(NOW), [])

    def test_empty(self):
        self.assertEqual(owed.inbox_lines([], NOW), [])

    def test_long_text_clipped(self):
        t = {"id": "T2", "at": NOW.isoformat(), "text": "x" * 300}
        self.assertLessEqual(len(owed.inbox_lines([t], NOW)[1]), 160)

    def test_oldest_first_and_overflow_line(self):
        ts = [{"id": f"T{n}", "at": NOW.isoformat(), "text": "t"} for n in range(owed.CAP + 2)]
        ts.append({"id": "Told", "sent": (NOW - timedelta(days=1)).isoformat(), "text": "old"})
        lines = owed.inbox_lines(ts, NOW)
        self.assertEqual(len(lines), owed.CAP + 2)
        self.assertEqual(lines[1], "  ticket Told (1d): old")
        self.assertEqual(lines[-1], "  ... 3 more")

    def test_stale_and_closed_tickets_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            ages = {"T1": timedelta(days=9), "T2": timedelta(hours=1), "T3": timedelta(hours=1)}
            rows = [{"id": tid, "at": (NOW - age).isoformat(), "text": "t"} for tid, age in ages.items()]
            Path(tmp, "tickets.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            Path(tmp, "ticket-closed.jsonl").write_text(json.dumps({"id": "T3"}) + "\n")
            with mock.patch.dict(os.environ, {"HART_DECISIONS_FILE": f"{tmp}/answers.jsonl"}):
                self.assertEqual(owed.owner_items(NOW), [rows[1]])

    def test_a_ticket_with_only_sent_is_timed_by_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            ages = {"Old": timedelta(days=9), "New": timedelta(hours=1), "Shut": timedelta(hours=1)}
            rows = [{"id": tid, "sent": (NOW - age).isoformat(), "text": tid} for tid, age in ages.items()]
            Path(tmp, "tickets.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            Path(tmp, "ticket-closed.jsonl").write_text(json.dumps({"id": "Shut"}) + "\n")
            with mock.patch.dict(os.environ, {"HART_DECISIONS_FILE": f"{tmp}/answers.jsonl"}):
                sys.path.insert(0, str(ROOT / "factory/agent"))
                self.addCleanup(sys.path.remove, str(ROOT / "factory/agent"))
                import decisions_side

                self.assertEqual(decisions_side.open_tickets(NOW), [rows[1]])
                self.assertEqual(owed.inbox_lines(owed.owner_items(NOW), NOW)[1:], ["  ticket New (1h): New"])


if __name__ == "__main__":
    unittest.main()
