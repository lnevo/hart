"""The nightly report card run: wiki/projects/rerail.md"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import report_cards_code as cc  # noqa: E402
import report_cards_nightly as nightly  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LAST_KEPT = "936a749528f6"
RUBRIC = cc.load_rubric()
TREE = nightly.Tree(ROOT, ROOT, "c" * 40)
DATA = {k: table[0][0] for tables in RUBRIC["data"].values() for k, table in tables.items()}
KEPT_FILES = ("scores.json", "breakdowns.json", "history-points.csv", "drops.csv")


def has_commit(ref: str) -> bool:
    done = subprocess.run(["git", "cat-file", "-e", f"{ref}^{{commit}}"], cwd=ROOT, capture_output=True, check=False)
    return done.returncode == 0


def fails(tree: nightly.Tree, rubric: object) -> tuple[dict, dict]:
    raise RuntimeError("broken")


class Golden(unittest.TestCase):
    @unittest.skipUnless(has_commit(LAST_KEPT), "a shallow clone without the last kept commit")
    def test_restored_grader_gives_the_last_kept_grade(self) -> None:
        card = cc.code_card(cc.commit_files(ROOT, LAST_KEPT, cc.ruff_binary(ROOT)), RUBRIC)
        self.assertEqual(card["grade_point"], 3.904)


class Scoring(unittest.TestCase):
    def score(self, card: str, collect: object) -> dict:
        with mock.patch.dict(nightly.COLLECT, {card: collect}):
            return nightly.score_card(card, TREE, RUBRIC)

    def test_full_data_scores_ten_and_drift_is_left_out(self) -> None:
        got = self.score("data", lambda t, r: (DATA, {}))
        self.assertEqual((got["value"], got["label"]), (10.0, "v2-repo"))
        self.assertNotIn("4 Drift", [a["area"] for a in got["breakdown"]["areas"]])

    def test_a_missing_measure_gives_no_value(self) -> None:
        short = {k: v for k, v in DATA.items() if k != "sidecars_pass_share"}
        got = self.score("data", lambda t, r: (short, {}))
        self.assertIsNone(got["value"])
        self.assertIn("sidecars_pass_share", got["breakdown"]["areas"][1]["not_measured"])

    def test_one_failing_card_leaves_the_others(self) -> None:
        cards = {"code": fails, "data": lambda t, r: (DATA, {})}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(nightly.COLLECT, cards):
            line = nightly.nightly(TREE, ["code", "data"], Path(tmp), "2026-01-01")
        self.assertIsNone(line["cards"]["code"]["value"])
        self.assertEqual(line["cards"]["data"]["value"], 10.0)

    def test_a_failing_data_part_keeps_the_other_figures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty = nightly.Tree(ROOT, Path(tmp), "c" * 40)
            got, extra = nightly.data_measures(empty, RUBRIC)
        self.assertNotIn("kinds", got)
        self.assertTrue(extra["errors"])

    def test_a_ux_run_of_named_pages_is_no_score(self) -> None:
        with self.assertRaises(cc.MeasureError):
            nightly.ux_areas({"rubric": "ux-6", "slices": {"0": ["/"]}})

    def test_a_ux_run_that_kept_no_result_is_no_score(self) -> None:
        with mock.patch.object(nightly, "run_group", return_value="not cached: a page was not read\n"):
            got = self.score("ux", nightly.ux_measures)
        self.assertIsNone(got["value"])

    def test_a_run_over_time_is_killed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(subprocess.TimeoutExpired):
            nightly.run_group(["sleep", "30"], Path(tmp), 1)


class Record(unittest.TestCase):
    def line(self, day: str, **cards: float) -> dict:
        return {"date": day, "commit": "c", "rubric": "r", "cards": {k: {"value": v} for k, v in cards.items()}}

    def test_a_second_run_that_night_replaces_and_never_doubles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            nightly.record(folder, self.line("2026-01-01", code=1.0))
            nightly.record(folder, self.line("2026-01-02", code=2.0, data=3.0))
            path = nightly.record(folder, self.line("2026-01-02", code=4.0))
            got = [json.loads(t) for t in path.read_text().splitlines()]
        self.assertEqual([g["date"] for g in got], ["2026-01-01", "2026-01-02"])
        self.assertEqual({k: v["value"] for k, v in got[1]["cards"].items()}, {"code": 4.0, "data": 3.0})

    def test_a_bad_line_is_kept_as_it_is(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / nightly.FILE).write_text("not json\n")
            path = nightly.record(Path(tmp), self.line("2026-01-01", code=1.0))
            self.assertEqual(path.read_text().splitlines()[0], "not json")

    def test_a_line_of_that_night_without_a_cards_table_is_damaged_and_the_night_is_written_new(self) -> None:
        for damaged in ('{"date": "2026-01-01"}', '{"date": "2026-01-01", "cards": null}'):
            with self.subTest(damaged), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / nightly.FILE).write_text(f"{damaged}\n")
                for value in (1.0, 2.0):
                    path = nightly.record(Path(tmp), self.line("2026-01-01", code=value))
                got = path.read_text().splitlines()
                self.assertEqual((got[0], len(got)), (damaged, 2))
                self.assertEqual(json.loads(got[1])["cards"], {"code": {"value": 2.0}})

    def test_the_old_points_are_not_written(self) -> None:
        kept = [ROOT / "docs/report-cards" / name for name in KEPT_FILES]
        before = [p.read_bytes() for p in kept]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(nightly.COLLECT, {"data": lambda t, r: (DATA, {})}):
            nightly.nightly(TREE, ["data"], Path(tmp), "2026-01-01")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], [nightly.FILE])
        self.assertEqual([p.read_bytes() for p in kept], before)


if __name__ == "__main__":
    unittest.main()
