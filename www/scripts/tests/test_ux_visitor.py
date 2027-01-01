"""The first-time visitor test's own arithmetic, with no browser and no model: www/scripts/ux_visitor.py"""

from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ux_visitor as uv

SPEC = tomllib.loads(uv.SPEC.read_text(encoding="utf-8"))


class VisitorTest(unittest.TestCase):
    def test_a_quote_counts_only_when_a_page_read_holds_it(self) -> None:
        read = ["Helix\nAbout [3: three and a half] turns, four inches apart."]
        self.assertTrue(uv.quoted("three and a half turns", read))
        self.assertTrue(uv.quoted("three and a half turns ... turns, four inches apart", read))
        self.assertFalse(uv.quoted("five inches", read))
        self.assertFalse(uv.quoted("the helix has two and a quarter turns at five inches", read))
        self.assertFalse(uv.quoted("", read))

    def test_only_a_page_left_the_way_it_was_entered_is_a_wrong_turn(self) -> None:
        walk = uv.Walk()
        for url in ("http://x/", "http://x/a/", "http://x/a/#part", "http://x/", "http://x/b/"):
            uv.turn(walk, url)
        self.assertEqual((walk.wrong, walk.path), (1, ["http://x/", "http://x/b/"]))

    def test_an_errand_earns_by_its_mark_less_its_wrong_turns(self) -> None:
        errand = SPEC["errand"][0]["id"]
        done = [
            {"id": errand, "answer": "a", "quoted": True, "wrong": 1},
            {"id": errand, "answer": "a", "quoted": True, "wrong": 9},
            {"id": errand, "answer": "a", "quoted": False, "wrong": 0},
            {"id": errand, "answer": "", "quoted": False, "wrong": 0},
        ]
        with mock.patch.object(uv, "ask", return_value={"mark": "right", "reason": ""}):
            uv.mark_errands(SPEC, done)
        self.assertEqual([d["score"] for d in done], [0.9, 0.5, 0.0, 0.0])

    def test_a_judge_that_skips_an_item_is_no_result(self) -> None:
        said = [{"items": [{"n": 1, "answer": "a"}]}, {"items": [{"n": 1, "mark": "right", "reason": ""}]}]
        with mock.patch.object(uv, "ask", side_effect=said), self.assertRaises(uv.VisitorError):
            uv.guesses(SPEC, ["one", "two"], "?", "", ["1", "2"])

    def test_each_item_weighs_the_same_however_often_it_ran(self) -> None:
        rows = [{"id": "a", "score": 1.0}, {"id": "a", "score": 1.0}, {"id": "b", "score": 0.0}]
        self.assertEqual(uv.share(rows), 0.5)


if __name__ == "__main__":
    unittest.main()
