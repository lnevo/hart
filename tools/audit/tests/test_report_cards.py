"""Report cards measured from code and their rubric: wiki/report-cards.md."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")

import report_cards as rc  # noqa: E402
import report_cards_measure as rm  # noqa: E402

RUBRIC = rc.load_rubric()
SEEN = {"imported": {"lib"}, "tested": {"lib"}}
CLEAN = {
    "kind": "py",
    "lines": 200,
    "parsed": True,
    "defs": 10,
    "untyped": 0,
    "longest_def": 30,
    "habits": {},
    "ruff": {},
}


def grade(**over: Any) -> float:
    return rc.file_grade("tools/x/lib.py", {**CLEAN, **over}, SEEN, RUBRIC)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


class Rubric(unittest.TestCase):
    def test_committed_rubric_passes_its_check(self) -> None:
        self.assertEqual(rc.monotone_problems(RUBRIC), [])

    def test_flat_or_rising_penalty_is_refused(self) -> None:
        bad = copy.deepcopy(RUBRIC)
        bad["code"]["file"]["penalty_tables"]["longest_def"] = [[40, 0.0], [100, 0.0]]
        self.assertTrue(rc.monotone_problems(bad))

    def test_area_moving_against_its_measure_is_refused(self) -> None:
        bad = copy.deepcopy(RUBRIC)
        bad["areas"]["project"]["Verification"]["points"] = [[4000, 9.0], [7000, 8.5]]
        self.assertTrue(rc.monotone_problems(bad))

    def test_interp_flat_before_linear_between_carried_after(self) -> None:
        table = [[10, 0.0], [20, -1.0]]
        self.assertEqual(rc.interp(5, table), 0.0)
        self.assertAlmostEqual(rc.interp(15, table), -0.5)
        self.assertAlmostEqual(rc.interp(30, table), -2.0)
        self.assertAlmostEqual(rc.interp(5, table, flat_start=False), 0.5)

    def test_lower_is_better_area_scores_higher_past_its_best_hand_point(self) -> None:
        spec = RUBRIC["areas"]["project"]["AI instructions"]
        best = min(x for x, _ in spec["points"])
        low = rc.area_cards(measures(root_agents_lines=best), RUBRIC, {})["project"]
        lower = rc.area_cards(measures(root_agents_lines=best - 20), RUBRIC, {})["project"]
        pick = lambda card: next(a["score"] for a in card["areas"] if a["area"] == "AI instructions")  # noqa: E731
        self.assertGreater(pick(lower), pick(low))


class BetterScoresHigher(unittest.TestCase):
    def test_clean_file_is_an_a(self) -> None:
        self.assertEqual(grade(), 4.0)

    def test_each_measure_moves_the_grade(self) -> None:
        worse = {
            "habits": {"dated-note": 2},
            "longest_def": 180,
            "untyped": 5,
            "ruff": {"C901": 2, "PLR0913": 1, "BLE001": 1},
            "lines": 900,
        }
        for key, value in worse.items():
            with self.subTest(key=key):
                self.assertLess(grade(**{key: value}), grade())

    def test_fewer_findings_score_higher(self) -> None:
        self.assertGreater(grade(ruff={"C901": 1}), grade(ruff={"C901": 3}))
        self.assertGreater(grade(longest_def=120), grade(longest_def=200))

    def test_untested_and_import_exit_depend_on_other_files(self) -> None:
        tested = rc.file_grade("a/lib.py", {**CLEAN, "habits": {"import-exit": 1}}, SEEN, RUBRIC)
        alone = rc.file_grade("a/other.py", {**CLEAN, "habits": {"import-exit": 1}}, SEEN, RUBRIC)
        self.assertLess(tested, 4.0)
        self.assertAlmostEqual(alone, 4.0 - RUBRIC["code"]["file"]["weights"]["untested"])

    def test_area_score_rises_with_a_better_measure(self) -> None:
        low = rc.area_cards(measures(test_functions=5000), RUBRIC, {})["project"]
        high = rc.area_cards(measures(test_functions=9000), RUBRIC, {})["project"]
        pick = lambda card: next(a["score"] for a in card["areas"] if a["area"] == "Verification")  # noqa: E731
        self.assertGreater(pick(high), pick(low))


def measures(**over: float) -> dict[str, float]:
    names = {spec["measure"] for areas in RUBRIC["areas"].values() for spec in areas.values()}
    return {**dict.fromkeys(names, 0.0), "adr_count": 35, "root_agents_lines": 80, **over}


class CodeCard(unittest.TestCase):
    def test_line_weighted_tests_and_parked_left_out(self) -> None:
        parked = RUBRIC["code"]["parked_files"][0]
        meas = {
            "tools/a/lib.py": {**CLEAN, "lines": 300},
            "tools/a/bad.py": {**CLEAN, "lines": 100, "habits": {"dated-note": 2}},
            "tools/a/tests/test_lib.py": {**CLEAN, "stems": ["lib", "bad"], "tests": 4},
            parked: {**CLEAN, "habits": {"dated-note": 9}},
        }
        card = rc.code_card(meas, RUBRIC)
        self.assertEqual(card["measurements"]["files_graded"], 2)
        self.assertEqual(card["measurements"]["parked_not_graded"], [parked])
        bad = 4.0 - 2 * RUBRIC["code"]["file"]["weights"]["habit"]
        self.assertAlmostEqual(card["value"], round((4.0 * 300 + bad * 100) / 400, 3))

    def test_judgment_areas_keep_their_last_hand_score(self) -> None:
        scores = {
            "categories": [
                {
                    "id": "ax",
                    "table": {
                        "rows": [["Memory", 9, 9.5, "x"], ["Housekeeping", 7.5, 9, "z"], ["Instructions", 8, "y"]]
                    },
                }
            ]
        }
        card = rc.area_cards(measures(root_agents_words=916, largest_skill_words=1198), RUBRIC, scores)["ax"]
        self.assertEqual(card["judgment_areas"], ["Memory", "Housekeeping"])
        self.assertAlmostEqual(card["value_with_last_judgment"], round((8.5 + 9.0 + 9.5 + 9) / 4, 2))


class Measure(unittest.TestCase):
    def test_measure_text_of_python(self) -> None:
        text = "import lib\n\n\ndef f(a, b: int) -> int:\n    return b\n\n\ndef test_x() -> None:\n    pass\n"
        got = rm.measure_text("tools/a/tests/test_m.py", text)
        self.assertEqual((got["lines"], got["defs"], got["untyped"], got["tests"]), (9, 2, 1, 1))
        self.assertIn("lib", got["stems"])

    def test_python2_file_is_measured_without_parsing(self) -> None:
        got = rm.measure_text("jmri/x.py", 'import jmri\nprint "hi"\n')
        self.assertFalse(got["parsed"])
        self.assertTrue(got["jython"])

    def test_tree_is_read_from_the_commit_and_cached_by_blob(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            (root / "tools/a").mkdir(parents=True)
            git(root.parent, "init", "-q", str(root))
            (root / "tools/a/lib.py").write_text("def f() -> int:\n    return 1\n")
            (root / "tools/a/run.sh").write_text("echo hi\n")
            (root / "README.md").write_text("not code\n")
            git(root, "add", ".")
            git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "one")
            (root / "tools/a/lib.py").write_text("changed, not committed\n")
            folder = Path(tmp) / "cache"
            entries = rm.tree(root, rm.resolve(root, "HEAD"))
            first, fresh = rm.measure_tree(root, entries, None, folder)
            again, fresh_again = rm.measure_tree(root, entries, None, folder)
        self.assertEqual(sorted(first), ["tools/a/lib.py", "tools/a/run.sh"])
        self.assertEqual(first["tools/a/lib.py"]["defs"], 1)
        self.assertEqual((fresh, fresh_again), (2, 0))
        self.assertEqual(first, again)

    def test_measure_writes_nothing_into_the_scores_master(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            scores = Path(tmp) / "scores.json"
            scores.write_text('{"categories": []}')
            root = Path(tmp) / "repo"
            (root / "tools/a").mkdir(parents=True)
            git(root.parent, "init", "-q", str(root))
            (root / "tools/a/lib.py").write_text("x = 1\n")
            (root / "AGENTS.md").write_text("one two three\n")
            git(root, "add", ".")
            git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "one")
            got = rc.measure(root, "HEAD", RUBRIC, use_ruff=False, cache=Path(tmp) / "cache", scores_file=scores)
            self.assertEqual(scores.read_text(), '{"categories": []}')
        self.assertEqual(got["measurements"]["root_agents_words"], 3)
        self.assertEqual(got["cards"]["code"]["measurements"]["files_graded"], 1)
        self.assertIn("judgment", got["cards"]["ux"])
        json.dumps(got)


if __name__ == "__main__":
    unittest.main()
