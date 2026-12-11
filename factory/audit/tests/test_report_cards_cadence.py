from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import report_cards_cadence as cadence  # noqa: E402

TODAY = date(2026, 12, 9)
REC = {
    "provenance": {"commit": "abc123", "rubric": "r", "measures": "m"},
    "cards": {
        "code": {"value": 9.5, "letter": "A", "areas": [], "incomplete": []},
        "data": {"value": None, "letter": "incomplete", "areas": [], "incomplete": ["drift_clean_share"]},
    },
}


class Daily(unittest.TestCase):
    def setUp(self) -> None:
        self.out = Path(tempfile.mkdtemp(prefix="cards-daily-"))
        self.runs = 0

    def run_ok(self) -> dict:
        self.runs += 1
        return REC

    def run_fail(self) -> dict:
        self.runs += 1
        raise RuntimeError("measure failed")

    def test_runs_once_a_day(self) -> None:
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: measured abc123")
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: not due")
        self.assertEqual(self.runs, 1)
        self.assertEqual(cadence.daily(self.out, self.run_ok, date(2026, 12, 10)), "daily: measured abc123")
        self.assertEqual(self.runs, 2)

    def test_writes_what_the_portal_shows(self) -> None:
        cadence.daily(self.out, self.run_ok, TODAY)
        got = cadence.daily_cards(self.out)
        assert got is not None
        self.assertEqual(got["commit"], "abc123")
        self.assertEqual(got["cards"]["code"], {"value": 9.5, "letter": "A", "incomplete": []})
        self.assertEqual(got["cards"]["data"]["incomplete"], ["drift_clean_share"])
        self.assertNotIn("areas", got["cards"]["code"])

    def test_a_failed_run_waits_before_trying_again(self) -> None:
        with self.assertRaises(RuntimeError):
            cadence.daily(self.out, self.run_fail, TODAY)
        self.assertIsNone(cadence.daily_cards(self.out))
        self.assertFalse((self.out / "daily.lock").exists())
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: not due")
        stamp = self.out / "daily.stamp"
        got = json.loads(stamp.read_text())
        stamp.write_text(json.dumps({**got, "at": time.time() - cadence.RETRY_S - 1}))
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: measured abc123")

    def test_a_live_lock_skips_and_a_dead_one_is_taken(self) -> None:
        lock = self.out / "daily.lock"
        lock.mkdir(parents=True)
        (lock / "pid").write_text("1\n")
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: a run is still going")
        (lock / "pid").write_text("999999999\n")
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: measured abc123")

    def test_no_or_broken_daily_file_is_none(self) -> None:
        self.assertIsNone(cadence.daily_cards(self.out))
        (self.out / "daily.json").write_text("{not json")
        self.assertIsNone(cadence.daily_cards(self.out))


class HandCheck(unittest.TestCase):
    GRADES = {f"tools/f{i}.py": i / 10 for i in range(40)}

    def test_the_draw_is_fixed_for_a_month_and_sorted_lowest_first(self) -> None:
        a = cadence.hand_sample(self.GRADES, "2026-12")
        self.assertEqual(a, cadence.hand_sample(self.GRADES, "2026-12"))
        self.assertNotEqual(a, cadence.hand_sample(self.GRADES, "2027-01"))
        self.assertEqual(len(a), cadence.HAND_FILES)
        self.assertEqual([g for _, g in a], sorted(g for _, g in a))

    def test_fewer_files_than_the_draw(self) -> None:
        self.assertEqual(len(cadence.hand_sample({"a.py": 3.0}, "2026-12")), 1)

    def test_due_from_the_first_date_when_never_done_or_a_month_after_the_last(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="cards-hand-"))
        log = root / cadence.HAND_LOG
        log.parent.mkdir(parents=True)
        log.write_text(",".join(cadence.HAND_COLUMNS) + "\n")
        self.assertIsNone(cadence.hand_check_line(root, date(2026, 12, 30)))
        self.assertIn("last never", cadence.hand_check_line(root, cadence.HAND_FIRST_DUE) or "")
        log.write_text(log.read_text() + "2026-11-20,abc,10,9,none\n")
        self.assertIsNone(cadence.hand_check_line(root, TODAY))
        self.assertIn("last 2026-11-20", cadence.hand_check_line(root, date(2026, 12, 21)) or "")

    def test_the_log_is_tracked_with_its_columns(self) -> None:
        log = hartlib.root.REPO_ROOT / cadence.HAND_LOG
        self.assertEqual(log.read_text(encoding="utf-8").splitlines()[0], ",".join(cadence.HAND_COLUMNS))


if __name__ == "__main__":
    unittest.main()
