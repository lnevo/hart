"""The code card's test ratchet, tests_held.py run by check_habits.py (wiki/report-cards.md)."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit", "factory/agent", "factory/ci")
import check_habits  # noqa: E402
import report_cards_measure as rm  # noqa: E402
import tests_held as th  # noqa: E402

TEST_A = "import a\n\ndef test_one():\n    a.f()\n\ndef test_two():\n    a.f()\n"
TEST_ONE = "import a\n\ndef test_one():\n    a.f()\n"


class UntestedTests(unittest.TestCase):
    def test_a_changed_script_no_test_imports_fails_naming_it(self) -> None:
        got = th.untested({"tools/a.py": "x = 1\n", "tools/tests/test_b.py": "import b\n"}, ["tools/a.py"])
        self.assertEqual(len(got), 1)
        self.assertIn("tools/a.py: changed, and no test module imports or names a", got[0])

    def test_a_tested_script_passes(self) -> None:
        self.assertEqual(th.untested({"tools/a.py": "x = 1\n", "tools/tests/test_a.py": TEST_A}, ["tools/a.py"]), [])

    def test_a_new_script_needs_its_test_in_the_same_change(self) -> None:
        now = {"tools/n.py": "x = 1\n"}
        self.assertEqual(len(th.untested(now, ["tools/n.py"])), 1)
        now["tools/tests/test_n.py"] = "import n\n"
        self.assertEqual(th.untested(now, ["tools/n.py", "tools/tests/test_n.py"]), [])

    def test_a_test_file_or_a_deleted_script_is_not_held(self) -> None:
        self.assertEqual(
            th.untested({"tools/tests/test_x.py": "x = 1\n"}, ["tools/tests/test_x.py", "tools/gone.py"]), []
        )

    def test_a_script_named_by_path_counts_as_tested(self) -> None:
        test = 'load(ROOT / ".claude/hooks/check_after_edit.py")\n'
        now = {".claude/hooks/check_after_edit.py": "x = 1\n", "factory/audit/tests/test_h.py": test}
        self.assertEqual(th.untested(now, [".claude/hooks/check_after_edit.py"]), [])


class FewerTestsTests(unittest.TestCase):
    def test_worse_fails_with_both_counts(self) -> None:
        got = th.fewer_tests({"tests/test_a.py": TEST_ONE}, {"tests/test_a.py": TEST_A})
        self.assertEqual(len(got), 1)
        self.assertIn("test functions fell from 2 at the base to 1", got[0])

    def test_same_and_better_pass(self) -> None:
        self.assertEqual(th.fewer_tests({"tests/test_a.py": TEST_A}, {"tests/test_a.py": TEST_A}), [])
        self.assertEqual(th.fewer_tests({"tests/test_a.py": TEST_A}, {"tests/test_a.py": TEST_ONE}), [])

    def test_a_new_test_file_starts_at_zero(self) -> None:
        self.assertEqual(th.fewer_tests({"tests/test_a.py": TEST_ONE}, {}), [])

    def test_a_test_file_deleted_with_its_code_is_left_out(self) -> None:
        was = {"tools/a.py": "x = 1\n", "tools/tests/test_a.py": TEST_A}
        self.assertEqual(th.fewer_tests({}, was), [])
        self.assertEqual(len(th.fewer_tests({"tools/a.py": "x = 1\n"}, was)), 1)

    def test_the_count_is_the_report_cards(self) -> None:
        self.assertEqual(th.TEST_DEF, rm.TEST_DEF)


class ReviewRoundTests(unittest.TestCase):
    def test_a_module_reached_by_from_package_import_is_tested(self) -> None:
        test = "from hartlib.layout import level_masts\n"
        now = {"tools/hartlib/src/hartlib/layout/level_masts.py": "x = 1\n", "tools/tests/test_m.py": test}
        self.assertEqual(th.untested(now, ["tools/hartlib/src/hartlib/layout/level_masts.py"]), [])

    def test_a_package_init_is_tested_when_its_package_is_imported(self) -> None:
        now = {"tools/hartlib/src/hartlib/__init__.py": "", "tools/tests/test_m.py": "import hartlib.root\n"}
        self.assertEqual(th.untested(now, ["tools/hartlib/src/hartlib/__init__.py"]), [])
        self.assertEqual(len(th.untested({"pkg/__init__.py": ""}, ["pkg/__init__.py"])), 1)

    def test_a_pure_rename_of_an_untested_script_passes_and_an_edited_rename_does_not(self) -> None:
        was = {"tools/old.py": "x = 1\n"}
        self.assertEqual(
            th.problems({"tools/new.py": "x = 1\n"}, was, ["tools/new.py"], {"tools/new.py": "tools/old.py"}), []
        )
        got = th.problems({"tools/new.py": "x = 2\n"}, was, ["tools/new.py"], {"tools/new.py": "tools/old.py"})
        self.assertEqual(len(got), 1)

    def test_docstring_or_comment_only_change_is_excused(self) -> None:
        was = {"tools/a.py": '"""Old."""\nx = 1\n\n\ndef f():\n    """Old."""\n    return 1\n'}
        doc = {"tools/a.py": '"""New text."""\nx = 1\n\n\ndef f():\n    return 1\n'}
        note = {"tools/a.py": '"""Old."""\nx = 1  # note\n# more\n\n\ndef f():\n    """Old."""\n    return 1\n'}
        self.assertEqual(th.problems(doc, was, ["tools/a.py"]), [])
        self.assertEqual(th.problems(note, was, ["tools/a.py"]), [])

    def test_a_changed_non_docstring_string_is_flagged(self) -> None:
        was = {"tools/a.py": '"""Old."""\nx = "a"\n'}
        got = th.problems({"tools/a.py": '"""Old."""\nx = "b"\n'}, was, ["tools/a.py"])
        self.assertEqual(len(got), 1)

    def test_a_renamed_and_docstring_edited_script_is_excused(self) -> None:
        was = {"tools/old.py": '"""See tools/old.py."""\nx = 1\n'}
        now = {"tools/new.py": '"""See tools/new.py."""\nx = 1\n'}
        self.assertEqual(th.problems(now, was, ["tools/new.py"], {"tools/new.py": "tools/old.py"}), [])

    def test_a_syntax_error_on_either_side_is_flagged(self) -> None:
        good = {"tools/a.py": "x = 1\n"}
        bad = {"tools/a.py": "x = (\n"}
        self.assertEqual(len(th.problems(bad, good, ["tools/a.py"])), 1)
        self.assertEqual(len(th.problems(good, bad, ["tools/a.py"])), 1)

    def test_a_renamed_script_does_not_excuse_its_deleted_test(self) -> None:
        was = {"tools/a.py": "x = 1\n", "tools/tests/test_a.py": TEST_A}
        now = {"tools/b.py": "x = 1\n"}
        self.assertEqual(len(th.fewer_tests(now, was, ["tools/a.py"])), 1)

    def test_a_test_of_a_deleted_and_a_kept_script_is_not_excused(self) -> None:
        was = {"tools/a.py": "", "tools/c.py": "", "tools/tests/test_ac.py": "import a\nimport c\n" + TEST_ONE}
        self.assertEqual(len(th.fewer_tests({"tools/c.py": ""}, was)), 1)
        self.assertEqual(th.fewer_tests({}, was), [])

    def test_only_the_excused_files_tests_leave_the_base_count(self) -> None:
        was = {"tools/a.py": "", "tools/tests/test_a.py": TEST_A, "tools/tests/test_b.py": TEST_A}
        got = th.fewer_tests({"tools/tests/test_b.py": TEST_ONE}, was)
        self.assertIn("fell from 2 at the base to 1", got[0])


class DeletedWithTheFileItNames(unittest.TestCase):
    TEST = "factory/audit/tests/test_page.py"
    BOOT = 'SRC = "tools/hartlib/src"\nimport hartlib.root\n\nAPP = hartlib.root.REPO_ROOT / {lit}\n\n'
    WAS = {"tools/hartlib/src/hartlib/root.py": "", "tools/hartlib/src/hartlib/__init__.py": ""}
    PRESENT = frozenset({"tools/hartlib/src/hartlib/root.py", "www/other.php", "www/page/style.css"})

    def held(self, text: str, gone: set[str], present: frozenset[str] = PRESENT) -> list[str]:
        was = {**self.WAS, self.TEST: text + TEST_A}
        now = dict(self.WAS)
        return th.fewer_tests(now, was, files=lambda: (gone | {self.TEST}, present))

    def test_a_test_naming_only_a_deleted_php_page_is_excused(self) -> None:
        self.assertEqual(self.held(self.BOOT.format(lit='"www/login/device.php"'), {"www/login/device.php"}), [])

    def test_a_test_naming_only_a_deleted_shell_script_is_excused(self) -> None:
        self.assertEqual(self.held(self.BOOT.format(lit="'tools/run.sh'"), {"tools/run.sh"}), [])

    def test_a_test_naming_a_deleted_folder_is_excused_and_a_kept_one_is_not(self) -> None:
        self.assertEqual(self.held(self.BOOT.format(lit='"www/login"'), {"www/login/device.php"}), [])
        self.assertEqual(len(self.held(self.BOOT.format(lit='"www/page/"'), {"www/page/page.php"})), 1)

    def test_a_named_file_that_still_exists_is_not_excused(self) -> None:
        self.assertEqual(len(self.held(self.BOOT.format(lit='"www/other.php"'), set())), 1)

    def test_naming_a_deleted_file_and_an_existing_one_is_not_excused(self) -> None:
        text = self.BOOT.format(lit='"www/login/device.php"') + 'OTHER = "www/other.php"\n'
        self.assertEqual(len(self.held(text, {"www/login/device.php"})), 1)

    def test_a_deleted_fixture_or_python_file_is_not_the_subject(self) -> None:
        self.assertEqual(
            len(self.held(self.BOOT.format(lit='"tools/tests/data/x.json"'), {"tools/tests/data/x.json"})), 1
        )
        self.assertEqual(len(self.held(self.BOOT.format(lit='"tools/gone"'), {"tools/gone/run.py"})), 1)

    def test_a_kept_imported_script_is_still_the_subject(self) -> None:
        was = {**self.WAS, "tools/kept.py": "", self.TEST: "import kept\n" + self.BOOT.format(lit='"a/p.php"') + TEST_A}
        now = {**self.WAS, "tools/kept.py": ""}
        self.assertEqual(len(th.fewer_tests(now, was, files=lambda: ({"a/p.php", self.TEST}, self.PRESENT))), 1)

    def test_a_path_built_from_pieces_or_an_f_string_names_nothing(self) -> None:
        self.assertEqual(
            len(self.held(self.BOOT.format(lit='"www" / "login" / "device.php"'), {"www/login/device.php"})), 1
        )
        self.assertEqual(
            len(self.held(self.BOOT.format(lit='f"{ROOT}/www/login/device.php"'), {"www/login/device.php"})), 1
        )

    def test_a_kept_file_reached_by_pieces_or_an_f_string_still_blocks(self) -> None:
        gone, present = {"www/login/device.php"}, self.PRESENT | {"tools/run.sh"}
        deleted = self.BOOT.format(lit='"www/login/device.php"')
        for kept in (
            'RUN = ROOT / "tools" / "run.sh"\n',
            'RUN = f"{ROOT}/tools/run.sh"\n',
            "# runs run.sh\nX = 'run.sh'\n",
        ):
            with self.subTest(kept=kept):
                self.assertEqual(len(self.held(deleted + kept, gone, present)), 1)

    def test_a_bare_word_does_not_name_a_deleted_top_folder(self) -> None:
        self.assertEqual(len(self.held(self.BOOT.format(lit='"login"'), {"login/x.html"})), 1)

    def test_a_kept_module_sharing_a_hartlib_stem_is_still_the_subject(self) -> None:
        text = "import files\n" + self.BOOT.format(lit='"a/p.php"') + TEST_A
        was = {**self.WAS, "tools/hartlib/src/hartlib/core/files.py": "", "tools/other/files.py": "", self.TEST: text}
        now = {k: v for k, v in was.items() if k != self.TEST}
        self.assertEqual(len(th.fewer_tests(now, was, files=lambda: ({"a/p.php", self.TEST}, self.PRESENT))), 1)
        del now["tools/other/files.py"], was["tools/other/files.py"]
        self.assertEqual(th.fewer_tests(now, was, files=lambda: ({"a/p.php", self.TEST}, self.PRESENT)), [])

    def test_without_the_file_lists_the_count_rule_holds(self) -> None:
        was = {**self.WAS, self.TEST: self.BOOT.format(lit='"www/login/device.php"') + TEST_A}
        self.assertEqual(len(th.fewer_tests(dict(self.WAS), was)), 1)

    def test_the_import_rule_does_not_read_the_file_lists(self) -> None:
        def lists() -> th.Files:
            raise AssertionError("file lists read for a test excused by what it imports")

        was = {"tools/a.py": "x = 1\n", "tools/tests/test_a.py": TEST_A}
        self.assertEqual(th.fewer_tests({}, was, files=lists), [])
        self.assertEqual(len(th.fewer_tests({"tools/a.py": "x = 1\n"}, was)), 1)

    def test_git_that_cannot_answer_excuses_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(th.named_files(Path(tmp), "b" * 40), (frozenset(), frozenset()))


class FewerTestsPassOnlyWhenCoverageHolds(unittest.TestCase):
    WAS = {"tools/tests/test_a.py": TEST_A}
    NOW = {"tools/tests/test_a.py": TEST_ONE}

    def test_a_trim_with_equal_coverage_passes(self) -> None:
        self.assertEqual(th.fewer_tests(self.NOW, self.WAS, coverage=lambda: ("held", ["line coverage held"])), [])

    def test_a_trim_that_loses_a_line_fails_naming_the_domain(self) -> None:
        lost = "core: line coverage fell from 50.00% (2/4) to 25.00% (1/4)"
        got = th.fewer_tests(self.NOW, self.WAS, coverage=lambda: ("fell", [lost]))
        self.assertEqual(len(got), 1)
        self.assertIn("fell from 2 at the base to 1", got[0])
        self.assertIn(lost, got[0])

    def test_no_coverage_holds_the_count_rule_and_says_why(self) -> None:
        got = th.fewer_tests(self.NOW, self.WAS, coverage=lambda: ("unknown", ["no coverage record /x"]))
        self.assertEqual(len(got), 1)
        self.assertIn("fell from 2 at the base to 1", got[0])
        self.assertIn("coverage not compared, so the count rule holds: no coverage record /x", got[0])
        self.assertIn("count rule holds", th.fewer_tests(self.NOW, self.WAS)[0])

    def test_coverage_is_not_asked_when_the_count_does_not_fall(self) -> None:
        def asked() -> tuple[str, list[str]]:
            raise AssertionError("coverage computed for a change that keeps the count")

        self.assertEqual(th.fewer_tests(self.WAS, self.WAS, coverage=asked), [])
        self.assertEqual(th.problems(self.WAS, self.WAS, [], probes=th.Probes(coverage=asked)), [])

    def test_check_habits_passes_the_records_verdict(self) -> None:
        import trim_coverage

        with (
            mock.patch.object(check_habits.ratchet_base, "resolve", return_value="b" * 40),
            mock.patch.object(check_habits.ratchet_base, "sources", return_value={}),
            mock.patch.object(check_habits, "head_texts", return_value=self.NOW),
            mock.patch.object(check_habits, "base_texts", return_value=(self.WAS, ["tools/tests/test_a.py"])),
            mock.patch.object(check_habits, "comment_rises", return_value=[]),
            mock.patch.object(trim_coverage, "held", return_value=trim_coverage.Verdict("held", [])) as held,
        ):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(check_habits.main([]), 0)
        self.assertEqual(held.call_args.args[1:], ("b" * 40,))


class HabitsMainTests(unittest.TestCase):
    def test_check_habits_fails_on_an_untested_change(self) -> None:
        now = {"tools/a.py": "x = 1\n"}
        with (
            mock.patch.object(check_habits.ratchet_base, "resolve", return_value="b" * 40),
            mock.patch.object(check_habits.ratchet_base, "sources", return_value={}),
            mock.patch.object(check_habits, "head_texts", return_value=now),
            mock.patch.object(check_habits, "base_texts", return_value=({}, ["tools/a.py"])),
            mock.patch.object(check_habits, "comment_rises", return_value=[]),
        ):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(check_habits.main([]), 1)
        self.assertIn("FAIL tools/a.py: changed, and no test module", out.getvalue())


if __name__ == "__main__":
    unittest.main()
