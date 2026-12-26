#!/usr/bin/env hart-python

import json
import os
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

hartlib.root.use("factory/status", "factory/agent")
import build  # noqa: E402
import cards_read  # noqa: E402
import report_cards_nightly as nightly  # noqa: E402
import summary  # noqa: E402

REPO = hartlib.root.REPO_ROOT
# why: a line in the real shape of the Mac's nightly.jsonl, 2026-12-26
REAL = (REPO / "factory/audit/tests/fixtures/report_cards_nightly.jsonl").read_text(encoding="utf-8").strip()
TODAY = date(2026, 12, 27)
POINT = {"date": "2026-12-01", "value": 7.5, "label": "x"}


def scores(*ids: str) -> dict:
    point = {"date": "2026-12-24", "value": 8.0, "label": "daily run", "method": "v2"}
    return {"categories": [{"id": i, "title": i, "scale": 10, "scores": [dict(point)]} for i in ids]}


def reader(kept: dict) -> "callable":
    def read(path: str) -> str:
        if path != "docs/report-cards/breakdowns.json":
            raise OSError(path)
        return json.dumps(kept)

    return read


def line(day: str, **cards: tuple) -> dict:
    return {
        "date": day,
        "cards": {
            card: {"value": value, "label": label, "measures": {}, "breakdown": {"areas": []}}
            for card, (value, label) in cards.items()
        },
    }


def load(*texts: str) -> tuple:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "nightly.jsonl").write_text("".join(f"{t}\n" for t in texts), encoding="utf-8")
        return cards_read.nightly_lines(Path(tmp))


def cards(lines: list, *ids: str, today: date = TODAY) -> dict:
    return {c["id"]: c for c in cards_read.join(scores(*ids), lines, today)["categories"]}


class NightlyTest(unittest.TestCase):
    def test_a_real_line_is_the_headline_breakdown_and_counts(self):
        lines, warnings = load(REAL)
        self.assertEqual(warnings, [])
        joined = cards_read.join(scores("code", "data", "project"), lines, TODAY)
        got = {c["id"]: c["current"] for c in joined["categories"]}
        self.assertEqual([got[i]["value"] for i in ("code", "data", "project")], [9.723, 9.75, 9.3])
        self.assertEqual(
            got["data"], {"value": 9.75, "date": "2026-12-26", "measured": True, "line": "v2-repo", "mark": ""}
        )
        detail = cards_read.detail(joined, lines, "r", reader({}))["cards"]
        readers = detail["data"]["breakdown"]["areas"][-1]["measures"]
        self.assertEqual(readers, [{"name": "Spreadsheet readers", "shown": "1", "points": 9.0}])
        counts = joined["counts"][0]
        self.assertEqual(counts["date"], "2026-12-26")
        self.assertIn({"name": "Factory lines per railroad line", "shown": "0.349"}, counts["rows"])
        self.assertNotIn("lean", got)
        table = joined["categories"][1]["table"]
        self.assertEqual(table["rows"][0], ["1 Catalogue", 10.0, "A+"])

    def test_no_change_is_worked_out_across_two_labels(self):
        lines = [line("2026-12-26", code=(9.0, "v2"), data=(9.0, "v2-repo"))]
        got = {
            c["id"]: (c["trend"], c["before"])
            for c in summary.card_grades(cards_read.join(scores("code", "data"), lines, TODAY))
        }
        self.assertEqual(got, {"code": ("up", "B-"), "data": ("first", "")})
        lines.append(line("2026-12-27", data=(9.5, "v3"), code=(9.5, "v2")))
        got = {c["id"]: c["trend"] for c in summary.card_grades(cards_read.join(scores("code", "data"), lines, TODAY))}
        self.assertEqual(got, {"code": "up", "data": "first"})

    def test_a_card_with_no_nightly_result_keeps_its_old_score_marked(self):
        lines, _ = load(REAL)
        got = cards(lines, "ax")["ax"]
        self.assertEqual(
            (got["current"]["value"], got["current"]["date"], got["current"]["mark"]), (8.0, "2026-12-24", "old")
        )
        self.assertFalse(got["current"]["measured"])
        kept = {"ax": {"areas": [], "value": 8.0}}
        detail = cards_read.detail(cards_read.join(scores("ax"), lines, TODAY), lines, "r", reader(kept))
        self.assertEqual(detail["cards"]["ax"]["breakdown"], kept["ax"])

    def test_a_measure_without_a_value_is_not_measured_never_zero(self):
        one = json.loads(REAL)
        data = one["cards"]["data"]
        data["value"] = None
        del data["measures"]["spreadsheet_readers"]
        data["breakdown"]["areas"][-1] = {
            "area": "5 No spreadsheet as an input",
            "not_measured": ["spreadsheet_readers"],
            "parts": {},
            "score": None,
        }
        del one["cards"]["lean"]["measures"]["ci_minutes_7_days"]
        joined = cards_read.join(scores("data"), [one], TODAY)
        got = joined["categories"][0]["current"]
        self.assertEqual((got["value"], got["mark"], got["unscored"]), (8.0, "old", "2026-12-26"))
        area = cards_read.detail(joined, [one], "r", reader({}))["cards"]["data"]["breakdown"]["areas"][-1]
        self.assertEqual((area["score"], area["grade"]), (None, None))
        self.assertEqual(area["measures"], [{"name": "Spreadsheet readers", "shown": None, "points": None}])
        rows = {r["name"]: r["shown"] for r in joined["counts"][0]["rows"]}
        self.assertIsNone(rows["CI minutes, last 7 days"])

    def test_a_damaged_line_is_left_out_with_a_warning(self):
        bad = ['{"date": "2026-12-27", "cards"', '{"date": "2026-12-27"}', '{"date": "soon", "cards": {}}', "[1]"]
        lines, warnings = load(bad[0], REAL, *bad[1:])
        self.assertEqual([x["date"] for x in lines], ["2026-12-26"])
        self.assertEqual(len(warnings), 4)
        self.assertIn("line 1 left out", warnings[0])

    def test_no_file_is_a_warning_and_the_portal_cards_still_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            data.mkdir()
            with mock.patch.dict(os.environ, {"HART_REPORT_CARDS_CACHE": str(Path(tmp) / "none")}):
                got, warnings = build.cards_and_history(data, "2026-12-27T08:00:00-05:00", True)
            self.assertEqual(len(warnings), 1)
            self.assertIn("no nightly results", warnings[0])
            self.assertTrue((data / "cards.json").exists() and (data / "cards-detail.json").exists())
            self.assertEqual({c["current"]["mark"] for c in got["categories"]}, {"old"})

    def test_a_line_older_than_two_days_is_late(self):
        lines, _ = load(REAL)
        marks = [cards(lines, "code", today=date(2026, 12, d))["code"]["current"]["mark"] for d in (28, 29)]
        self.assertEqual(marks, ["", "late"])
        self.assertTrue(cards_read.join(scores(), lines, date(2026, 12, 29))["counts"][0]["late"])

    def test_the_reader_looks_where_the_nightly_run_writes(self):
        self.assertEqual(cards_read.NIGHTLY, nightly.FILE)
        for env in ({}, {"HART_REPORT_CARDS_CACHE": "/x"}):
            with mock.patch.dict(os.environ, env):
                self.assertEqual(cards_read.cache_folder(), nightly.cache_folder())


