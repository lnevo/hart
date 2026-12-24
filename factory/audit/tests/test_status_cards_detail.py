#!/usr/bin/env hart-python

import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status")
import cards_frozen  # noqa: E402

REPO = hartlib.root.REPO_ROOT
POINT = {"date": "2026-12-01", "value": 7.5, "label": "x"}


def reader(kept: dict) -> "callable":
    def read(path: str) -> str:
        if path != "docs/report-cards/breakdowns.json":
            raise OSError(path)
        return json.dumps(kept)

    return read


class FrozenCardsTest(unittest.TestCase):
    def test_the_breakdown_is_the_kept_one(self):
        scores = {"categories": [{"id": "code", "wiki": "w.md#c", "scores": [POINT]}]}
        got = cards_frozen.detail(scores, "sha1", reader({"code": {"value": 7.5, "areas": []}}))
        card = got["cards"]["code"]
        self.assertEqual(got["ref"], "sha1")
        self.assertEqual(card["latest"]["wiki"], "w.md#c")
        self.assertEqual(card["history"], [{"date": "2026-12-01", "value": 7.5, "label": "x"}])
        self.assertEqual(card["breakdown"], {"value": 7.5, "areas": []})
        self.assertIsNone(card["why"])

    def test_a_card_with_no_kept_breakdown_says_why(self):
        scores = {"categories": [{"id": "code", "scores": [POINT]}, {"id": "ux", "scores": []}]}
        got = cards_frozen.detail(scores, "s", reader({}))
        self.assertIsNone(got["cards"]["code"]["breakdown"])
        self.assertIn("no kept measures", got["cards"]["code"]["why"])
        self.assertEqual(got["cards"]["ux"]["why"], "no score yet")

    def test_letters_follow_the_cutoffs(self):
        self.assertEqual(cards_frozen.letter(9.6, 10), "A+")
        self.assertEqual(cards_frozen.letter(8.69, 10), "B")
        self.assertEqual(cards_frozen.letter(3.84, 4), "A+")
        self.assertEqual(cards_frozen.letter(1.0, 10), "F")

    def test_the_kept_breakdowns_match_the_last_recorded_value(self):
        # why: a drift between the breakdown and scores.json would show a different grade than the card
        scores = json.loads((REPO / "docs/report-cards/scores.json").read_text(encoding="utf-8"))
        got = cards_frozen.detail(scores, "t", lambda p: (REPO / p).read_text(encoding="utf-8"))
        for cat in scores["categories"]:
            point = cat["scores"][-1]
            b = got["cards"][cat["id"]]["breakdown"]
            if b is not None and "scaled" not in point:
                self.assertAlmostEqual(b["value"], point["value"], places=2, msg=cat["id"])


if __name__ == "__main__":
    unittest.main()
