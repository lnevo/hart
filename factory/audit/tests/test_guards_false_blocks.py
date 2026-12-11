"""False blocks from the log after the loop fix, and forms that still block: wiki/projects/pipeline-clarity.md AX-3."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", ".claude/hooks")

from guards_case import ROOT, load  # noqa: E402

import shell_parse  # noqa: E402

GUARD = load(ROOT / ".claude/hooks/subagent_guard.py", "hart_subagent_guard_false_blocks")

FALSE_BLOCKS_FROM_THE_LOG = (
    'H=$(gh pr view 1796 --json headRefOid -q .headRefOid) && gh api "repos/o/r/contents/a.py?ref=$H"'
    ' -H "Accept: application/vnd.github.raw" | cat -n',
    'sha=$(gh pr view 1814 --json headRefOid -q .headRefOid) && gh api "repos/{owner}/{repo}/contents/a.js?ref=$sha"'
    " | sed -n '185,195p'",
    'gh api "repos/o/r/contents/a.py?ref=$(gh pr view 1 --json headRefOid -q .headRefOid)"',
    'gh api --paginate "repos/o/r/pulls?per_page=100&head=o:$B" --jq ".[].number"',
    'gh -R o/r api "repos/o/r/contents/a.py?ref=$H"',
    'gh -R api api "x?ref=$H"',
)

STILL_BLOCKED = (
    ("gh api repos/o/r/contents/a.py?ref=$H", "expansion-subcommand"),
    ('gh api "repos/o/r/$X?ref=1"', "expansion-subcommand"),
    ('gh api "$X?ref=1"', "expansion-subcommand"),
    ('gh api "repos/o/r/contents/a?ref=$H" $F', "expansion-subcommand"),
    ('gh api "repos/o/r/contents/a?ref=$H" -H "$F"', "expansion-subcommand"),
    ('gh api "repos/o/r/contents/a?ref=`cat f`"', "expansion-subcommand"),
    ('gh -R "$X" api "repos/o/r/contents/a?ref=$H"', "expansion-subcommand"),
    ('gh -R api "x?ref=$H" api', "expansion-subcommand"),
    ('make test TESTS="$(cat f)"', "make-split"),
    ("make test TESTS=\"$(ls factory/audit/tests/test_guards*.py | tr '\\n' ' ')\"", "make-split"),
    ("gh api \"repos/o/r/contents/a?ref=\"$'\\x41'", "expansion-subcommand"),
    ('gh api "repos/o/r/pulls/1/merge?x=$H" -X PUT', "gh-write"),
    ('gh api "repos/o/r/issues?x=$H" -f title=t', "gh-write"),
    ("gh api \"graphql?x=$H\" -f query='mutation{x}'", "gh-write"),
    ('gh api "repos/o/r/contents/a?ref=$(git pu""sh)"', "git-write"),
    ('make test TESTS="$(git pu""sh)"', "git-write"),
    ("make test TESTS=$(ls)", "make-split"),
    ("make test TESTS=`ls`", "make-split"),
    ('make "$(echo deploy)"', "make-split"),
    ('make ready FILES="$(cat f)"', "make-split"),
    ('"$(which ruff)" check a.py', "expansion-program"),
    ('git "$(echo status)"', "expansion-subcommand"),
)


class FalseBlocksRoundTwo(unittest.TestCase):
    def test_lines_that_ran_anyway_now_pass(self) -> None:
        for command in FALSE_BLOCKS_FROM_THE_LOG:
            with self.subTest(command=command):
                self.assertEqual(GUARD.problem(command), "")

    def test_other_forms_still_block(self) -> None:
        for command, rule in STILL_BLOCKED:
            command = command.replace('pu""sh', "pu" + "sh")
            with self.subTest(command=command):
                self.assertTrue(GUARD.problem(command).startswith(f"[{rule}]"), GUARD.problem(command))

    def test_a_quoted_substitution_is_marked_as_one_word(self) -> None:
        quoted = shell_parse.simple_commands('make TESTS="$(ls)"', marked=True)[-1]
        bare = shell_parse.simple_commands("make TESTS=$(ls)", marked=True)[-1]
        self.assertEqual(quoted.words[1], f"TESTS={shell_parse.QUOTED_DOLLAR}(ls)")
        self.assertEqual(bare.words[1], "TESTS=$(ls)")
        self.assertEqual(shell_parse.simple_commands('make TESTS="$(ls)"')[-1].words[1], "TESTS=$(ls)")
        self.assertEqual([c.words[0] for c in shell_parse.simple_commands('x "$(ls)"')], ["ls", "x"])


class InterpreterCodeNamesTheMatch(unittest.TestCase):
    def test_the_block_names_the_word_and_its_line(self) -> None:
        script = "python3 - <<'EOF'\np = 'a.py'\ns = open(p).read()\ns = s.replace('x', 'import subprocess')\nEOF"
        why = GUARD.problem(script)
        self.assertTrue(why.startswith("[interpreter-code]"), why)
        self.assertIn("It matched 'subprocess' on line 3 of the code.", why)
        why = GUARD.problem("python3 -c \"import os; os.system('ls')\"")
        self.assertIn("It matched 'os.system' on line 1 of the code.", why)

    def test_a_match_across_lines_shows_on_one(self) -> None:
        why = GUARD.problem("python3 - <<'EOF'\nprint('git\n  pu' 'sh')\nEOF".replace("' 'sh", "sh"))
        self.assertIn("It matched 'git pu" + "sh' on line 1 of the code.", why)

    def test_plain_code_still_passes(self) -> None:
        self.assertEqual(GUARD.problem("python3 - <<'EOF'\nprint(open('a.py').read())\nEOF"), "")


if __name__ == "__main__":
    unittest.main()
