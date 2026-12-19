from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import plan_pct  # noqa: E402

TZ = timezone(timedelta(hours=-5))


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=TZ)


class PlanPctTest(unittest.TestCase):
    def test_week_start_is_the_thursday_before_the_reset(self) -> None:
        self.assertEqual(plan_pct.week_start(at("2026-12-19T10:29:00")), at("2026-12-17T19:00:00"))
        self.assertEqual(plan_pct.week_start(at("2026-12-24T20:00:00")), at("2026-12-24T19:00:00"))

    def test_seed_reading_is_under_the_line(self) -> None:
        reading = plan_pct.make("16", "", at("2026-12-19T10:29:00"))
        text, over = plan_pct.verdict(reading)
        self.assertFalse(over)
        self.assertIn("line 19.7%", text)
        self.assertIn("under by 3.7", text)

    def test_over_the_line(self) -> None:
        text, over = plan_pct.verdict(plan_pct.make("30%", "", at("2026-12-19T10:29:00")))
        self.assertTrue(over)
        self.assertIn("OVER by", text)

    def test_line_stops_at_80(self) -> None:
        self.assertEqual(plan_pct.allowed(at("2026-12-24T18:00:00")), 80.0)

    def test_bad_values_are_refused(self) -> None:
        for pct in ("", "x", "-1", "101", "nan", "inf"):
            with self.assertRaises(plan_pct.PlanError):
                plan_pct.make(pct, "", at("2026-12-19T10:29:00"))
        with self.assertRaises(plan_pct.PlanError):
            plan_pct.make("5", "a\tb", at("2026-12-19T10:29:00"))

    def test_append_read_and_unreadable(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "plan-pct.tsv"
            self.assertEqual(plan_pct.read(path), ([], 0))
            plan_pct.append(path, plan_pct.make("16", "usage", at("2026-12-19T10:29:00")))
            with path.open("a", encoding="utf-8") as f:
                f.write("junk\n2026-12-19T11:00:00\t5\tno offset\n")
            readings, bad = plan_pct.read(path)
            self.assertEqual((len(readings), bad), (1, 2))
            self.assertEqual(readings[0].pct, 16.0)

    def test_due_slots(self) -> None:
        seed = [plan_pct.make("16", "", at("2026-12-19T10:29:00"))]
        self.assertTrue(plan_pct.due([], at("2026-12-19T10:30:00")))
        self.assertFalse(plan_pct.due(seed, at("2026-12-19T12:00:00")))
        self.assertTrue(plan_pct.due(seed, at("2026-12-19T18:01:00")))
        self.assertTrue(plan_pct.due(seed, at("2026-12-20T06:00:00")))

    def test_ask_line_has_no_figure(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "p.tsv"
            self.assertIn("plan %", plan_pct.ask_line(path, at("2026-12-19T10:30:00")) or "")
            plan_pct.append(path, plan_pct.make("16", "", at("2026-12-19T10:29:00")))
            self.assertIsNone(plan_pct.ask_line(path, at("2026-12-19T12:00:00")))

    def test_main_add_and_check(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "p.tsv"
            import os
            from unittest import mock

            with mock.patch.dict(os.environ, {"HART_PLAN_PCT": str(path)}):
                self.assertEqual(plan_pct.main(["check"]), 1)
                self.assertEqual(plan_pct.main(["add", "--pct", "16", "--at", "2026-12-19T10:29:00-05:00"]), 0)
                self.assertEqual(plan_pct.main(["add", "--pct", "99", "--at", "2026-12-19T10:30:00-05:00"]), 1)
                self.assertEqual(plan_pct.main(["add", "--pct", "5", "--at", "2026-12-19T10:30:00"]), 2)
                self.assertEqual(plan_pct.main(["check"]), 1)


if __name__ == "__main__":
    unittest.main()
