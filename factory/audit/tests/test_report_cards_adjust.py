"""Report card points trace to a script or a recorded one-off adjustment (R65): wiki/report-cards.md."""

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
import report_cards_cadence as cadence  # noqa: E402
import report_cards_gate as gate  # noqa: E402
import report_cards_v2 as v2  # noqa: E402

# why: the module, not its classes, so unittest does not run the ratchet tests here too
import test_report_cards_ratchet as rt  # noqa: E402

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
                            ("RUBRIC", self.rubric_file), ("in_main_checkout", lambda: False)):  # fmt: skip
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

    def ask(self, **kw: object) -> adjust.Ask:
        fields: dict = {"card": "data", "reason": "the drift finding was a host outage", "label": "adj", "today": DAY}
        return adjust.Ask(**{**fields, **kw})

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
                self.assertIn("(R65)", problems[0])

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
        got = {c["id"]: tuple((s["date"], float(s.get("scaled", {}).get("from", s["value"])))
                              for s in c["scores"] if s.get("method") not in ("v2", "adjust")) for c in scores["categories"]}  # fmt: skip
        self.assertEqual({k: v for k, v in adjust.read_history().items()}, got)

    def test_an_adjustment_is_recorded_with_its_reason_and_rubric_and_verifies(self) -> None:
        said = v2.adjusted(self.ask(to=9.5))
        self.assertIn("data 9.5: adjusted from 9.0 by 0.5", said)
        point = self.series()[-1]
        self.assertEqual(("adjust", 9.5, "2026-12-15"), (point["method"], point["value"], point["date"]))
        adj = point["adjusted"]
        self.assertEqual(("the drift finding was a host outage", self.digest), (adj["reason"], adj["rubric"]))
        self.assertEqual({"date": "2026-12-14", "provenance": self.prov}, adj["base"])
        self.assertEqual([], self.verify())
        v2.adjusted(self.ask(by=-0.25, today=date(2026, 12, 16)))
        self.assertEqual(8.75, self.series()[-1]["value"])
        self.assertEqual(9.0, self.series()[-1]["adjusted"]["from"])

    def test_a_later_record_never_reads_the_adjustment(self) -> None:
        v2.adjusted(self.ask(to=9.5))
        # why: 9.0 is equal to the last scripted point: no point and no drop, though it is under the adjusted 9.5
        done = self.record(rt.got(0.8))
        self.assertEqual(([], []), (done.points, done.drops))
        # why: 9.25 is over the scripted 9.0 and under the adjusted 9.5: recorded, so the one-off ends here
        done = self.record(rt.got(0.85))
        self.assertEqual(["data 9.25"], done.points)
        self.assertEqual([9.0, 9.5, 9.25], [p["value"] for p in self.series()])
        self.assertEqual([], self.verify())

    def test_a_drop_is_measured_against_the_last_scripted_point_not_a_lower_adjustment(self) -> None:
        v2.adjusted(self.ask(to=8.5))
        # why: 8.75 is over the adjusted 8.5 but under the scripted 9.0, so it is a drop, not a new point
        done = self.record(rt.got(0.75))
        self.assertEqual([], done.points)
        self.assertEqual((8.75, 9.0), (done.drops[0].value, done.drops[0].last))

    def rescale_under(self, lift: str, seams: float) -> list[str]:
        path = self.dir / "r2.toml"
        path.write_text(rt.RUBRIC + "[data.Seams]\nseams = [[0, 10], [10, 0]]\n" + lift, encoding="utf-8")
        rubric, digest = v2.load(path)
        measured = rt.got(0.8)
        measured["measures"]["machine"]["seams"] = seams
        cards = {"data": v2.score(v2.flat(measured), rubric)["data"]}
        rec = {**measured, "provenance": v2.provenance(measured, digest), "cards": cards}
        with (
            mock.patch.object(v2, "RUBRIC", path),
            mock.patch.object(v2.tables, "refresh", return_value=[]),
            mock.patch.object(v2.cadence, "off_main", return_value="a test tree"),
            mock.patch.object(v2, "date") as day,
        ):
            day.today.return_value = date(2026, 12, 17)
            return v2.rescale(rec, "new areas", ["data"])

    def test_a_rescale_takes_its_floor_and_high_from_the_scripted_points(self) -> None:
        v2.adjusted(self.ask(to=9.8))
        # why: seams 4 scores 6, so the new rubric measures (8 + 10 + 6) / 3 = 8.0; the floor is 9.0's (A-), not 9.8's
        self.assertEqual(["data 8.0: its floor is 9.0; set [options.lift] data = 1.0"], self.rescale_under("", 4))
        # why: lifted to 9.0, the card equals its scripted high, so nothing is scaled toward the adjusted 9.8
        said = self.rescale_under("[options.lift]\ndata = 1.0\n", 4)
        self.assertEqual(["data 9.0: equal to its series high, no point"], said)
        self.assertEqual([9.0, 9.8], [p["value"] for p in self.series()])

    def test_an_adjustment_scaled_by_a_rescale_still_verifies(self) -> None:
        self.record(rt.got(0.9))  # why: Drift 9.0 and Keys 10.0 give 9.5, floor 9.3
        v2.adjusted(self.ask(to=9.8))
        said = self.rescale_under("[options.lift]\ndata = 1.3\n", 4)
        self.assertEqual(["data 9.3: earlier points scaled by 0.978947"], said)
        adjusted = [p for p in self.series() if p["method"] == "adjust"][0]
        self.assertEqual((9.594, 9.8), (adjusted["value"], adjusted["scaled"]["from"]))
        self.assertEqual([], self.verify())

    def test_last_scripted_skips_adjustments_and_needs_one_scripted_point(self) -> None:
        points = [self.base, {"method": "adjust", "value": 9.5}, {"method": "adjust", "value": 9.6}]
        self.assertIs(self.base, adjust.last_scripted(points))
        self.assertEqual(9.0, adjust.scripted_high(points))
        with self.assertRaisesRegex(adjust.AdjustError, "no scripted point"):
            adjust.last_scripted(points[1:])

    def test_an_adjustment_whose_rubric_is_not_kept_fails(self) -> None:
        v2.adjusted(self.ask(to=9.5))
        (self.kept / "rubrics" / f"{self.digest}.toml").unlink()
        self.assertIn(f"adjusted under rubric {self.digest}, which is not kept", " ".join(self.verify()))

    def test_the_area_table_is_built_from_scripted_points_only(self) -> None:
        before = self.series()
        v2.adjusted(self.ask(to=9.5))
        v2.tables.refresh(self.scores, v2.scored_for, v2.recent_for)
        self.assertEqual([*before, self.series()[-1]], self.series())
        table = json.loads(self.scores.read_text())["categories"][0].get("table") or {}
        self.assertNotIn("9.5", json.dumps(table))

    def test_the_cadence_hold_and_the_gate_baseline_skip_the_adjustment(self) -> None:
        v2.adjusted(self.ask(to=9.5))
        self.assertEqual([], cadence.below_point(self.scores, {"data": {"value": 9.2, "incomplete": []}}))
        with mock.patch.object(gate, "show", return_value=self.scores.read_text()):
            self.assertEqual(
                {"data": f"{self.prov['commit']}/{self.prov['measures']}/{self.digest}"},
                gate.baselines_at(self.dir, "x"),
            )

    def refused(self, ask: adjust.Ask, why: str) -> None:
        with self.assertRaisesRegex(adjust.AdjustError, why):
            adjust.adjustment(self.series(), ask)

    def test_an_adjustment_needs_a_reason(self) -> None:
        self.refused(self.ask(to=9.5, reason=" "), "needs --reason")

    def test_an_adjustment_takes_one_of_to_and_by(self) -> None:
        self.refused(self.ask(), "give --to or --by")
        self.refused(self.ask(to=9.5, by=0.5), "give --to or --by")

    def test_an_adjustment_must_change_the_value_and_stay_on_the_scale(self) -> None:
        self.refused(self.ask(to=9.0), "nothing to adjust")
        self.refused(self.ask(by=0.0004), "nothing to adjust")
        self.refused(self.ask(to=10.5), "not on the 0 to 10 scale")
        self.refused(self.ask(by=-9.5), "not on the 0 to 10 scale")

    def test_the_code_card_takes_no_adjustment(self) -> None:
        self.refused(self.ask(card="code", to=9.5), "R65")

    def test_a_card_with_no_v2_point_takes_no_adjustment(self) -> None:
        self.write([{"date": "2026-12-08", "value": 9.0, "label": "v1"}])
        with self.assertRaisesRegex(adjust.AdjustError, "no v2 provenance to adjust"):
            v2.adjusted(self.ask(to=9.5))
        self.assertEqual(1, len(self.series()))

    def broken(self, change: dict, why: str) -> None:
        v2.adjusted(self.ask(to=9.5))
        good = self.series()[-1]
        self.write([self.base, {**good, **change}])
        self.assertIn(why, " ".join(self.verify()))

    def test_an_adjustment_with_no_reason_fails_verify(self) -> None:
        v2.adjusted(self.ask(to=9.5))
        adj = self.series()[-1]["adjusted"]
        self.broken({"adjusted": {**adj, "reason": ""}}, "an adjustment with no reason")

    def test_an_adjustment_whose_sum_is_wrong_fails_verify(self) -> None:
        self.broken({"value": 9.6}, "stored 9.6, adjusted from 9.0 by 0.5 gives 9.5")

    def test_an_adjustment_under_another_rubric_than_its_base_fails_verify(self) -> None:
        v2.adjusted(self.ask(to=9.5))
        adj = self.series()[-1]["adjusted"]
        self.broken({"adjusted": {**adj, "rubric": "0123456789ab"}}, "its base point names")

    def test_an_adjustment_of_no_earlier_v2_point_fails_verify(self) -> None:
        v2.adjusted(self.ask(to=9.5))
        adj = self.series()[-1]["adjusted"]
        self.broken(
            {"adjusted": {**adj, "base": {**adj["base"], "date": "2026-12-13"}}},
            "is not the card's last scripted point before it",
        )

    def test_a_hand_written_adjustment_with_an_arbitrary_from_fails_verify(self) -> None:
        # why: review of R65: from and by sum to the value, but from is not what the base point holds
        v2.adjusted(self.ask(to=9.5))
        good = self.series()[-1]
        bad = {**good, "value": 9.8, "adjusted": {**good["adjusted"], "from": 9.3, "by": 0.5}}
        self.write([self.base, bad])
        self.assertEqual(["data 2026-12-15: adjusted from 9.3, its base point holds 9.0"], self.verify())

    def test_an_adjustment_of_an_older_scripted_point_fails_verify(self) -> None:
        # why: a later v2 point stands between the base and the adjustment, so the adjustment no longer follows it
        self.record(rt.got(0.9))
        later = self.series()[-1]
        point = adjust.adjustment([self.base], self.ask(to=9.6))
        self.write([self.base, later, point])
        self.assertIn("is not the card's last scripted point before it", " ".join(self.verify()))

    def test_the_drop_warning_compares_with_the_last_scripted_point(self) -> None:
        # why: review of R65: an adjustment after the point never hides a cached drop
        v2.adjusted(self.ask(to=9.8))
        text = self.scores.read_text()
        self.assertEqual(9.0, cadence.stored_point(text, "data"))
        self.assertIsNone(cadence.stored_point('{"categories": [{"id": "data", "scores": []}]}', "data"))

    def test_adjust_refuses_to_run_in_the_main_checkout(self) -> None:
        with mock.patch.object(v2, "in_main_checkout", return_value=True), mock.patch("sys.stderr") as err:
            self.assertEqual(2, v2.main(["adjust", "--card", "data", "--to", "9.5", "--reason", "r"]))
        self.assertIn("main checkout", "".join(c.args[0] for c in err.write.call_args_list))
        self.assertEqual(1, len(self.series()))

    def test_a_point_marked_adjust_with_no_record_fails_verify(self) -> None:
        self.write([self.base, {"date": "2026-12-15", "value": 9.5, "label": "x", "method": "adjust"}])
        self.assertIn("method adjust with no adjusted record", " ".join(self.verify()))

    def test_an_adjustment_on_the_code_card_fails_verify(self) -> None:
        v2.adjusted(self.ask(to=9.5))
        self.write([self.base, self.series()[-1]], card="code")
        self.assertIn("an adjustment on the code card", " ".join(self.verify()))

    def test_a_record_above_the_adjustment_is_recorded_too(self) -> None:
        v2.adjusted(self.ask(to=9.25))
        self.assertEqual(["data 9.5"], self.record(rt.got(0.9)).points)
        self.assertEqual([9.0, 9.25, 9.5], [p["value"] for p in self.series()])

    def test_slippage_shows_the_adjustment_as_the_latest_point(self) -> None:
        v2.adjusted(self.ask(to=9.5))
        data = {"categories": [{"id": "data", "title": "Data", "scale": 10, "scores": self.series()}]}
        self.assertEqual(
            ["Data: A (9.5) on 2026-12-15, A- (9.0) on 2026-12-14 (+0.5)"], v2.report_cards_page.slippage(data)
        )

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

    def test_the_command_line_needs_one_card(self) -> None:
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            v2.main(["adjust", "--to", "9.5", "--reason", "r"])
        with mock.patch("sys.stdout"), mock.patch.object(v2, "date") as day:
            day.today.return_value = DAY
            self.assertEqual(0, v2.main(["adjust", "--card", "data", "--to", "9.5", "--reason", "a new rubric"]))
        self.assertEqual("adjusted: a new rubric", self.series()[-1]["label"])
        with mock.patch("sys.stderr"):
            self.assertEqual(2, v2.main(["adjust", "--card", "data", "--to", "9.0", "--reason", "r"]))


if __name__ == "__main__":
    unittest.main()
