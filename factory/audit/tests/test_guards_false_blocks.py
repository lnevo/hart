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


SET_MID_LINE = (
    "cd /tmp/le-7; mkdir -p r; P=/v/bin/python; $P -I rend.py a.pdf 40 r/p40.png 110; $P -I rend.py b.pdf 42 x 110",
    "ls www/crew | head -3; S=/tmp/s/shoot.sh; $S library library/index.html 1300; $S plants plants/index.html 1300",
    "make inflight 2>&1 | tail -15; V=/tmp/s/venv/bin/vulture; $V docs/ap --min-confidence 60",
    'C="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"; ls; "$C" --headless=new --screenshot=a.png',
    "sed -n 1,9p a.md && S=/tmp/s && git show HEAD:a.html > $S/b.html && python3 $S/fk.py $S/b.html",
    "sed -n 1,9p a.md; S=/tmp/s; mkdir -p $S/cv; python3 $S/fk.py $S/cv/b.html; ls $S",
    "git status; H=0123456789abcdef0123456789abcdef01234567; gh api"
    ' "repos/o/r/contents/.github/workflows/nightly.yml?ref=$H" -H "Accept: application/vnd.github.raw"',
    'git status; P=factory/ci/x.py; gh api "repos/o/r/contents/$P?ref=abc" -H "Accept: application/vnd.github.raw"',
    'true; R=/bin/echo; $R git pu""sh',
    "P=/v/python; ls; if true; then $P a.py; fi",
    "ls\nP=/v/python\n$P a",
    "ls; P=/v/python; (cd /tmp; $P a)",
    "ls; P=/v/python; (true); $P a",
)

SET_MID_LINE_BLOCKED = (
    ("ls; X=/tmp/run; $Y a", "expansion-program"),
    ("ls; $P a.py; P=/v/python", "expansion-program"),
    ("ls; P=$(which python3); $P a.py", "expansion-program"),
    ("ls; P=*.sh; $P a", "expansion-program"),
    ("ls; read P; $P a", "expansion-program"),
    ("ls; P=/v/python; P=/v/other; $P a", "expansion-program"),
    ("ls; P=/v/python; read P; $P a", "expansion-program"),
    ("ls; P=/v/python; f() { P=x; }; $P a", "expansion-program"),
    ("ls && P=/v/python; $P a", "expansion-program"),
    ("ls && P=/v/python && true; $P a", "expansion-program"),
    ("ls || P=/v/python; $P a", "expansion-program"),
    ("ls | P=/v/python; $P a", "expansion-program"),
    ("ls; P=/v/python | cat; $P a", "expansion-program"),
    ("ls; P=/v/python & $P a", "expansion-program"),
    ("ls; (P=/v/python); $P a", "expansion-program"),
    ("ls; (true); P=/v/python; $P a", "expansion-program"),
    ("if true; then P=/v/python; fi; $P a", "expansion-program"),
    ("ls; for x in a; do true; done; P=/v/python; $P a", "expansion-program"),
    ("ls; P=/v/python | (cat); $P a", "expansion-program"),
    ("ls; P=/v/python & (true); $P a", "expansion-program"),
    ("ls; P=/v/python || (true); $P a", "expansion-program"),
    ('ls; P"=/v/python"; $P a', "expansion-program"),
    ("ls; 'P'=/v/python; $P a", "expansion-program"),
    ("ls; P=/v/python; eval x; $P a", "expansion-program"),
    ("ls; P=/v/python; bash -c '$P a'", "expansion-program"),
    ("ls; P=/v/python $P a", "expansion-program"),
    ('ls; G=pu""sh; git $G', "git-write"),
    ('ls; S=pr; gh $S mer""ge 1', "gh-write"),
    ("ls; M=PUT; gh api repos/o/r/pulls/1/merge -X $M", "gh-write"),
    ("ls; F=title=t; gh api repos/o/r/issues -f $F", "gh-write"),
    ('ls; H=abc; gh api "repos/o/r/contents/a?ref=$H" -H "Accept: x" > $(basename a)', "expansion-subcommand"),
    ('ls; H=$(git rev-parse HEAD); gh api "repos/o/r/contents/$H/a?ref=b"', "expansion-subcommand"),
)


class SetMidLine(unittest.TestCase):
    def test_lines_that_set_a_literal_mid_line_pass(self) -> None:
        for command in SET_MID_LINE:
            command = command.replace('pu""sh', "pu" + "sh")
            with self.subTest(command=command):
                self.assertEqual(GUARD.problem(command), "")

    def test_a_value_that_may_not_hold_still_blocks(self) -> None:
        for command, rule in SET_MID_LINE_BLOCKED:
            command = command.replace('pu""sh', "pu" + "sh").replace('mer""ge', "mer" + "ge")
            with self.subTest(command=command):
                self.assertTrue(GUARD.problem(command).startswith(f"[{rule}]"), GUARD.problem(command))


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
