"""Report cards v2, scored by script: wiki/projects/kpi-v2.md."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent", "tools/audit")

import report_cards_v2 as v2  # noqa: E402

RUBRIC = {
    "data": {
        "Drift": {"drift_clean_share": [[1, 10], [0.5, 5]]},
        "Keys": {"kinds_with_key_share": [[1, 10], [0.5, 5]], "retired_key_problems": [[0, 10], [5, 5]]},
    }
}


class Score(unittest.TestCase):
    def test_an_area_is_the_mean_of_its_measures_and_the_card_the_mean_of_its_areas(self) -> None:
        got = v2.score({"drift_clean_share": 0.75, "kinds_with_key_share": 1.0, "retired_key_problems": 5}, RUBRIC)
        self.assertEqual([a["score"] for a in got["data"]["areas"]], [7.5, 7.5])
        self.assertEqual(got["data"]["value"], 7.5)

    def test_a_measure_that_did_not_run_leaves_the_card_unscored(self) -> None:
        got = v2.score({"drift_clean_share": 1.0, "kinds_with_key_share": 1.0}, RUBRIC)
        self.assertIsNone(got["data"]["value"])
        self.assertEqual(got["data"]["incomplete"], ["retired_key_problems"])
        self.assertEqual(got["data"]["letter"], "incomplete")

    def test_a_table_holds_between_0_and_10(self) -> None:
        self.assertEqual(v2.table_score(-3, [[0, 0], [4, 10]]), 0.0)
        self.assertEqual(v2.table_score(9, [[0, 0], [4, 10]]), 10.0)

    def test_the_rubric_file_has_a_table_of_two_points_or_more_for_every_measure(self) -> None:
        rubric, digest = v2.load()
        self.assertEqual(len(digest), 12)
        for card in v2.CARDS:
            for area, spec in rubric[card].items():
                for measure, points in spec.items():
                    self.assertGreaterEqual(len(points), 2, f"{card} / {area} / {measure}")

    def test_the_same_measures_give_the_same_provenance(self) -> None:
        got = {"commit": "a" * 40, "measures": {"tree": {"x": 1.0}, "window": {}, "machine": {}}}
        self.assertEqual(v2.provenance(got, "r"), v2.provenance(dict(got), "r"))


if __name__ == "__main__":
    unittest.main()