class OldCardsTest(unittest.TestCase):
    def test_the_breakdown_is_the_kept_one(self):
        old = {"categories": [{"id": "code", "wiki": "w.md#c", "scores": [POINT]}]}
        got = cards_read.detail(old, [], "sha1", reader({"code": {"value": 7.5, "areas": []}}))
        card = got["cards"]["code"]
        self.assertEqual(got["ref"], "sha1")
        self.assertEqual(card["latest"]["wiki"], "w.md#c")
        self.assertEqual(card["history"], [{"date": "2026-12-01", "value": 7.5, "label": "x"}])
        self.assertEqual(card["breakdown"], {"value": 7.5, "areas": []})
        self.assertIsNone(card["why"])

    def test_a_card_with_no_kept_breakdown_says_why(self):
        old = {"categories": [{"id": "code", "scores": [POINT]}, {"id": "ux", "scores": []}]}
        got = cards_read.detail(old, [], "s", reader({}))
        self.assertIsNone(got["cards"]["code"]["breakdown"])
        self.assertIn("no kept measures", got["cards"]["code"]["why"])
        self.assertEqual(got["cards"]["ux"]["why"], "no score yet")

    def test_letters_follow_the_cutoffs(self):
        self.assertEqual(cards_read.letter(9.6, 10), "A+")
        self.assertEqual(cards_read.letter(8.69, 10), "B")
        self.assertEqual(cards_read.letter(3.84, 4), "A+")
        self.assertEqual(cards_read.letter(1.0, 10), "F")

    def test_the_kept_breakdowns_match_the_last_recorded_value(self):
        # why: a drift between the breakdown and scores.json would show a different grade than the card
        kept_scores = json.loads((REPO / "docs/report-cards/scores.json").read_text(encoding="utf-8"))
        got = cards_read.detail(kept_scores, [], "t", lambda p: (REPO / p).read_text(encoding="utf-8"))
        for cat in kept_scores["categories"]:
            point = cat["scores"][-1]
            b = got["cards"][cat["id"]]["breakdown"]
            if b is not None and "scaled" not in point:
                self.assertAlmostEqual(b["value"], point["value"], places=2, msg=cat["id"])


if __name__ == "__main__":
    unittest.main()
