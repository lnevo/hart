"""tools/agent/report_cards_page.py: the scores master's rules, dashboard times and the page build."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/agent"))

import report_cards_page as rc  # noqa: E402

EST = timezone(timedelta(hours=-5))


def master(**over: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "page": "https://example.invalid/page",
        "categories": [{"id": "code", "title": "Code", "scale": 4, "what": "w", "wiki": "wiki/x.md",
                        "scores": [{"date": "2026-11-26", "value": 3.0, "label": "a"},
                                   {"date": "2026-11-27", "value": 3.2, "label": "b"}],
                        "table": {"columns": ["A", "B"], "rows": [["x", 1]]}}],
        "unscored": [{"date": "2026-11-02", "title": "Old card", "text": "t"}],
        "dashboards": [{"id": "w", "title": "Wave", "start": "2026-11-27T22:00", "store": "data/w",
                        "link": "https://example.invalid/d", "wiki": "wiki/w.md", "summary": "s"}],
    }
    data.update(over)
    return data


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def write(self, rel: str, obj: Any) -> Path:
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj))
        return path


class ValidateTest(Case):
    def test_repo_master_is_valid(self) -> None:
        data = rc.load_scores()
        self.assertTrue(data["categories"])
        self.assertTrue(data["page"].startswith("https://claude.ai/artifact/"))

    def test_score_off_scale_is_refused(self) -> None:
        data = master()
        data["categories"][0]["scores"][1]["value"] = 4.5
        with self.assertRaisesRegex(rc.CardsError, "not on 0..4"):
            rc.validate(data)

    def test_scores_out_of_date_order_are_refused(self) -> None:
        data = master()
        data["categories"][0]["scores"].reverse()
        with self.assertRaisesRegex(rc.CardsError, "out of date order"):
            rc.validate(data)

    def test_table_row_must_match_columns(self) -> None:
        data = master()
        data["categories"][0]["table"]["rows"].append(["only one"])
        with self.assertRaisesRegex(rc.CardsError, "does not match"):
            rc.validate(data)

    def test_duplicate_dashboard_and_bad_start_are_refused(self) -> None:
        data = master()
        data["dashboards"].append(dict(data["dashboards"][0]))
        with self.assertRaisesRegex(rc.CardsError, "used twice"):
            rc.validate(data)
        data = master()
        data["dashboards"][0]["start"] = "27 Nov 22:00"
        with self.assertRaisesRegex(rc.CardsError, "not YYYY-MM-DDTHH:MM"):
            rc.validate(data)

    def test_bad_unscored_date_names_the_item(self) -> None:
        with self.assertRaisesRegex(rc.CardsError, "unscored Old card"):
            rc.validate(master(unscored=[{"date": "Nov 2", "title": "Old card"}]))


class StampTest(unittest.TestCase):
    def test_time_before_start_is_next_day(self) -> None:
        self.assertEqual(rc.stamp("2026-11-27T22:22", "23:10"), "2026-11-27T23:10")
        self.assertEqual(rc.stamp("2026-11-27T22:22", "00:14"), "2026-11-28T00:14")
        self.assertEqual(rc.stamp("2026-11-30T23:00", "01:00"), "2026-12-01T01:00")

    def test_bad_time_is_none(self) -> None:
        self.assertIsNone(rc.stamp("2026-11-27T22:22", "25:00"))
        self.assertIsNone(rc.stamp("2026-11-27T22:22", None))


class SlippageTest(unittest.TestCase):
    def test_drop_is_marked(self) -> None:
        data = master()
        data["categories"][0]["scores"][1]["value"] = 2.9
        lines = rc.slippage(data)
        self.assertTrue(lines[0].startswith("SLIP Code: B- (2.9)"), lines)
        self.assertIn("(-0.1)", lines[0])

    def test_rise_and_first_score(self) -> None:
        data = master()
        data["categories"].append({"id": "ux", "title": "UX", "scale": 10, "what": "w", "wiki": "w",
                                   "scores": [{"date": "2026-11-28", "value": 6.8, "label": "x"}]})
        lines = rc.slippage(data)
        self.assertEqual(lines[0], "Code: B (3.2) on 2026-11-27, B (3.0) on 2026-11-26 (+0.2)")
        self.assertEqual(lines[1], "UX: D+ (6.8) on 2026-11-28 (first score)")


class LetterTest(unittest.TestCase):
    def test_grade_point_cutoffs(self) -> None:
        cases = [(4.0, "A"), (3.7, "A-"), (3.301, "B+"), (3.298, "B"), (2.868, "B-"), (2.3, "C+"),
                 (1.0, "D"), (0.7, "D-"), (0.69, "F")]
        for value, grade in cases:
            self.assertEqual(rc.letter(value, 4), grade, value)

    def test_ten_point_cutoffs(self) -> None:
        cases = [(10, "A"), (9.3, "A"), (9, "A-"), (8.7, "B+"), (8.5, "B"), (8.3, "B"), (8, "B-"),
                 (7.8, "C+"), (7.3, "C"), (6.0, "D-"), (4, "F")]
        for value, grade in cases:
            self.assertEqual(rc.letter(value, 10), grade, value)

    def test_other_scale_is_refused(self) -> None:
        data = master()
        data["categories"][0]["scale"] = 5
        with self.assertRaisesRegex(rc.CardsError, "scale 5"):
            rc.validate(data)


class BuildTest(Case):
    def test_build_writes_page_and_counts_merges_in_window(self) -> None:
        scores = self.write("scores.json", master())
        self.write("dumps/data/w/lanes/w-L1.json", {"lane": "L1", "status": "merged", "order": 1, "pr": 7})
        self.write("dumps/data/w/events/e1.json", {"at": "22:05", "text": "Merged #1001"})
        self.write("dumps/data/w/events/e2.json", {"at": "00:30", "text": "Wave done"})
        self.write("dumps/data/w/samples/s1.json", {"at": "23:00", "mac_load1": 3.5, "mac_cpus": 8,
                                                    "sessions": 2, "subagents": 4, "claude_total": 6})
        merged = self.write("merged.json", [
            {"number": 1000, "mergedAt": "2026-11-28T02:59:00Z"},
            {"number": 1001, "mergedAt": "2026-11-28T03:05:00Z"},
            {"number": 1002, "mergedAt": "2026-11-28T05:30:00Z"},
            {"number": 1003, "mergedAt": "2026-11-28T05:31:00Z"},
        ])
        template = self.tmp / "index.html"
        template.write_text("<title>t</title>")
        out = self.tmp / "out"
        dashes = rc.build(self.tmp / "dumps", merged, out, scores=scores, template=template, tz=EST)
        self.assertEqual([d.prs for d in dashes], [[1001, 1002]])
        self.assertEqual(dashes[0].end, "2026-11-28T00:30")
        self.assertEqual((out / "index.html").read_text(), "<title>t</title>")
        dash = json.loads((out / "dash.json").read_text())[0]
        self.assertEqual(dash["samples"][0]["sessions"], 2)
        self.assertEqual(dash["lanes"][0]["id"], "w-L1")
        self.assertIs(dash["running"], False)
        cards = json.loads((out / "cards.json").read_text())
        self.assertEqual(cards["page"], "https://example.invalid/page")
        self.assertEqual([s["grade"] for s in cards["categories"][0]["scores"]], ["B", "B"])

    def test_running_flag_reaches_the_page_and_must_be_a_bool(self) -> None:
        entry = master()["dashboards"][0] | {"running": True}
        scores = self.write("scores.json", master(dashboards=[entry]))
        self.write("dumps/data/w/events/e1.json", {"at": "22:05", "text": "Started"})
        template = self.tmp / "index.html"
        template.write_text("<title>t</title>")
        out = self.tmp / "out"
        rc.build(self.tmp / "dumps", self.write("merged.json", []), out, scores=scores, template=template, tz=EST)
        self.assertIs(json.loads((out / "dash.json").read_text())[0]["running"], True)
        with self.assertRaisesRegex(rc.CardsError, "running must be true or false"):
            rc.validate(master(dashboards=[entry | {"running": "yes"}]))

    def test_build_dashboard_needs_no_store_and_keeps_its_times(self) -> None:
        build = {"id": "b", "kind": "build", "title": "Build", "start": "2026-11-02T13:50",
                 "end": "2026-11-02T14:12", "link": "https://example.invalid/b", "wiki": "wiki/b.md", "summary": "s"}
        scores = self.write("scores.json", master(dashboards=[build]))
        template = self.tmp / "index.html"
        template.write_text("<title>t</title>")
        merged = self.write("merged.json", [{"number": 5, "mergedAt": "2026-11-02T19:00:00Z"}])
        dashes = rc.build(self.tmp / "dumps", merged, self.tmp / "out", scores=scores, template=template, tz=EST)
        self.assertEqual((dashes[0].kind, dashes[0].end, dashes[0].prs, dashes[0].lanes), ("build", "2026-11-02T14:12", [], []))
        with self.assertRaisesRegex(rc.CardsError, "a build dashboard has no store"):
            rc.validate(master(dashboards=[build | {"store": "data/b"}]))
        with self.assertRaisesRegex(rc.CardsError, "missing \\['end'\\]"):
            rc.validate(master(dashboards=[{k: v for k, v in build.items() if k != "end"}]))
        with self.assertRaisesRegex(rc.CardsError, "after start"):
            rc.validate(master(dashboards=[build | {"end": "2026-11-02T13:00"}]))
        with self.assertRaisesRegex(rc.CardsError, "is not wave or build"):
            rc.validate(master(dashboards=[build | {"kind": "card"}]))

    def test_wave_ids_and_missing_store(self) -> None:
        self.assertEqual(rc.wave_of("3-L1", True), 3)
        self.assertEqual(rc.wave_of("e5-0307", True), 5)
        self.assertEqual(rc.wave_of("A2", True), 2)
        self.assertIsNone(rc.wave_of("3-L1", False))
        scores = self.write("scores.json", master())
        merged = self.write("merged.json", [])
        with self.assertRaisesRegex(rc.CardsError, "no store copy"):
            rc.build(self.tmp / "dumps", merged, self.tmp / "out", scores=scores, template=scores, tz=EST)

    def test_main_check_and_slippage_exit_codes(self) -> None:
        self.assertEqual(rc.main(["check"]), 0)
        self.assertIn(rc.main(["slippage"]), (0, 1))


class CacheTest(Case):
    """A finished dashboard's store copy is cached: build marks it FINAL and plan stops asking for it."""

    def entries(self) -> list[dict[str, Any]]:
        base = master()["dashboards"][0]
        return [base, base | {"id": "r", "store": "data/r", "running": True, "start": "2026-11-29T09:00"},
                {"id": "b", "title": "B", "kind": "build", "start": "2026-11-02T13:50", "end": "2026-11-02T15:00",
                 "link": "https://example.invalid/b", "wiki": "wiki/b.md", "summary": "s"}]

    def test_finished_copy_is_marked_once_built_and_then_reused(self) -> None:
        data = master(dashboards=self.entries())
        scores = self.write("scores.json", data)
        dumps = self.tmp / "dumps"
        self.assertEqual([d["id"] for d in rc.to_copy(data, dumps)], ["w", "r"])   # nothing copied yet
        self.write("dumps/data/w/events/e1.json", {"at": "22:05", "text": "Done"})
        self.write("dumps/data/r/events/e1.json", {"at": "09:05", "text": "Started"})
        template = self.tmp / "index.html"
        template.write_text("<title>t</title>")
        rc.build(dumps, self.write("merged.json", []), self.tmp / "out", scores=scores, template=template, tz=EST)
        self.assertTrue((dumps / "data/w" / rc.FINAL).is_file())
        self.assertFalse((dumps / "data/r" / rc.FINAL).exists())       # running: copied fresh every time
        self.assertEqual([d["id"] for d in rc.to_copy(data, dumps)], ["r"])

    def test_a_copy_from_before_the_end_or_an_empty_one_is_not_final(self) -> None:
        import os
        entries = [master()["dashboards"][0], master()["dashboards"][0] | {"id": "e", "store": "data/e"}]
        data = master(dashboards=entries)
        scores = self.write("scores.json", data)
        dumps = self.tmp / "dumps"
        stale = self.write("dumps/data/w/events/e1.json", {"at": "22:05", "text": "Running"})
        before = datetime(2026, 11, 27, 22, 1, tzinfo=EST).timestamp()   # copied while it ran
        os.utime(stale, (before, before))
        (dumps / "data/e/lanes").mkdir(parents=True)                       # an interrupted, empty copy
        template = self.tmp / "index.html"
        template.write_text("<title>t</title>")
        rc.build(dumps, self.write("merged.json", []), self.tmp / "out", scores=scores, template=template, tz=EST)
        self.assertEqual([d["id"] for d in rc.to_copy(data, dumps)], ["w", "e"])

    def test_merged_command_starts_at_the_earliest_stored_dashboard(self) -> None:
        cmd = rc.merged_command(master(dashboards=self.entries()), limit=50)
        self.assertEqual(cmd[-2:], ["--search", "merged:>=2026-11-27"])   # the build sheet's 11-02 is not a store
        self.assertEqual(cmd[cmd.index("--limit") + 1], "50")


class MergedLimitTest(Case):
    def test_warns_only_when_the_list_reaches_the_limit(self) -> None:
        prs = [{"number": n, "mergedAt": "2026-11-28T03:05:00Z"} for n in range(3)]
        self.assertIsNone(rc.merged_warning(prs[:2], 3))
        self.assertIn("gh --limit of 3", rc.merged_warning(prs, 3) or "")

    def test_main_build_prints_the_warning(self) -> None:
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from unittest import mock
        scores = self.write("scores.json", master())
        self.write("dumps/data/w/events/e1.json", {"at": "22:05", "text": "Done"})
        merged = self.write("merged.json", [{"number": 1, "mergedAt": "2026-11-28T03:05:00Z"}])
        err = StringIO()
        with mock.patch.object(rc, "SCORES", scores), redirect_stderr(err), redirect_stdout(StringIO()):
            code = rc.main(["build", "--dumps", str(self.tmp / "dumps"), "--merged", str(merged),
                            "--out", str(self.tmp / "out"), "--merged-limit", "1"])
        self.assertEqual(code, 0)
        self.assertIn("WARN the merged list holds 1 PRs", err.getvalue())


if __name__ == "__main__":
    unittest.main()
