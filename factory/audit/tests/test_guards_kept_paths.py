from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from guards_case import ROOT, load  # noqa: E402

HOOKS = ROOT / ".claude/hooks"
hartlib.root.use(".claude/hooks")
import inflight_warn  # noqa: E402
import shell_parse  # noqa: E402
import subagent_git  # noqa: E402
import subagent_interp  # noqa: E402
import yardmaster  # noqa: E402

MAIN_GUARD = load(HOOKS / "main_guard.py", "hart_main_guard_kept_paths_test")
EDIT_GUARD = load(HOOKS / "edit_guard.py", "hart_edit_guard_kept_paths_test")
SUBAGENT_GUARD = load(HOOKS / "subagent_guard.py", "hart_subagent_guard_kept_paths_test")


class ParserPathsTheKeptGuardsRead(unittest.TestCase):
    def test_a_loop_value_is_spelled_into_a_mimic_start(self) -> None:
        self.assertTrue(yardmaster.mimic_start("for m in lcos_mqtt_mimic.py; do python3 $m; done"))

    def test_a_loop_name_the_shell_sets_is_not_spelled(self) -> None:
        self.assertFalse(yardmaster.mimic_start("for BASH_X in mimic; do echo $BASH_X; done"))

    def test_a_redirect_with_no_words_is_skipped(self) -> None:
        self.assertFalse(yardmaster.mimic_start("> /tmp/mimic.log"))

    def test_a_wrapper_double_dash_ends_its_options(self) -> None:
        self.assertTrue(SUBAGENT_GUARD.problem("sudo -- gh pr merge 5", str(ROOT)).startswith("[gh-write]"))

    def test_xargs_shell_c_with_no_text_reads_its_input(self) -> None:
        found = shell_parse.simple_commands("echo x | xargs bash -c")
        self.assertTrue(any(c.input_unseen for c in found))

    def test_a_backtick_inside_double_quotes_is_read(self) -> None:
        self.assertTrue(SUBAGENT_GUARD.problem('echo "`gh pr merge 5`"', str(ROOT)).startswith("[gh-write]"))

    def test_a_redirect_inside_quotes_stays(self) -> None:
        self.assertIn("'a 2>&1 b'", SUBAGENT_GUARD.strip_harmless_redirects("echo 'a 2>&1 b' x"))


class GhApiFields(unittest.TestCase):
    def test_a_graphql_query_reads_and_a_field_on_a_rest_endpoint_writes(self) -> None:
        self.assertFalse(subagent_git.gh_api_writes(["graphql", "-f", "query=query{viewer{login}}"]))
        self.assertTrue(subagent_git.gh_api_writes(["graphql", "-f", "query=mutation{x}"]))
        self.assertTrue(subagent_git.gh_api_writes(["repos/o/r/issues", "-f", "title=x"]))
        self.assertFalse(subagent_git.gh_api_writes(["user"]))
        self.assertTrue(subagent_git.gh_api_writes(["-X", "POST", "user"]))


class InterpreterOptions(unittest.TestCase):
    def test_a_value_letter_inside_a_cluster_ends_the_cluster(self) -> None:
        self.assertEqual(("", 0), subagent_interp.cluster("-Wd", "python"))

    def test_options_with_no_script_give_none(self) -> None:
        self.assertIsNone(subagent_interp.script_index("python3", ["-u"]))


class EditAndPublishPaths(unittest.TestCase):
    def test_a_path_with_no_repo_above_has_no_top(self) -> None:
        self.assertIsNone(EDIT_GUARD.lexical_top("/no-such-folder-x/a.py"))

    def test_the_inflight_warning_needs_a_repo(self) -> None:
        self.assertIsNone(inflight_warn.warning({}, "/no-such-folder-x/a.py", None))

    def test_a_body_read_from_stdin_is_checked_in_the_line_not_as_a_file(self) -> None:
        with tempfile.TemporaryDirectory() as cwd:
            self.assertIsNone(MAIN_GUARD.private_name_problem("git commit -F -", "git commit -F -", cwd))


if __name__ == "__main__":
    unittest.main()
