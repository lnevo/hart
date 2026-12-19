"""The code card: per-file measurements, file grades and the line-weighted grade point (wiki/report-cards.md)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import report_cards_code as cc  # noqa: E402
import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402

RUBRIC = cc.load_rubric()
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
    return cc.file_grade("tools/x/lib.py", {**CLEAN, **over}, SEEN, RUBRIC)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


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


class Rubric(unittest.TestCase):
    def test_each_committed_penalty_table_starts_at_0_and_falls_at_every_point(self) -> None:
        tables = RUBRIC["code"]["file"]["penalty_tables"]
        self.assertEqual({"size_share", "longest_def"}, set(tables))
        for name, table in tables.items():
            with self.subTest(table=name):
                xs = [x for x, _ in table]
                ys = [y for _, y in sorted(table)]
                self.assertEqual(xs, sorted(set(xs)))
                self.assertEqual(ys[0], 0)
                self.assertTrue(all(b < a for a, b in zip(ys, ys[1:], strict=False)))

    def test_a_rubric_that_cannot_be_read_is_a_measure_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "rubric.toml"
            bad.write_text("[code\n")
            for path in (bad, Path(tmp) / "none.toml"):
                with self.subTest(path=path.name), self.assertRaises(cc.MeasureError):
                    cc.load_rubric(path)

    def test_interp_flat_before_linear_between_carried_after(self) -> None:
        table = [[10, 0.0], [20, -1.0]]
        self.assertEqual(cc.interp(5, table), 0.0)
        self.assertAlmostEqual(cc.interp(15, table), -0.5)
        self.assertAlmostEqual(cc.interp(30, table), -2.0)
        self.assertAlmostEqual(cc.interp(5, table, flat_start=False), 0.5)
        self.assertEqual(cc.interp(99, [[1, 7.0]]), 7.0)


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
        tested = cc.file_grade("a/lib.py", {**CLEAN, "habits": {"import-exit": 1}}, SEEN, RUBRIC)
        alone = cc.file_grade("a/other.py", {**CLEAN, "habits": {"import-exit": 1}}, SEEN, RUBRIC)
        self.assertLess(tested, 4.0)
        self.assertAlmostEqual(alone, 4.0 - RUBRIC["code"]["file"]["weights"]["untested"])

    def test_a_shell_or_js_file_pays_only_for_its_size(self) -> None:
        pen = cc.file_penalties("tools/x/run.sh", {"kind": "sh", "lines": 10}, SEEN, RUBRIC)
        self.assertEqual(list(pen), ["size"])

    def test_a_test_naming_a_shell_script_marks_it_tested(self) -> None:
        text = 'RUN = ["bash", "./jmri/scripts/pull_tables.sh"]\nFETCH = ROOT / "cats/scripts/fetch_cats_3.2.sh"\n'
        got = cc.measure_text("tools/x/tests/test_pull.py", text)
        self.assertEqual(got["sh_names"], ["cats/scripts/fetch_cats_3.2.sh", "jmri/scripts/pull_tables.sh"])
        self.assertNotIn("sh_names", cc.measure_text("tools/x/pull.py", text))
        seen = cc.stems_seen({"tools/x/tests/test_pull.py": got})
        self.assertTrue(cc.is_tested("jmri/scripts/pull_tables.sh", seen))
        self.assertTrue(cc.is_tested("cats/scripts/fetch_cats_3.2.sh", seen))
        self.assertFalse(cc.is_tested("tools/x/pull_tables.py", seen))
        self.assertFalse(cc.is_tested("tools/demo/run_thing.sh", seen))

    def test_a_shell_name_in_prose_does_not_count(self) -> None:
        text = '# runs like tools/x/a.sh does\n"""The b.sh script."""\nc = "see d.sh later"\n'
        self.assertEqual(cc.measure_text("tools/x/tests/test_a.py", text)["sh_names"], [])

    def test_a_test_naming_a_js_file_marks_it_tested(self) -> None:
        text = 'PAGE = ROOT / "factory/status/site/work/gantt.js"\nRUN = ["node", "./www/portal.js"]\n'
        got = cc.measure_text("tools/x/tests/test_js.py", text)
        self.assertEqual(got["js_names"], ["factory/status/site/work/gantt.js", "www/portal.js"])
        self.assertNotIn("js_names", cc.measure_text("tools/x/js.py", text))
        seen = cc.stems_seen({"tools/x/tests/test_js.py": got})
        self.assertTrue(cc.is_tested("factory/status/site/work/gantt.js", seen))
        self.assertTrue(cc.is_tested("www/portal.js", seen))
        self.assertFalse(cc.is_tested("www/other.js", seen))
        self.assertFalse(cc.is_tested("www/portal.sh", seen))

    def test_a_js_name_in_prose_does_not_count(self) -> None:
        text = '# runs like www/a.js does\n"""The b.js script."""\nc = "see d.js later"\n'
        self.assertEqual(cc.measure_text("tools/x/tests/test_a.py", text)["js_names"], [])

    def test_a_bare_js_name_two_files_share_credits_neither(self) -> None:
        test = {"tests": 1, "lines": 1, "kind": "py", "js_names": ["app.js", "x/once.js"]}
        meas = {"tools/tests/test_b.py": test, "a/app.js": {}, "b/app.js": {}, "x/once.js": {}}
        seen = cc.stems_seen(meas)
        self.assertFalse(cc.is_tested("a/app.js", seen))
        self.assertTrue(cc.is_tested("x/once.js", seen))

    def test_a_bare_name_two_scripts_share_credits_neither(self) -> None:
        test = {"tests": 1, "lines": 1, "kind": "py", "sh_names": ["build.sh", "x/once.sh"]}
        meas = {"tools/tests/test_b.py": test, "a/build.sh": {}, "b/build.sh": {}, "x/once.sh": {}}
        seen = cc.stems_seen(meas)
        self.assertFalse(cc.is_tested("a/build.sh", seen))
        self.assertTrue(cc.is_tested("x/once.sh", seen))

    def test_a_python_file_is_tested_as_before(self) -> None:
        self.assertTrue(cc.is_tested("a/lib.py", SEEN))
        self.assertFalse(cc.is_tested("a/other.py", SEEN))
        self.assertFalse(cc.is_tested("a/lib.sh", {"imported": set(), "tested": set()}))

    def test_penalties_name_what_the_grade_loses(self) -> None:
        messy = {**CLEAN, "lines": 900, "habits": {"dated-note": 1}, "ruff": {"C901": 9, "PLR0913": 3}}
        pen = cc.file_penalties("tools/x/lib.py", messy, SEEN, RUBRIC)
        weights = RUBRIC["code"]["file"]["weights"]
        self.assertAlmostEqual(4.0 - sum(pen.values()), cc.file_grade("tools/x/lib.py", messy, SEEN, RUBRIC))
        self.assertAlmostEqual(pen["complex"] + pen["args"] + pen["swallowed"], weights["lint_cap"])
        self.assertAlmostEqual(pen["args"] / pen["complex"], (3 * weights["args"]) / (9 * weights["complex"]))
        self.assertEqual(pen["habits"], weights["habit"])


class CodeCard(unittest.TestCase):
    def test_line_weighted_tests_and_parked_left_out(self) -> None:
        parked = RUBRIC["code"]["parked_files"][0]
        meas = {
            "tools/a/lib.py": {**CLEAN, "lines": 300},
            "tools/a/bad.py": {**CLEAN, "lines": 100, "habits": {"dated-note": 2}},
            "tools/a/tests/test_lib.py": {**CLEAN, "stems": ["lib", "bad"], "tests": 4},
            parked: {**CLEAN, "habits": {"dated-note": 9}},
        }
        card = cc.code_card(meas, RUBRIC)
        self.assertEqual(card["measurements"]["files_graded"], 2)
        self.assertEqual(card["measurements"]["lines_graded"], 400)
        self.assertEqual(card["measurements"]["test_functions"], 4)
        bad = 4.0 - 2 * RUBRIC["code"]["file"]["weights"]["habit"]
        self.assertAlmostEqual(card["grade_point"], round((4.0 * 300 + bad * 100) / 400, 3))

    def test_the_card_is_the_grade_point_on_ten_points_with_nothing_added_or_taken_off(self) -> None:
        meas = {"tools/a/lib.py": {**CLEAN, "lines": 300, "habits": {"dated-note": 1}}}
        card = cc.code_card(meas, RUBRIC)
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
        card = cc.code_card(meas, RUBRIC)
        self.assertEqual(set(cc.COMPONENTS), set(card["costs"]))
        self.assertEqual(0, card["measurements"]["clamped_files"])
        for k in cc.COMPONENTS:
            with self.subTest(component=k):
                self.assertGreater(card["costs"][k], 0)
        self.assertAlmostEqual(4.0 - sum(card["costs"].values()), card["grade_point"], places=3)

    def test_a_file_held_at_0_is_counted_as_clamped(self) -> None:
        meas = {"tools/a/bad.py": {**CLEAN, "lines": 4000, "habits": {"dated-note": 9}, "longest_def": 400}}
        card = cc.code_card(meas, RUBRIC)
        self.assertEqual(1, card["measurements"]["clamped_files"])
        self.assertEqual(1, card["measurements"]["files_over_1000_lines"])
        self.assertEqual(0.0, card["grade_point"])
        self.assertGreater(sum(card["costs"].values()), 4.0)

    def test_the_grades_are_counted_by_letter_range(self) -> None:
        meas = {
            "tools/a/lib.py": {**CLEAN, "lines": 300},
            "tools/a/bad.py": {**CLEAN, "lines": 100, "habits": {"dated-note": 2}, "longest_def": 400},
        }
        got = cc.code_card(meas, RUBRIC)["measurements"]
        self.assertEqual((got["a_range_files"], got["c_and_d_files"]), (1, 1))

    def test_no_graded_file_is_a_zero_not_a_division_error(self) -> None:
        self.assertEqual(cc.code_card({}, RUBRIC)["grade_point"], 0.0)


class Measure(unittest.TestCase):
    def test_measure_text_of_python(self) -> None:
        text = "import lib\n\n\ndef f(a, b: int) -> int:\n    return b\n\n\ndef test_x() -> None:\n    pass\n"
        got = cc.measure_text("tools/a/tests/test_m.py", text)
        self.assertEqual((got["lines"], got["defs"], got["untyped"], got["tests"]), (9, 2, 1, 1))
        self.assertIn("lib", got["stems"])

    def test_methods_and_star_arguments_count_for_typing(self) -> None:
        text = (
            "class A:\n    def __init__(self, a: int):\n        pass\n\n"
            "    def m(self, *rest) -> None:\n        pass\n\n"
            "def g(**kw: int):\n    pass\n"
        )
        got = cc.measure_text("tools/a/m.py", text)
        self.assertEqual((got["defs"], got["untyped"]), (3, 2))

    def test_python2_file_is_measured_without_parsing(self) -> None:
        got = cc.measure_text("jmri/x.py", 'import jmri\nprint "hi"\n')
        self.assertFalse(got["parsed"])
        self.assertTrue(got["jython"])

    def test_a_shell_file_is_measured_by_lines_and_its_last_line_counts_without_a_newline(self) -> None:
        self.assertEqual(cc.measure_text("tools/a/run.sh", "echo a\necho b"), {"lines": 2, "kind": "sh"})
        self.assertEqual(cc.line_count(""), 0)

    def test_tree_is_read_from_the_commit_and_cached_by_blob(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = commit_repo(
                Path(tmp),
                {
                    "tools/a/lib.py": "def f() -> int:\n    return 1\n",
                    "tools/a/run.sh": "echo hi\n",
                    "README.md": "x\n",
                },
            )
            (root / "tools/a/lib.py").write_text("changed, not committed\n")
            folder = Path(tmp) / "cache"
            entries = cc.tree(root, cc.resolve(root, "HEAD"))
            first, fresh = cc.measure_tree(root, entries, None, folder)
            again, fresh_again = cc.measure_tree(root, entries, None, folder)
        self.assertEqual(sorted(first), ["tools/a/lib.py", "tools/a/run.sh"])
        self.assertEqual(first["tools/a/lib.py"]["defs"], 1)
        self.assertEqual((fresh, fresh_again), (2, 0))
        self.assertEqual(first, again)

    def fresh_tally(self) -> None:
        tally: Counter[str] = Counter()
        written: set[Path] = set()
        touched: set[Path] = set()
        for patch in (
            mock.patch.object(cc, "TALLY", tally),
            mock.patch.object(cc, "WRITTEN", written),
            mock.patch.object(cc, "TOUCHED", touched),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_cache_line_counts_only_entries_there_before_the_run_as_hits(self) -> None:
        self.fresh_tally()
        with tempfile.TemporaryDirectory() as tmp:
            root = commit_repo(Path(tmp), {"tools/a/lib.py": "x = 1\n", "tools/a/run.sh": "echo hi\n"})
            folder = Path(tmp) / "cache"
            entries = cc.tree(root, cc.resolve(root, "HEAD"))
            self.assertEqual("cache miss, 0 blobs measured (0 read from the cache)", cc.cache_line())
            cc.measure_tree(root, entries, None, folder)
            self.assertEqual("cache miss, 2 blobs measured (0 read from the cache)", cc.cache_line())
            # why: a second side of one cold run reads what the first wrote: still a miss
            cc.measure_tree(root, entries, None, folder)
            self.assertEqual("cache miss, 2 blobs measured (0 read from the cache)", cc.cache_line())
            cc.WRITTEN.clear()  # why: a new run, with the entries restored
            cc.measure_tree(root, entries, None, folder)
            self.assertEqual("cache hit, 2 blobs measured (2 read from the cache)", cc.cache_line())

    def test_prune_keeps_what_the_run_read_or_wrote_and_drops_the_rest(self) -> None:
        self.fresh_tally()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "rc"
            old = base / "files" / "codeold-ruff1"
            old.mkdir(parents=True)
            (old / "dead.json").write_text("{}")
            self.assertEqual(0, cc.prune(base), "a run that touched nothing prunes nothing")
            self.assertTrue((old / "dead.json").is_file())
            root = commit_repo(Path(tmp), {"tools/a/lib.py": "x = 1\n"})
            folder = cc.cache_dir("1", base)
            cc.measure_tree(root, cc.tree(root, cc.resolve(root, "HEAD")), None, folder)
            (folder / "stale.json").write_text("{}")
            self.assertEqual(2, cc.prune(base))
            self.assertFalse(old.exists())
            self.assertEqual(1, len(list(folder.iterdir())))

    def test_a_ref_git_cannot_resolve_is_a_measure_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = commit_repo(Path(tmp), {"tools/a/lib.py": "x = 1\n"})
            with self.assertRaises(cc.MeasureError):
                cc.resolve(root, "no-such-ref")
            with self.assertRaisesRegex(cc.MeasureError, "missing"):
                cc.read_blobs(root, ["0" * 40])

    def test_ruff_findings_are_stored_with_the_measures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = commit_repo(Path(tmp), {"tools/a/lib.py": "x = 1\n", "jmri/old.py": 'print "hi"\n'})
            seen: list[list[str]] = []

            def counts(ruff: Path, texts: dict[str, str]) -> dict[str, dict[str, int]]:
                seen.append(sorted(texts))
                return {"tools/a/lib.py": {"C901": 1}}

            with mock.patch.object(cc, "ruff_counts", counts):
                got, _ = cc.measure_tree(root, cc.tree(root, "HEAD"), Path("/bin/ruff"), Path(tmp) / "cache")
        self.assertEqual(seen, [["tools/a/lib.py"]])
        self.assertEqual(got["tools/a/lib.py"]["ruff"], {"C901": 1})

    def test_ruff_missing_or_failing_is_a_measure_error(self) -> None:
        def missing(*_: object) -> Path:
            raise cc.check_ruff.RuffSetupError("no ruff at the pinned version")

        def failing(*_: object) -> dict[str, dict[str, int]]:
            raise cc.lint_ratchet.LintError("ruff crashed")

        with mock.patch.object(cc.check_ruff, "find_ruff", missing), self.assertRaises(cc.MeasureError):
            cc.ruff_binary(hartlib.root.REPO_ROOT)
        with mock.patch.object(cc.lint_ratchet, "counts", failing), self.assertRaises(cc.MeasureError):
            cc.ruff_counts(Path("/bin/ruff"), {"a.py": "x = 1\n"})

    def test_cache_folder_follows_the_measuring_code(self) -> None:
        before = cc.cache_dir("0.1", Path("/c"))
        self.assertEqual(before, cc.cache_dir("0.1", Path("/c")))
        with mock.patch.object(cc, "RUFF_RULES", (*cc.RUFF_RULES, "E501")):
            self.assertNotEqual(cc.cache_dir("0.1", Path("/c")), before)
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / "check_habits.py"
            edited.write_bytes(Path(cc.check_habits.__file__).read_bytes() + b"# one more rule\n")
            with mock.patch.object(cc, "check_habits", SimpleNamespace(__file__=str(edited))):
                self.assertNotEqual(cc.cache_dir("0.1", Path("/c")), before)


class V2Measures(unittest.TestCase):
    def test_the_v2_code_measures_tested_share_and_file_grades_come_from_the_commit(self) -> None:
        test = "import lib\n\ndef test_a() -> None:\n    lib.f()\n"
        files = {
            "tools/a/lib.py": "def f() -> int:\n    return 1\n",
            "tools/a/other.py": "x = 1\n",
            "tools/a/tests/test_lib.py": test,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = commit_repo(Path(tmp), files)
            measured = cc.commit_files

            def in_tmp(root: Path, ref: str, ruff: Path | None) -> dict[str, dict[str, Any]]:
                return measured(root, ref, ruff, Path(tmp) / "cache")

            with (
                mock.patch.object(cc, "ruff_binary", lambda root: None),
                mock.patch.object(cc, "commit_files", in_tmp),
            ):
                got = m2.code(root, "HEAD")
                share = m2.tested_share(root)
                grades = v2.file_grades(root)
        self.assertEqual(grades["tools/a/lib.py"][0], 4.0)
        self.assertEqual(grades["tools/a/other.py"][1]["untested"], 0.1)
        self.assertNotIn("tools/a/tests/test_lib.py", grades)
        self.assertEqual(got["code_files"], 2)
        self.assertEqual(got["files_over_1000_lines"], 0)
        self.assertAlmostEqual(got["test_functions_per_kloc"], 1 / (3 / 1000))
        self.assertEqual(got["code_grade_point"], round((4.0 * 2 + 3.9 * 1) / 3, 3))
        self.assertEqual(set(got), {
            "code_grade_point", "code_files", "c_and_d_share", "files_over_1000_lines", "test_functions_per_kloc",
            "code_c_and_d_files", "code_a_range_files", *(f"code_cost_{k}" for k in cc.COMPONENTS),
        })  # fmt: skip
        self.assertEqual(share, 0.5)

    def test_the_code_measure_takes_ruff_from_the_ruff_root_not_the_side_measured(self) -> None:
        # why: a PR that bumps ruff has an older side pinning a ruff CI never installed; every side uses one binary
        asked: list[str] = []

        def find(pin: str, _places: list[Path]) -> Path:
            asked.append(pin)
            return Path("/bin/ruff")

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "old").mkdir()
            (Path(tmp) / "new").mkdir()
            old = commit_repo(Path(tmp) / "old", {"requirements.txt": "ruff==0.17.6\n", "tools/a/lib.py": "x = 1\n"})
            new = commit_repo(Path(tmp) / "new", {"requirements.txt": "ruff==0.17.7\n"})
            with (
                mock.patch.object(cc.check_ruff, "find_ruff", find),
                mock.patch.object(cc, "commit_files", lambda *_: {}),
            ):
                m2.code(old, "HEAD")
                m2.code(old, "HEAD", ruff_root=new)
        self.assertEqual(asked, ["0.17.6", "0.17.7"])


if __name__ == "__main__":
    unittest.main()
