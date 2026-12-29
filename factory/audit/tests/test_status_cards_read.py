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


def write(folder: Path, *texts: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "nightly.jsonl").write_text("".join(f"{t}\n" for t in texts), encoding="utf-8")


def load(*texts: str) -> tuple:
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp), *texts)
        return cards_read.nightly_lines(Path(tmp), TODAY)


def cards(lines: list, *ids: str, today: date = TODAY) -> dict:
    return {c["id"]: c for c in cards_read.join(scores(*ids), lines, today)["categories"]}


def built_with(tmp: str, built: str, **env: str) -> tuple:
    data = Path(tmp) / "data"
    data.mkdir(exist_ok=True)
    with mock.patch.dict(os.environ, env):
        got, warnings = build.cards_and_history(data, built, True)
    written = {n: json.loads((data / f"{n}.json").read_text(encoding="utf-8")) for n in ("cards", "cards-detail")}
    return got, warnings, written


def area(name: str, score: float) -> dict:
    return {"area": name, "not_measured": [], "parts": {"x": score}, "score": score}


class NightlyTest(unittest.TestCase):
    def test_a_real_line_is_the_headline_breakdown_and_counts(self):
        # why: through the build, so a build that skips the nightly file fails here
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "cache", REAL)
            env = {"HART_REPORT_CARDS_CACHE": str(Path(tmp) / "cache")}
            _, warnings, out = built_with(tmp, "2026-12-27T08:00:00-05:00", **env)
        self.assertEqual(warnings, [])
        joined = out["cards"]
        got = {c["id"]: c["current"] for c in joined["categories"]}
        self.assertEqual([got[i]["value"] for i in ("code", "data", "project")], [9.723, 9.75, 9.3])
        self.assertEqual(
            got["data"], {"value": 9.75, "date": "2026-12-26", "measured": True, "line": "v2-repo", "mark": ""}
        )
        detail = out["cards-detail"]["cards"]
        readers = detail["data"]["breakdown"]["areas"][-1]["measures"]
        self.assertEqual(readers, [{"name": "Spreadsheet readers", "shown": "1", "points": 9.0}])
        counts = joined["counts"][0]
        self.assertEqual(counts["date"], "2026-12-26")
        self.assertIn({"name": "Factory lines per railroad line", "shown": "0.349"}, counts["rows"])
        self.assertNotIn("lean", got)
        table = next(c for c in joined["categories"] if c["id"] == "data")["table"]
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
        got = cards(lines, "ux")["ux"]
        self.assertEqual(
            (got["current"]["value"], got["current"]["date"], got["current"]["mark"]), (8.0, "2026-12-24", "old")
        )
        self.assertFalse(got["current"]["measured"])
        kept = {"ux": {"areas": [], "value": 8.0}}
        detail = cards_read.detail(cards_read.join(scores("ux"), lines, TODAY), lines, reader(kept))
        self.assertEqual(detail["cards"]["ux"]["breakdown"], kept["ux"])

    def test_the_ax_headline_has_no_score_until_a_night_has_one(self):
        nights = [line("2026-12-26", ax=(None, "v3")), line("2026-12-27", ax=(9.0, "v3"))]
        for lines, want in (
            ([], ("–", "", "no score yet")),
            (nights[:1], ("–", "2026-12-26", "no score yet")),
            (nights, ("A-", "2026-12-27", "")),
        ):
            joined = cards_read.join(scores("ax"), lines, TODAY)
            (got,) = summary.card_grades(joined)
            self.assertEqual((got["letter"], got["date"], got["mark"]), want)
            self.assertEqual(joined["categories"][0]["scores"][0]["value"], 8.0)

    def test_an_unscored_ax_night_shows_its_numbers_and_keeps_the_old_point(self):
        lines = [line("2026-12-26", ax=(None, "v3"))]
        lines[0]["cards"]["ax"]["measures"] = {"helpers_finished_share": 0.98, "guard_rule_push": 3}
        joined = cards_read.join(scores("ax"), lines, TODAY)
        self.assertEqual([p["value"] for p in joined["categories"][0]["scores"]], [8.0])
        self.assertEqual((joined["counts"][0]["id"], joined["counts"][0]["date"]), ("ax-counts", "2026-12-26"))
        self.assertEqual(joined["counts"][0]["head"], cards_read.COUNTS_HEAD)
        got = cards_read.detail(joined, lines, reader({"ax": {"areas": [], "value": 8.0}}))["cards"]["ax"]["breakdown"]
        area = got["areas"][0]
        self.assertEqual((got["date"], area["score"], area["grade"]), ("2026-12-26", None, None))
        rows = {r["name"]: r["shown"] for r in area["measures"]}
        self.assertEqual((rows["Helpers that finish"], rows["Guard rule push"]), ("98.0%", "3"))
        self.assertIsNone(rows["Failed calls we could fix"])
        self.assertNotIn("Guard rules", rows)

    def test_a_scored_ax_night_keeps_the_counts_and_drops_the_old_notes(self):
        lines = [line("2026-12-27", ax=(9.0, "v3"))]
        lines[0]["cards"]["ax"] |= {
            "measures": {"jobs_merged": 4, "session_start_hook_seconds": 3.5},
            "breakdown": {
                "areas": [area("A", 9.0) | {"parts": {"session_start_hook_seconds": 9.0}}],
                "errors": {"guards": "OSError"},
            },
        }
        old = scores("ax")
        old["categories"][0]["notes"] = ["of the old scoring"]
        joined = cards_read.join(old, lines, TODAY)
        self.assertNotIn("notes", joined["categories"][0])
        rows = {r["name"]: r["shown"] for r in joined["counts"][0]["rows"]}
        self.assertEqual((rows["Jobs merged"], rows["Guard rules"]), ("4", None))
        self.assertEqual(rows["Session start hooks, median seconds"], "3.5")
        self.assertEqual(joined["counts"][0]["head"], cards_read.COUNTS_SCORED_HEAD)
        got = cards_read.detail(joined, lines, reader({}))["cards"]["ax"]["breakdown"]["areas"][0]["measures"]
        self.assertEqual(got, [{"name": "Session start hooks, median seconds", "shown": "3.5", "points": 9.0}])

    def test_a_measure_without_a_value_is_not_measured_never_zero(self):
        one = json.loads(REAL)
        data = one["cards"]["data"]
        del data["measures"]["spreadsheet_readers"]
        data["breakdown"]["areas"][-1] = {
            "area": "5 No spreadsheet as an input",
            "not_measured": ["spreadsheet_readers"],
            "parts": {},
            "score": None,
        }
        joined = cards_read.join(scores("data"), [one], TODAY)
        got = cards_read.detail(joined, [one], reader({}))["cards"]["data"]["breakdown"]["areas"][-1]
        self.assertEqual((got["score"], got["grade"]), (None, None))
        self.assertEqual(got["measures"], [{"name": "Spreadsheet readers", "shown": None, "points": None}])
        self.assertEqual(joined["categories"][0]["table"]["rows"][-1][1:], ["not measured", ""])
        data["value"] = None
        joined = cards_read.join(scores("data"), [one], TODAY)
        now = joined["categories"][0]["current"]
        self.assertEqual((now["value"], now["mark"], now["unscored"]), (8.0, "old", "2026-12-26"))
        self.assertEqual([p["value"] for p in joined["categories"][0]["scores"]], [8.0])

    def test_one_card_shows_one_night(self):
        lines = [line("2026-12-25", data=(9.0, "v2")), line("2026-12-26", data=(None, "v2"))]
        lines[0]["cards"]["data"]["breakdown"]["areas"] = [area("Scored", 9.0)]
        lines[1]["cards"]["data"]["breakdown"]["areas"] = [area("Unscored", 1.0)]
        joined = cards_read.join(scores("data"), lines, TODAY)
        got = joined["categories"][0]
        self.assertEqual((got["current"]["date"], got["current"]["unscored"]), ("2026-12-25", "2026-12-26"))
        self.assertEqual([r[0] for r in got["table"]["rows"]], ["Scored"])
        self.assertIn("(Scored)", got["what"])
        detail = cards_read.detail(joined, lines, reader({}))["cards"]["data"]
        self.assertEqual(detail["breakdown"]["date"], "2026-12-25")

    def test_a_newer_kept_breakdown_wins_over_an_older_night(self):
        old = scores("data")
        old["categories"][0]["scores"][0]["date"] = "2026-12-27"
        lines, _ = load(REAL)
        joined = cards_read.join(old, lines, TODAY)
        kept = {"data": {"areas": [], "value": 8.0}}
        detail = cards_read.detail(joined, lines, reader(kept))["cards"]["data"]
        self.assertEqual(detail["breakdown"], kept["data"])

    def test_a_line_that_breaks_a_rule_is_left_out_whole(self):
        def card(**change: object) -> dict:
            one = json.loads(REAL)
            one["cards"]["data"].update(change)
            return one

        def first_area(**change: object) -> dict:
            one = json.loads(REAL)
            one["cards"]["data"]["breakdown"]["areas"][0].update(change)
            return one

        no_value = json.loads(REAL)
        del no_value["cards"]["data"]["value"]
        not_an_object = card()
        not_an_object["cards"]["data"]["breakdown"]["areas"] = ["Catalogue"]
        nan, inf = float("nan"), float("inf")
        bad = {
            "short date": {**json.loads(REAL), "date": "20261226"},
            "no such day": {**json.loads(REAL), "date": "2026-12-32"},
            "after tomorrow": {**json.loads(REAL), "date": "2026-12-29"},
            "no value key": no_value,
            "value over 10": card(value=10.5),
            "value under 0": card(value=-1),
            "value nan": card(value=nan),
            "value infinite": card(value=inf),
            "value text": card(value="9"),
            "value true": card(value=True),
            "area not an object": not_an_object,
            "area with no name": first_area(area=None),
            "area score over 10": first_area(score=11),
            "area score nan": first_area(score=nan),
            "parts a list": first_area(parts=[]),
            "a part nan": first_area(parts={"x": nan}),
            "not_measured a text": first_area(not_measured="x"),
            "not_measured a number": first_area(not_measured=[1]),
            "measure text": card(measures={"kinds": "50"}),
            "measure huge": card(measures={"kinds": 1e300}),
            "measure nan": card(measures={"kinds": nan}),
            "text no utf-8 can write": card(label="\ud800"),
        }
        for name, one in bad.items():
            with self.subTest(name):
                lines, warnings = load(json.dumps(one))
                self.assertEqual((lines, len(warnings)), ([], 1))
        edges = [card(value=0), card(value=10), card(value=None), {**json.loads(REAL), "date": "2026-12-28"}]
        lines, warnings = load(*map(json.dumps, edges))
        self.assertEqual((len(lines), warnings), (4, []))

    def test_a_score_with_no_areas_is_not_usable(self):
        one = json.loads(REAL)
        one["cards"]["data"]["breakdown"]["areas"] = []
        lines, warnings = load(json.dumps(one))
        self.assertEqual((lines, len(warnings)), ([], 1))

    def test_no_score_and_no_areas_is_usable(self):
        one = json.loads(REAL)
        one["cards"]["data"].update(value=None, breakdown={"areas": []})
        lines, warnings = load(json.dumps(one))
        self.assertEqual((len(lines), warnings), (1, []))

    def test_late_and_the_future_go_by_the_new_york_day(self):
        # why: from 20:00 to midnight in New York the UTC date is already the next day
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "cache", REAL, json.dumps(line("2026-12-28", code=(9.0, "v2"))))
            env = {"HART_REPORT_CARDS_CACHE": str(Path(tmp) / "cache")}
            _, warnings, _ = built_with(tmp, "2026-12-27T01:00:00+00:00", **env)
            self.assertEqual(len(warnings), 1)
            write(Path(tmp) / "cache", REAL)
            got, _, _ = built_with(tmp, "2026-12-29T01:00:00+00:00", **env)
        self.assertEqual(next(c for c in got["categories"] if c["id"] == "code")["current"]["mark"], "")

    def test_a_damaged_line_is_left_out_with_a_warning(self):
        bad = ['{"date": "2026-12-27", "cards"', '{"date": "2026-12-27"}', '{"date": "soon", "cards": {}}', "[1]"]
        lines, warnings = load(bad[0], REAL, *bad[1:])
        self.assertEqual([x["date"] for x in lines], ["2026-12-26"])
        self.assertEqual(len(warnings), 4)
        self.assertIn("line 1 left out", warnings[0])

    def test_no_file_is_a_warning_and_the_portal_cards_still_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            # why: a file at the default place, so a build that ignores the variable reads it
            write(Path(tmp) / ".cache/hart/report-cards", REAL)
            env = {"HOME": tmp, "HART_REPORT_CARDS_CACHE": str(Path(tmp) / "none")}
            got, warnings, _ = built_with(tmp, "2026-12-27T08:00:00-05:00", **env)
        self.assertEqual(len(warnings), 1)
        self.assertIn("no nightly results", warnings[0])
        self.assertEqual({c["current"]["mark"] for c in got["categories"] if c["id"] != "ax"}, {"old"})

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
        got = cards_read.detail(old, [], reader({"code": {"value": 7.5, "areas": []}}))
        card = got["cards"]["code"]
        self.assertEqual(card["breakdown"], {"value": 7.5, "areas": []})
        self.assertIsNone(card["why"])

    def test_a_card_with_no_kept_breakdown_says_why(self):
        old = {"categories": [{"id": "code", "scores": [POINT]}, {"id": "ux", "scores": []}]}
        got = cards_read.detail(old, [], reader({}))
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
        got = cards_read.detail(kept_scores, [], lambda p: (REPO / p).read_text(encoding="utf-8"))
        for cat in kept_scores["categories"]:
            point = cat["scores"][-1]
            b = got["cards"][cat["id"]]["breakdown"]
            if b is not None and "scaled" not in point:
                self.assertAlmostEqual(b["value"], point["value"], places=2, msg=cat["id"])


if __name__ == "__main__":
    unittest.main()
