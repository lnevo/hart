"""Waves by the day, and a cleared ETA is no data gap (wiki/projects/housekeeping-rest.md, HK-L5)."""

from __future__ import annotations

import sys
import unittest
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status", "factory/audit/tests")
import lanes  # noqa: E402
import waves  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 9, 15, 0, tzinfo=TZ)


def at(hhmm: str, day: int = 9) -> str:
    return f"2026-12-{day:02d}T{hhmm}:00-05:00"


class ClearedEtaNoGap(unittest.TestCase):
    def gaps(self, ln: work.Lane, status: str) -> list[str]:
        p, row = {"id": "p", "status": "running"}, {**asdict(ln), "status": status}
        return [c.name for c in work_check.CHECKS if c.scope == "lane" and c.gap(p, row)]

    def test_a_cleared_eta_is_not_a_data_gap(self) -> None:
        ln = work.Lane("P-L1", status="running", what="x", eta_cleared=True)
        for status in ("running", "review", "ci"):
            with self.subTest(status=status):
                self.assertEqual([g for g in self.gaps(ln, status) if "eta" in g], [])

    def test_a_lane_that_never_had_an_eta_is_still_a_gap(self) -> None:
        ln = work.Lane("P-L1", status="running", what="x")
        self.assertIn("eta", self.gaps(ln, "running"))
        self.assertIn("step_eta", self.gaps(ln, "review"))


class Known(unittest.TestCase):
    def test_make_wt_still_refuses_a_project_with_no_page(self) -> None:
        with self.assertRaises(lanes.LaneError):
            lanes.require_project("no-such-page-here", unowned=True)


def t(hhmm: str, day: int = 9) -> datetime:
    return datetime.fromisoformat(at(hhmm, day))


class Group(unittest.TestCase):
    # why: F31 of wiki/projects/process-followups.md replaced the Unowned day view (unowned.settle) with waves
    def test_overlapping_spans_are_one_wave_and_a_start_after_the_end_opens_the_next(self) -> None:
        spans = [(t("08:00"), t("09:00"), "a"), (t("08:30"), t("10:00"), "b"), (t("10:00"), None, "c")]
        got = waves.group([*spans, (t("11:00"), t("11:30"), "d")], NOW)
        self.assertEqual([(w.items, w.n, w.end) for w in got], [(["a", "b"], 1, t("10:00")), (["c", "d"], 2, None)])

    def test_numbers_restart_on_each_local_day(self) -> None:
        got = waves.group([(t("23:00", 8), t("23:30", 8), "a"), (t("08:00"), t("08:10"), "b")], NOW)
        self.assertEqual([(w.day.isoformat(), w.n) for w in got], [("2026-12-08", 1), ("2026-12-09", 1)])
        self.assertEqual([waves.title("Unowned", w) for w in got], ["Unowned · 8 Dec #1", "Unowned · 9 Dec #1"])

    def test_no_spans_is_no_wave(self) -> None:
        self.assertEqual(waves.group([], NOW), [])


if __name__ == "__main__":
    unittest.main()
