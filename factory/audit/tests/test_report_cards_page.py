"""factory/agent/report_cards_page.py: the scores master's rules, dashboard times and the page build."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import report_cards_page as rc  # noqa: E402


def master(**over: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "page": "https://example.invalid/page",
        "categories": [
            {
                "id": "code",
                "title": "Code",
                "scale": 10,
                "what": "w",
                "wiki": "wiki/x.md",
                "scores": [
                    {"date": "2026-11-26", "value": 7.5, "label": "a"},
                    {"date": "2026-11-27", "value": 8.0, "label": "b"},
                ],
                "table": {"columns": ["A", "B"], "rows": [["x", 1]]},
            }
        ],
        "unscored": [{"date": "2026-11-02", "title": "Old card", "text": "t"}],
        "dashboards": [
            {
                "id": "w",
                "title": "Wave",
                "start": "2026-11-27T22:00",
                "store": "data/w",
                "link": "https://example.invalid/d",
                "wiki": "wiki/w.md",
                "summary": "s",
            }
        ],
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
        data["categories"][0]["scores"][1]["value"] = 10.5
        with self.assertRaisesRegex(rc.CardsError, "not on 0..10"):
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


class SlippageTest(unittest.TestCase):
    def test_drop_is_marked(self) -> None:
        data = master()
        data["categories"][0]["scores"][1]["value"] = 7.4
        lines = rc.slippage(data)
        self.assertTrue(lines[0].startswith("SLIP Code: C (7.4)"), lines)
        self.assertIn("(-0.1)", lines[0])

    def test_rise_and_first_score(self) -> None:
        data = master()
        data["categories"].append(
            {
                "id": "ux",
                "title": "UX",
                "scale": 10,
                "what": "w",
                "wiki": "w",
                "scores": [{"date": "2026-11-28", "value": 6.8, "label": "x"}],
            }
        )
        lines = rc.slippage(data)
        self.assertEqual(lines[0], "Code: B- (8.0) on 2026-11-27, C (7.5) on 2026-11-26 (+0.5)")
        self.assertEqual(lines[1], "UX: D+ (6.8) on 2026-11-28 (first score)")


class LetterTest(unittest.TestCase):
    def test_grade_point_cutoffs_are_the_ten_point_ones_as_a_share_of_four(self) -> None:
        cases = [
            (4.0, "A+"),
            (3.84, "A+"),
            (3.83, "A"),
            (3.72, "A"),
            (3.6, "A-"),
            (3.48, "B+"),
            (3.47, "B"),
            (3.2, "B-"),
            (2.4, "D-"),
            (2.39, "F"),
        ]
        for value, grade in cases:
            self.assertEqual(rc.letter(value, 4), grade, value)

    def test_ten_point_cutoffs(self) -> None:
        cases = [
            (10, "A+"),
            (9.6, "A+"),
            (9.59, "A"),
            (9.3, "A"),
            (9, "A-"),
            (8.7, "B+"),
            (8.5, "B"),
            (8.3, "B"),
            (8, "B-"),
            (7.8, "C+"),
            (7.3, "C"),
            (6.0, "D-"),
            (4, "F"),
        ]
        for value, grade in cases:
            self.assertEqual(rc.letter(value, 10), grade, value)

    def test_other_scale_is_refused(self) -> None:
        data = master()
        data["categories"][0]["scale"] = 5
        with self.assertRaisesRegex(rc.CardsError, "scale 5"):
            rc.validate(data)


class MainTest(unittest.TestCase):
    def test_main_check_and_slippage_exit_codes(self) -> None:
        self.assertEqual(rc.main(["check"]), 0)
        self.assertIn(rc.main(["slippage"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
