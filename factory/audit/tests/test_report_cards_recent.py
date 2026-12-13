"""The recent figure beside each windowed report-card measure: wiki/projects/process-followups.md, lane F11."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

import friction  # noqa: E402
import report_cards_recent as rr  # noqa: E402
import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_table as tables  # noqa: E402

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
TODAY = date(2026, 12, 11)


def stamp(hours_ago: float) -> str:
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def samples(*hours: float) -> list[rr.Sample]:
    return [rr.Sample(stamp(h), 1, h) for h in hours]


def pr(number: int, body: str, hours_ago: float, merged: bool = True) -> dict:
    at = stamp(hours_ago)
    return {"number": number, "body": body, "mergedAt": at if merged else None, "closedAt": at, "state": "MERGED"}


class Choose(unittest.TestCase):
    def test_the_last_24_hours_when_they_hold_more_than_the_last_20(self) -> None:
        got, basis = rr.choose(samples(*[0.5 * n for n in range(1, 31)]), NOW)
        self.assertEqual((len(got), basis), (30, "24 hours"))

    def test_the_last_20_when_the_24_hours_hold_fewer(self) -> None:
        got, basis = rr.choose(samples(*[3 * n for n in range(1, 31)]), NOW)
        self.assertEqual((len(got), basis), (20, "last 20"))
        self.assertEqual(min(s.data for s in got), 3)

    def test_a_tie_takes_the_24_hours(self) -> None:
        got, basis = rr.choose(samples(*[1 * n for n in range(1, 21)]), NOW)
        self.assertEqual((len(got), basis), (20, "24 hours"))

    def test_a_day_sample_counts_when_its_day_touches_the_24_hours(self) -> None:
        now = datetime(2026, 12, 11, 12, 0).astimezone()
        self.assertTrue(rr.in_last_day("2026-12-10", now))
        self.assertTrue(rr.in_last_day("2026-12-11", now))
        self.assertFalse(rr.in_last_day("2026-12-09", now))

    def test_fewer_than_the_minimum_samples_is_n_a(self) -> None:
        self.assertIsNone(rr.figure(samples(1, 2, 3, 4), NOW, lambda g: 1.0))
        self.assertEqual(rr.figure(samples(1, 2, 3, 4, 5), NOW, lambda g: 1.0)["samples"], 5)

    def test_a_findings_figure_weighs_each_pr_by_its_findings(self) -> None:
        prs = [
            pr(1, "Lane: P-L1\nReviewed: 4 findings, 2 confirmed", 2),
            pr(2, "Lane: P-L2\nReviewed: 2 findings, 2 confirmed", 30),
            pr(3, "no review line", 1),
        ]
        got = rr.findings(prs, "2026-12-01", NOW)
        self.assertEqual((got["samples"], got["basis"]), (6, "last 20"))
        self.assertAlmostEqual(got["value"], 4 / 6)


class Measures(unittest.TestCase):
    def test_lane_first_time_share_counts_a_reland_as_not_first_time(self) -> None:
        prs = [
            pr(1, "Lane: P-L1", 40, merged=False),
            pr(2, "Lane: P-L1", 30),
            pr(3, "Lane: P-L2", 20),
            pr(4, "Lane: P-L3", 10),
            pr(5, "Lane: P-L4", 5),
        ]
        got = rr.lanes(prs, "2026-12-01", NOW)
        self.assertEqual(got["samples"], 5)
        self.assertAlmostEqual(got["value"], 3 / 5)

    def test_event_measures_use_the_same_events_as_the_window(self) -> None:
        events = [
            friction.Event(f"2026-12-{d:02d}", "land", "refused" if d % 5 == 0 else "merged, main green")
            for d in range(1, 11)
        ]
        events += [friction.Event("2026-12-11", "land", "main red")] * 1
        events += [friction.Event("2026-12-10", "block", "h: r", sort="false" if n < 3 else "real") for n in range(8)]
        events += [friction.Event("2026-12-09", "turn limit", "agent", key=f"k{n}") for n in range(2)]
        got = rr.from_events(events, TODAY, NOW)
        self.assertEqual(got["refused_per_100_lands"]["basis"], "last 20")
        self.assertAlmostEqual(got["refused_per_100_lands"]["value"], 100 * 2 / 11)
        self.assertAlmostEqual(got["allowed_on_retry_share"]["value"], 3 / 8)
        self.assertEqual(got["turn_limit_stops"]["value"], 2)
        self.assertEqual(got["turn_limit_stops"]["basis"], "last 20")
        self.assertNotIn("main_red_days", got)  # why: main red is scored by fault key (D1213-29dc), not red days

    def test_a_source_with_too_few_samples_is_n_a(self) -> None:
        got = rr.from_events([friction.Event("2026-12-10", "block", "h: r", sort="false")], TODAY, NOW)
        self.assertIsNone(got["allowed_on_retry_share"])
        self.assertIsNone(got["refused_per_100_lands"])

    def test_launch_figures_share_one_span(self) -> None:
        rows = [["2026-12-%02d" % d, "general-purpose" if d % 2 else "builder"] for d in range(1, 11)]
        stops = [rr.Sample(f"2026-12-{d:02d}", 1, None) for d in (2, 8, 9)]
        got = rr.from_launches(rows, stops, NOW)
        self.assertAlmostEqual(got["general_purpose_share"]["value"], 0.5)
        self.assertAlmostEqual(got["stops_per_100_launches"]["value"], 100 * 3 / 10)
        self.assertIsNone(rr.from_launches(rows[:3], stops, NOW)["stops_per_100_launches"])

    def test_reverts_are_counted_since_the_oldest_merge_chosen(self) -> None:
        merged = [stamp(h) for h in (1, 2, 3, 4, 5, 6)]
        got = rr.from_git(merged, [stamp(1.5), stamp(100)], NOW)
        self.assertAlmostEqual(got["value"], 100 / 6)
        self.assertIsNone(rr.from_git(merged[:3], [], NOW))


class Unscored(unittest.TestCase):
    RUBRIC = {"data": {"Drift": {"drift_clean_share": [[1, 10], [0.5, 5]]}}}
    GOT = {
        "commit": "abc",
        "window": {"since": "2026-12-05", "until": "2026-12-11"},
        "measures": {"tree": {"drift_clean_share": 0.75}, "window": {"false_block_share": 0.088}, "machine": {}},
    }

    def with_recent(self) -> dict:
        got = copy.deepcopy(self.GOT)
        got["recent"] = {"false_block_share": {"value": 0.5, "samples": 9, "basis": "24 hours"}}
        return got

    def test_a_record_scores_the_same_with_and_without_its_recent_block(self) -> None:
        a, b = self.GOT, self.with_recent()
        self.assertEqual(v2.flat(a), v2.flat(b))
        self.assertEqual(v2.score(v2.flat(a), self.RUBRIC), v2.score(v2.flat(b), self.RUBRIC))
        self.assertEqual(v2.provenance(a, "r")["measures"], v2.provenance(b, "r")["measures"])

    def test_the_kept_record_and_the_gate_read_measures_only(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            kept = Path(d)
            v2.keep(self.with_recent(), v2.RUBRIC, {"commit": "abc", "measures": "m"}, kept)
            body = json.loads((kept / "measures" / "abc-m.json").read_text(encoding="utf-8"))
        self.assertEqual(body["recent"]["false_block_share"]["samples"], 9)
        self.assertEqual(v2.flat(body), v2.flat(self.GOT))

    def test_a_window_only_run_has_no_recent_block(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            v2.keep(self.GOT, v2.RUBRIC, {"commit": "abc", "measures": "m"}, Path(d))
            body = json.loads((Path(d) / "measures" / "abc-m.json").read_text(encoding="utf-8"))
        self.assertNotIn("recent", body)

    def test_the_gate_and_ratchet_never_name_recent(self) -> None:
        for name in ("report_cards_gate.py", "report_cards_ratchet.py"):
            self.assertNotIn("recent", (Path(v2.__file__).parent / name).read_text(encoding="utf-8"))


class Page(unittest.TestCase):
    CARD = {"areas": [{"area": "Merging", "score": 8.0, "parts": {"false_block_share": 7.2}, "not_measured": []}]}

    def table(self, recent: dict | None) -> str:
        points = [{"date": "2026-12-10", "method": "v2", "provenance": {"commit": "abc123abc123"}, "value": 8}]
        got = tables.table(
            "p",
            points,
            lambda p: ({"false_block_share": 0.088}, self.CARD),
            (lambda p: recent) if recent is not None else None,
        )
        return got["rows"][0][-1]

    def test_the_row_shows_window_and_recent(self) -> None:
        text = self.table({"false_block_share": {"value": 0.097, "samples": 9, "basis": "24 hours"}})
        self.assertEqual(text, "false_block_share 8.8% (window) · 9.7% recent (7.2)")

    def test_too_few_samples_show_n_a(self) -> None:
        self.assertEqual(self.table({"false_block_share": None}), "false_block_share 8.8% (window) · recent n/a (7.2)")

    def test_a_point_with_no_recent_block_shows_the_window_alone(self) -> None:
        self.assertEqual(self.table({}), "false_block_share 8.8% (7.2)")
        self.assertEqual(self.table(None), "false_block_share 8.8% (7.2)")


if __name__ == "__main__":
    unittest.main()
