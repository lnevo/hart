#!/usr/bin/env hart-python

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import cards_detail  # noqa: E402

REPO = hartlib.root.REPO_ROOT
RUBRIC = '[code."Size"]\nfiles = [[0, 10], [10, 0]]\n[code."Habits"]\nswallowed = [[0, 10], [4, 6]]\n'
MEASURES = {"commit": "abc", "measures": {"tree": {"files": 5, "swallowed": 2}}}
POINT = {
    "date": "2026-12-01",
    "value": 7.5,
    "label": "x",
    "provenance": {"commit": "abc", "rubric": "r", "measures": "m"},
}


def read(path: str) -> str:
    kept = {"docs/report-cards/measures/abc-m.json": json.dumps(MEASURES), "docs/report-cards/rubrics/r.toml": RUBRIC}
    if path not in kept:
        raise OSError(path)
    return kept[path]


class CardsDetailTest(unittest.TestCase):
    def test_breakdown_is_the_v2_score(self):
        # why: the portal shows the numbers the card was scored with, from report_cards_v2's own score()
        scores = {"categories": [{"id": "code", "wiki": "w.md#c", "scores": [POINT]}]}
        got = cards_detail.build(scores, "sha1", read)
        card = got["cards"]["code"]
        self.assertEqual(got["ref"], "sha1")
        self.assertEqual(card["latest"]["wiki"], "w.md#c")
        self.assertEqual(card["history"], [{"date": "2026-12-01", "value": 7.5, "label": "x"}])
        b = card["breakdown"]
        self.assertAlmostEqual(b["value"], (5 + 8) / 2)
        sizes = {a["area"]: a for a in b["areas"]}
        self.assertEqual(sizes["Size"]["measures"][0]["target"], "0")
        self.assertEqual(sizes["Size"]["measures"][0]["name"], "Files")
        self.assertEqual(sizes["Habits"]["measures"][0]["points"], 8.0)
        self.assertEqual(sizes["Habits"]["weight"], 1.0)

    def test_missing_inputs_say_why(self):
        scores = {"categories": [{"id": "code", "scores": [POINT]}, {"id": "ux", "scores": []}]}
        got = cards_detail.build(scores, "s", lambda p: read("none"))
        self.assertIsNone(got["cards"]["code"]["breakdown"])
        self.assertIn("not kept", got["cards"]["code"]["why"])
        self.assertEqual(got["cards"]["ux"]["why"], "no score yet")

    def test_cache_is_by_sha(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "c.json"
            f.write_text(json.dumps({"format": cards_detail.FORMAT, "ref": "a", "cards": {}}))
            self.assertIsNotNone(cards_detail.cached(f, "a"))
            self.assertIsNone(cards_detail.cached(f, "b"))
            self.assertIsNone(cards_detail.cached(Path(d) / "none.json", "a"))

    def test_kept_scores_reproduce_the_recorded_value(self):
        # why: a drift between the breakdown and scores.json would show the owner a different grade than the card
        scores = json.loads((REPO / "docs/report-cards/scores.json").read_text(encoding="utf-8"))
        got = cards_detail.build(scores, "t", lambda p: (REPO / p).read_text(encoding="utf-8"))
        for cat in scores["categories"]:
            point = cat["scores"][-1]
            b = got["cards"][cat["id"]]["breakdown"]
            if b is not None and "scaled" not in point:
                self.assertAlmostEqual(b["value"], point["value"], places=2, msg=cat["id"])


if __name__ == "__main__":
    unittest.main()
