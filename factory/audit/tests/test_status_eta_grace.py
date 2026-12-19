"""Lane T5 of wiki/projects/headquarters.md: the alert bell's overdue grace comes from how late lanes ran."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status")
import eta_grace  # noqa: E402


def eta_time(eta: str, given: str) -> str:
    # why: the real reader is work_state.eta_at; here an ETA is the same day as the note
    return given[:11] + eta + ":00"


def lane(i: int, eta: str, ended: str) -> list[dict[str, Any]]:
    base = {"project": "p", "lane": f"L{i}"}
    return [
        {**base, "kind": "note", "eta": eta, "at": "2026-12-10T08:00:00"},
        {**base, "kind": "lane", "status": "merged", "at": f"2026-12-10T{ended}:00"},
    ]


class EtaGraceTest(unittest.TestCase):
    def test_lateness_is_minutes_past_eta_and_early_is_zero(self) -> None:
        evs = lane(1, "10:00", "10:25") + lane(2, "10:00", "09:40")
        self.assertEqual(sorted(eta_grace.lateness(evs, eta_time)), [0.0, 25.0])

    def test_lane_with_no_eta_or_still_open_is_skipped(self) -> None:
        evs = [{"project": "p", "lane": "A", "kind": "lane", "status": "merged", "at": "2026-12-10T10:00:00"}]
        evs += lane(2, "10:00", "10:05")[:1]
        self.assertEqual(eta_grace.lateness(evs, eta_time), [])

    def test_few_lanes_give_the_floor(self) -> None:
        got = eta_grace.build(lane(1, "10:00", "11:30"), eta_time)
        self.assertEqual((got["minutes"], got["lanes"]), (eta_grace.FLOOR, 1))

    def test_grace_is_the_75th_percentile_between_floor_and_ceiling(self) -> None:
        self.assertEqual(eta_grace.grace([0, 0, 0, 20, 40, 40, 40, 40])["minutes"], 40)
        self.assertEqual(eta_grace.grace([0.0] * 8)["minutes"], eta_grace.FLOOR)
        self.assertEqual(eta_grace.grace([300.0] * 8)["minutes"], eta_grace.CEIL)

    def test_a_lane_forgotten_for_days_does_not_count(self) -> None:
        evs = lane(1, "10:00", "10:05")
        evs[1]["at"] = "2026-12-14T10:00:00"
        self.assertEqual(eta_grace.lateness(evs, eta_time), [])


if __name__ == "__main__":
    unittest.main()
