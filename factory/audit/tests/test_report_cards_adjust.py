"""Report card points trace to a script or a recorded one-off adjustment (R64): wiki/report-cards.md."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit", "factory/audit/tests")

import report_cards_adjust as adjust  # noqa: E402
import report_cards_v2 as v2  # noqa: E402

# why: the module, not its classes, so unittest does not run the ratchet tests here too
import test_report_cards_record as rt  # noqa: E402

DAY = date(2026, 12, 15)


class Points(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.kept, self.out = self.dir / "kept", self.dir / "out"
        self.rubric_file = self.dir / "r.toml"
        self.rubric_file.write_text(rt.RUBRIC, encoding="utf-8")
        self.rubric, self.digest = v2.load(self.rubric_file)
        base = rt.got(0.8)  # why: Drift 8.0 and Keys 10.0 give the data card 9.0
        self.prov = v2.provenance(base, self.digest)
        v2.keep(base, self.rubric_file, self.prov, self.kept)
        self.base = {"date": "2026-12-14", "value": 9.0, "label": "start", "method": "v2", "provenance": self.prov}
        self.scores = self.dir / "scores.json"
        self.write([self.base])
        for name, value in (("SCORES", self.scores), ("KEPT", self.kept), ("OUT", self.out),
                            ("RUBRIC", self.rubric_file)):  # fmt: skip
            patch = mock.patch.object(v2, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, points: list[dict], card: str = "data") -> None:
        body = ",\n        ".join(json.dumps(p) for p in points)
        cat = f'    {{\n      "id": "{card}",\n      "scores": [\n        {body}\n      ],\n      "x": 1\n    }}'
        self.scores.write_text('{\n  "categories": [\n' + cat + "\n  ]\n}\n", encoding="utf-8")

    def series(self) -> list[dict]:
        return json.loads(self.scores.read_text())["categories"][0]["scores"]

    def record(self, measured: dict) -> v2.Recorded:
        cards = {"data": v2.score(v2.flat(measured), self.rubric)["data"]}
        prov = v2.provenance(measured, self.digest)
        done = v2.record_points(measured, cards, prov, "test", DAY)
        v2.keep(measured, self.rubric_file, prov, self.kept)
        return done

    def verify(self) -> list[str]:
        return v2.verify(json.loads(self.scores.read_text()), self.kept)

    def test_a_scripted_point_passes(self) -> None:
        self.assertEqual([], self.verify())

    def test_a_hand_written_point_without_provenance_fails(self) -> None:
        for hand in ({"date": "2026-12-15", "value": 9.4, "label": "judged"},
                     {"date": "2026-12-14", "value": 9.4, "label": "judged", "method": "v1"}):  # fmt: skip
            with self.subTest(hand=hand):
                self.write([self.base, hand])
                problems = self.verify()
                self.assertEqual(1, len(problems), problems)
                self.assertIn("no v2 provenance, no recorded adjustment and not one of the points", problems[0])
                self.assertIn("(R64)", problems[0])

    def test_a_hand_written_v2_point_with_borrowed_provenance_fails(self) -> None:
        self.write([self.base, {**self.base, "date": "2026-12-15", "value": 9.4}])
        self.assertIn("stored 9.4, the kept measures and rubric give 9.0", self.verify()[0])

    def test_grandfathered_history_before_the_rule_passes(self) -> None:
        # why: owner: no rebaseline; the v1 reviewer points dated before 2026-12-14 stay as scored
        old = [{"date": "2026-11-25", "value": 4, "label": "v1"}, {"date": "2026-12-07", "value": 8.5, "label": "v1"}]
        self.write([*old, self.base])
        self.assertEqual([], self.verify())

    def test_a_new_point_back_dated_before_the_rule_fails(self) -> None:
        # why: review of R65: history is pinned by card, date and value, never by the point's own date
        for card in ("data", "code", "ux"):
            with self.subTest(card=card):
                self.write([self.base, {"date": "2026-12-13", "value": 9.6, "label": "judged"}], card=card)
                self.assertIn("not one of the points kept as history", " ".join(self.verify()))

    def test_each_pinned_history_point_passes_once(self) -> None:
        old = {"date": "2026-11-25", "value": 4, "label": "v1"}
        self.write([old, old, self.base])
        problems = self.verify()
        self.assertEqual(1, len(problems), problems)
        self.assertIn("data 2026-11-25", problems[0])

    def test_the_pinned_history_is_the_repo_s_pre_rule_points(self) -> None:
        scores = json.loads((v2.ROOT / "docs/report-cards/scores.json").read_text())
        got = {
            c["id"]: tuple((s["date"], float(s["value"])) for s in c["scores"] if s.get("method") != "v2")
            for c in scores["categories"]
        }
        self.assertEqual(dict(adjust.read_history().items()), got)

    def test_a_hand_written_adjust_point_fails_verify_on_any_card(self) -> None:
        # why: R65 (D1221-e3ce): there is no hand adjustment, however well formed the point is
        adj = {"from": 9.0, "by": 0.5, "reason": "r", "rubric": self.prov["rubric"],
               "base": {"date": "2026-12-14", "provenance": {k: self.prov[k] for k in ("commit", "measures", "rubric")}}}  # fmt: skip
        point = {"date": "2026-12-15", "value": 9.5, "label": "x", "method": "adjust", "adjusted": adj}
        for card in ("data", "code"):
            with self.subTest(card=card):
                self.write([self.base, point], card=card)
                self.assertIn("an adjustment; every point comes from", " ".join(self.verify()))

    def test_measure_never_reads_agent_answers_under_any_ux_rubric(self) -> None:
        rubric = v2.load(v2.ROOT / "factory/agent/report_cards_v2.toml")[0]
        rubric = {**rubric, "options": {**rubric["options"], "ux_rubric": "ux-4"}}
        args = argparse.Namespace(skip_window=True, skip_machine=True)
        # why: the answers reader was deleted (D1214-af7a); it must not come back
        self.assertFalse(hasattr(v2.m2, "content"))
        with (
            mock.patch.object(v2, "tree_measures", return_value={}),
        ):
            out = v2.measure(args, rubric)
        self.assertEqual({}, out["measures"]["machine"])
        # why: with no scripted measure the two content areas are not measured, so the card gets no point
        card = v2.score(v2.flat(out), rubric)["ux"]
        self.assertIsNone(card["value"])
        self.assertIn("content_answered_share", card["incomplete"])
