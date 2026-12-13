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

import shell_loops  # noqa: E402

GUARD = load(ROOT / ".claude/hooks/subagent_guard.py", "hart_subagent_guard_loops")

FALSE_BLOCKS_FROM_THE_LOG = (
    "for t in test_progress_prune test_progress_stop; do python3 factory/audit/tests/$t.py 2>&1 | tail -4; done",
    'for f in tools/a.py tools/b.py; do echo "=== $f"; gh api "repos/o/r/contents/$f?ref=e95af22b" | cat -n; done',
    'H=b1d1ba88; for f in a.csv b.py; do gh api "repos/o/r/contents/$f?ref=$H" -H "Accept: x"; done',
    "for f in tools/status/work.py tools/agent/lanes.py; do make whois FILE=$f 2>&1 | tail -8; done",
    "for j in gallery_view archive_view; do node www/scripts/tests/${j}_test.js 2>&1 | tail -3; done",
    "for j in 145513890761 145513890899; do gh api repos/o/r/actions/jobs/$j/logs > $j.txt; done",
    "export CHECK_BASE=98a81d863; for s in check_mypy check_habits; do python3 factory/audit/$s.py | tail -1; done",
    "for f in a b\ndo\n  python3 t/$f.py\ndone",
    "for a in x y; do for b in p q; do python3 d/$a/$b.py; done; done",
    "for f in a; do python3 x/$f.py; done; for f in b; do python3 y/$f.py; done",
    "if true; then for f in a b; do python3 x/$f.py; done; fi",
    "cd /tmp && { for f in a b; do python3 x/$f.py; done; }",
    "ruff check tools/mqtt-mimic/qa 2>&1 | tail -4; for c in check_a check_b; do python3 factory/audit/$c.py; done",
    'for f in a b; do echo "$f: $(python3 tools/x/$f.py 2>&1 | tail -1)"; done',
    "for v in a b; do python3 jmri/build/schematic/$v.py; done",
)

STILL_BLOCKED = (
    ("for t in push; do git $t; done", "git-write"),
    ("for t in status push; do git $t origin x; done", "git-write"),
    ("for s in deploy-site; do make $s; done", "make-target"),
    ("for f in a; do git -C x $f; done; for f in push; do git $f; done", "git-write"),
    ("for f in *.py; do python3 $f; done", "expansion-program"),
    ("for f in $(ls); do python3 $f; done", "expansion-program"),
    ("for f in a; do :; done; python3 x/$f.py", "expansion-program"),
    ("python3 x/$f.py; for f in a; do :; done", "expansion-program"),
    ("for f in a; do :; done | python3 x/$f.py", "expansion-program"),
    ("for f in a; do f=b; python3 x/$f.py; done", "expansion-program"),
    ("for f in a; do read f; python3 x/$f.py; done", "expansion-program"),
    ("for f in a; do python3 x/${f:=b}.py; done", "expansion-program"),
    ("for f in a; do printf -vf x; python3 x/$f.py; done", "expansion-program"),
    ("for f in a b; do for f in c; do :; done; python3 x/$f.py; done", "expansion-program"),
    ("for f in a; do for f in $(ls); do git $f; done; done", "expansion-subcommand"),
    ("for f in a b; do for f in *.py; do :; done; python3 x/$f.py; done", "expansion-program"),
    ("for f in a; do for f in 'x y'; do git $f; done; done", "expansion-subcommand"),
    ("for f in a; do select f in b; do python3 $f.py; done; done", "expansion-program"),
    ('for t in push; do bash -c "git $t"; done', "expansion-subcommand"),
    ("source ./e.sh; for t in a; do python3 $t.py; done", "expansion-program"),
    ("for f in a; do eval x; python3 $f.py; done", "expansion-program"),
    ("for f in 'a b'; do python3 $f.py; done", "expansion-program"),
    ("for f in {a,b}; do python3 $f.py; done", "expansion-program"),
    ("for PATH in a; do python3 $PATH.py; done", "expansion-program"),
    ("select f in a b; do python3 $f.py; done", "expansion-program"),
    ("for f; do python3 $f.py; done", "expansion-program"),
    ("for f in a; do python3 $f:h/x.py; done", "expansion-program"),
    ("for c in a; do printf -vc x; python3 x/$c.py; done", "expansion-program"),
    ("for c in a; do read -r -- c; python3 x/$c.py; done", "expansion-program"),
)


class LoopsOverPlainWords(unittest.TestCase):
    def test_lines_that_ran_anyway_now_pass(self) -> None:
        for command in FALSE_BLOCKS_FROM_THE_LOG:
            with self.subTest(command=command):
                self.assertEqual(GUARD.problem(command), "")

    def test_each_word_is_checked_and_other_values_still_block(self) -> None:
        for command, rule in STILL_BLOCKED:
            with self.subTest(command=command):
                self.assertTrue(GUARD.problem(command).startswith(f"[{rule}]"), GUARD.problem(command))

    def test_too_many_combinations_stay_unresolved(self) -> None:
        nine = " ".join(f"w{n}" for n in range(9))
        command = f"for a in {nine}; do for b in {nine}; do python3 d/$a/$b.py; done; done"
        self.assertTrue(GUARD.problem(command).startswith("[expansion-program]"))
        self.assertLess(shell_loops.MAX_CHOICES, 81)

    def test_a_dash_inside_a_word_is_no_option(self) -> None:
        self.assertEqual(shell_loops.mentioned("c", "ls tools/mqtt-mimic/qa x-c"), 0)
        self.assertEqual(shell_loops.mentioned("c", "printf -vc x; read -r c; c=1; ${c:=2}; --c"), 4)

    def test_body_values_follow_do_and_done(self) -> None:
        parts = [["for", "f", "in", "a", "b"], ["do", "x", "$f"], ["done"], ["y", "$f"]]
        self.assertEqual(shell_loops.body_values(parts), [{}, {"f": ("a", "b")}, {}, {}])
        self.assertEqual(shell_loops.body_values([["for", "f", "in", "*.py"], ["do", "x"], ["done"]]), [{}, {}, {}])
        shadowed = [["for", "f", "in", "a"], ["do", "for", "f", "in", "$(ls)"], ["do", "x", "$f"], ["done"], ["y"]]
        self.assertEqual(shell_loops.body_values(shadowed), [{}, {}, {}, {}, {}])


if __name__ == "__main__":
    unittest.main()
