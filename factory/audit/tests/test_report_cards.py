"""Report cards measured from code and their rubric: wiki/report-cards.md."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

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

    def test_two_points_at_one_measure_are_refused(self) -> None:
        for where, table in (
            ("last", [[0, 0.0], [40, -0.1], [40, -0.2]]),
            ("first", [[40, 0.0], [40, -0.1], [99, -0.3]]),
        ):
            with self.subTest(where=where):
                bad = copy.deepcopy(RUBRIC)
                bad["code"]["file"]["penalty_tables"]["longest_def"] = table
                self.assertTrue(rc.monotone_problems(bad))
        bad = copy.deepcopy(RUBRIC)
        bad["areas"]["project"]["Verification"]["points"] = [[4000, 8.5], [4000, 9.0]]
        self.assertTrue(rc.monotone_problems(bad))

    def test_malformed_rubric_is_a_problem_not_a_traceback(self) -> None:
        for drop in ("penalty_tables", "weights"):
            with self.subTest(drop=drop):
                bad = copy.deepcopy(RUBRIC)
                del bad["code"]["file"][drop]
                self.assertTrue(rc.monotone_problems(bad))
        bad = copy.deepcopy(RUBRIC)
        del bad["areas"]["project"]["Verification"]["points"]
        self.assertTrue(rc.monotone_problems(bad))
        bad = copy.deepcopy(RUBRIC)
        del bad["code"]["file"]["weights"]["habit"]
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

    def test_a_test_naming_a_shell_script_marks_it_tested(self) -> None:
        text = 'RUN = ["bash", "./jmri/scripts/pull_tables.sh"]\nFETCH = ROOT / "cats/scripts/fetch_cats_3.2.sh"\n'
        got = rm.measure_text("tools/x/tests/test_pull.py", text)
        self.assertEqual(got["sh_names"], ["cats/scripts/fetch_cats_3.2.sh", "jmri/scripts/pull_tables.sh"])
        self.assertNotIn("sh_names", rm.measure_text("tools/x/pull.py", text))
        seen = rc.stems_seen({"tools/x/tests/test_pull.py": got})
        self.assertTrue(rc.is_tested("jmri/scripts/pull_tables.sh", seen))
        self.assertTrue(rc.is_tested("cats/scripts/fetch_cats_3.2.sh", seen))
        self.assertFalse(rc.is_tested("tools/x/pull_tables.py", seen))
        self.assertFalse(rc.is_tested("tools/demo/run_thing.sh", seen))

    def test_a_shell_name_in_prose_does_not_count(self) -> None:
        text = '# runs like tools/x/a.sh does\n"""The b.sh script."""\nc = "see d.sh later"\n'
        self.assertEqual(rm.measure_text("tools/x/tests/test_a.py", text)["sh_names"], [])

    def test_a_test_naming_a_js_file_marks_it_tested(self) -> None:
        text = 'PAGE = ROOT / "factory/status/site/work/gantt.js"\nRUN = ["node", "./www/portal.js"]\n'
        got = rm.measure_text("tools/x/tests/test_js.py", text)
        self.assertEqual(got["js_names"], ["factory/status/site/work/gantt.js", "www/portal.js"])
        self.assertNotIn("js_names", rm.measure_text("tools/x/js.py", text))
        seen = rc.stems_seen({"tools/x/tests/test_js.py": got})
        self.assertTrue(rc.is_tested("factory/status/site/work/gantt.js", seen))
        self.assertTrue(rc.is_tested("www/portal.js", seen))
        self.assertFalse(rc.is_tested("www/other.js", seen))
        self.assertFalse(rc.is_tested("www/portal.sh", seen))

    def test_a_js_name_in_prose_does_not_count(self) -> None:
        text = '# runs like www/a.js does\n"""The b.js script."""\nc = "see d.js later"\n'
        self.assertEqual(rm.measure_text("tools/x/tests/test_a.py", text)["js_names"], [])

    def test_a_bare_js_name_two_files_share_credits_neither(self) -> None:
        test = {"tests": 1, "lines": 1, "kind": "py", "js_names": ["app.js", "x/once.js"]}
        meas = {"tools/tests/test_b.py": test, "a/app.js": {}, "b/app.js": {}, "x/once.js": {}}
        seen = rc.stems_seen(meas)
        self.assertFalse(rc.is_tested("a/app.js", seen))
        self.assertTrue(rc.is_tested("x/once.js", seen))

    def test_a_bare_name_two_scripts_share_credits_neither(self) -> None:
        test = {"tests": 1, "lines": 1, "kind": "py", "sh_names": ["build.sh", "x/once.sh"]}
        meas = {"tools/tests/test_b.py": test, "a/build.sh": {}, "b/build.sh": {}, "x/once.sh": {}}
        seen = rc.stems_seen(meas)
        self.assertFalse(rc.is_tested("a/build.sh", seen))
        self.assertTrue(rc.is_tested("x/once.sh", seen))

    def test_a_python_file_is_tested_as_before(self) -> None:
        self.assertTrue(rc.is_tested("a/lib.py", SEEN))
        self.assertFalse(rc.is_tested("a/other.py", SEEN))
        self.assertFalse(rc.is_tested("a/lib.sh", {"imported": set(), "tested": set()}))

    def test_penalties_name_what_the_grade_loses(self) -> None:
        messy = {**CLEAN, "lines": 900, "habits": {"dated-note": 1}, "ruff": {"C901": 9, "PLR0913": 3}}
        pen = rc.file_penalties("tools/x/lib.py", messy, SEEN, RUBRIC)
        weights = RUBRIC["code"]["file"]["weights"]
        self.assertAlmostEqual(4.0 - sum(pen.values()), rc.file_grade("tools/x/lib.py", messy, SEEN, RUBRIC))
        self.assertAlmostEqual(pen["complex"] + pen["args"] + pen["swallowed"], weights["lint_cap"])
        self.assertAlmostEqual(pen["args"] / pen["complex"], (3 * weights["args"]) / (9 * weights["complex"]))
        self.assertEqual(pen["habits"], weights["habit"])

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
        self.assertAlmostEqual(card["grade_point"], round((4.0 * 300 + bad * 100) / 400, 3))

    def test_the_card_is_the_grade_point_on_ten_points_with_nothing_added_or_taken_off(self) -> None:
        meas = {"tools/a/lib.py": {**CLEAN, "lines": 300, "habits": {"dated-note": 1}}}
        card = rc.code_card(meas, RUBRIC)
        self.assertEqual(card["scale"], 10)
        self.assertEqual(card["value"], round(card["grade_point"] * 2.5, 2))

    def test_the_line_weighted_costs_sum_back_to_the_grade_point(self) -> None:
        meas = {
            "tools/a/lib.py": {**CLEAN, "lines": 300},
            "tools/a/big.py": {**CLEAN, "lines": 900, "longest_def": 180, "untyped": 5},
            "tools/a/lint.py": {**CLEAN, "lines": 120, "ruff": {"C901": 2, "PLR0913": 1, "BLE001": 1}},
            "tools/a/old.py": {**CLEAN, "lines": 80, "habits": {"dated-note": 2}},
            "tools/a/tests/test_lib.py": {**CLEAN, "stems": ["lib", "big"], "tests": 4},
        }
        card = rc.code_card(meas, RUBRIC)
        self.assertEqual(set(rc.COMPONENTS), set(card["costs"]))
        self.assertEqual(0, card["measurements"]["clamped_files"])
        for k in ("size", "habits", "untested", "longest_def", "untyped", "complex", "args", "swallowed"):
            with self.subTest(component=k):
                self.assertGreater(card["costs"][k], 0)
        self.assertAlmostEqual(4.0 - sum(card["costs"].values()), card["grade_point"], places=3)

    def test_a_file_held_at_0_is_counted_as_clamped(self) -> None:
        meas = {"tools/a/bad.py": {**CLEAN, "lines": 4000, "habits": {"dated-note": 9}, "longest_def": 400}}
        card = rc.code_card(meas, RUBRIC)
        self.assertEqual(1, card["measurements"]["clamped_files"])
        self.assertEqual(0.0, card["grade_point"])
        self.assertGreater(sum(card["costs"].values()), 4.0)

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

    def test_cache_folder_follows_the_measuring_code(self) -> None:
        before = rm.cache_dir("0.1", Path("/c"))
        self.assertEqual(before, rm.cache_dir("0.1", Path("/c")))
        with mock.patch.object(rm, "RUFF_RULES", (*rm.RUFF_RULES, "E501")):
            self.assertNotEqual(rm.cache_dir("0.1", Path("/c")), before)
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / "check_habits.py"
            edited.write_bytes(Path(rm.check_habits.__file__).read_bytes() + b"# one more rule\n")
            with mock.patch.object(rm, "check_habits", SimpleNamespace(__file__=str(edited))):
                self.assertNotEqual(rm.cache_dir("0.1", Path("/c")), before)

    def test_proposal_is_named_by_commit_and_written_whole(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = rc.proposal_path("ab" * 20, Path(tmp))
            self.assertEqual(out.name, "proposed-abababababab.json")
            rc.write_atomic(out, "one\n")
            rc.write_atomic(out, "two\n")
            self.assertEqual(out.read_text(), "two\n")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], [out.name])

    def test_missing_instructions_are_an_error_not_a_ten(self) -> None:
        for name, files in (
            ("no AGENTS.md", {".claude/skills/s/SKILL.md": "a b\n"}),
            ("empty AGENTS.md", {"AGENTS.md": "\n", ".claude/skills/s/SKILL.md": "a b\n"}),
            ("no skills", {"AGENTS.md": "one two\n"}),
        ):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = commit_repo(Path(tmp), {"tools/a/lib.py": "x = 1\n", **files})
                with self.assertRaises(rc.CardError):
                    rc.measure(
                        root, "HEAD", RUBRIC, use_ruff=False, cache=Path(tmp) / "cache", scores_file=Path(tmp) / "none"
                    )

    def test_measure_writes_nothing_into_the_scores_master(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            scores = Path(tmp) / "scores.json"
            scores.write_text('{"categories": []}')
            root = Path(tmp) / "repo"
            (root / "tools/a").mkdir(parents=True)
            git(root.parent, "init", "-q", str(root))
            (root / "tools/a/lib.py").write_text("x = 1\n")
            (root / "AGENTS.md").write_text("one two three\n")
            (root / ".claude/skills/s").mkdir(parents=True)
            (root / ".claude/skills/s/SKILL.md").write_text("a skill\n")
            git(root, "add", ".")
            git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "one")
            got = rc.measure(root, "HEAD", RUBRIC, use_ruff=False, cache=Path(tmp) / "cache", scores_file=scores)
            self.assertEqual(scores.read_text(), '{"categories": []}')
        self.assertEqual(got["measurements"]["root_agents_words"], 3)
        self.assertEqual(got["cards"]["code"]["measurements"]["files_graded"], 1)
        self.assertIn("judgment", got["cards"]["ux"])
        json.dumps(got)


def commit_repo(tmp: Path, files: dict[str, str]) -> Path:
    root = tmp / "repo"
    root.mkdir()
    git(tmp, "init", "-q", str(root))
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    git(root, "add", ".")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "one")
    return root


class GradeFiles(unittest.TestCase):
    def grade(self, files: dict[str, str], edits: dict[str, str | None], named: list[str]) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmp:
            root = commit_repo(Path(tmp), files)
            for rel, text in edits.items():
                if text is None:
                    (root / rel).unlink()
                else:
                    (root / rel).parent.mkdir(parents=True, exist_ok=True)
                    (root / rel).write_text(text)
            return rc.grade_files(root, named, "HEAD", RUBRIC, rc.MeasureSetup(None, Path(tmp) / "cache"))

    def test_a_working_tree_edit_is_graded_against_the_base(self) -> None:
        long_def = "def f() -> int:\n" + "    x = 1\n" * 120 + "    return x\n"
        got = self.grade({"tools/a/lib.py": "x = 1\n"}, {"tools/a/lib.py": long_def}, ["tools/a/lib.py"])
        row = got["files"][0]
        self.assertEqual(row["before"]["grade"], 4.0 - RUBRIC["code"]["file"]["weights"]["untested"])
        self.assertIn("longest_def", row["after"]["penalties"])
        self.assertEqual(got["dropped"], ["tools/a/lib.py"])
        self.assertTrue(got["set_dropped"])

    def test_a_split_is_judged_by_the_set(self) -> None:
        big = "".join(f"def f{n}() -> int:\n    return {n}\n\n\n" for n in range(300))
        half = "".join(f"def f{n}() -> int:\n    return {n}\n\n\n" for n in range(150))
        got = self.grade(
            {"tools/a/big.py": big},
            {"tools/a/big.py": None, "tools/a/one.py": half, "tools/a/two.py": half},
            ["tools/a/big.py", "tools/a/one.py", "tools/a/two.py"],
        )
        by = {r["path"]: r for r in got["files"]}
        self.assertNotIn("after", by["tools/a/big.py"])
        self.assertNotIn("before", by["tools/a/one.py"])
        self.assertEqual(got["dropped"], [])
        self.assertFalse(got["set_dropped"])
        self.assertGreaterEqual(got["set"]["after"]["grade"], got["set"]["before"]["grade"])

    def test_vendored_and_test_files_are_not_graded(self) -> None:
        got = self.grade(
            {"www/vendor/q.js": "var a;\n", "tools/a/tests/test_x.py": "def test_x() -> None:\n    pass\n"},
            {},
            ["www/vendor/q.js", "tools/a/tests/test_x.py"],
        )
        self.assertEqual([set(r) for r in got["files"]], [{"path"}, {"path"}])
        self.assertIsNone(got["set"]["before"]["grade"])
        self.assertFalse(got["set_dropped"])

    def test_files_needs_paths_and_measure_takes_none(self) -> None:
        self.assertEqual(rc.main(["files"]), 2)
        self.assertEqual(rc.main(["check", "tools/a.py"]), 2)

    def test_dot_and_absolute_paths_name_the_same_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = commit_repo(Path(tmp), {"tools/a/lib.py": "x = 1\n"})
            for given in ("./tools/a/lib.py", str(root / "tools/a/lib.py")):
                with self.subTest(given=given), mock.patch.object(Path, "cwd", return_value=root):
                    got = rc.grade_files(root, [given], "HEAD", RUBRIC, rc.MeasureSetup(None, Path(tmp) / "cache"))
                    self.assertEqual(got["files"][0]["path"], "tools/a/lib.py")
                    self.assertIn("before", got["files"][0])
            with self.assertRaises(rc.CardError):
                rc.grade_files(
                    root, [str(Path(tmp) / "elsewhere.py")], "HEAD", RUBRIC, rc.MeasureSetup(None, Path(tmp) / "cache")
                )

    def test_deleting_dead_code_is_no_drop(self) -> None:
        got = self.grade({"tools/a/old.py": "x = 1\n"}, {"tools/a/old.py": None}, ["tools/a/old.py"])
        self.assertIsNone(got["set"]["after"]["grade"])
        self.assertFalse(got["set_dropped"])
        self.assertEqual(got["dropped"], [])


if __name__ == "__main__":
    unittest.main()
