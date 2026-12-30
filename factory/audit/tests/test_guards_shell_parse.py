"""shell_parse.py, which .claude/hooks/main_guard.py and .claude/hooks/subagent_guard.py read commands through,
finds every command a line runs. Command text is data here, never run; host names are fake."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, run  # noqa: E402

hartlib.root.use(".claude/hooks")
import shell_parse  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"


def programs(text: str) -> list[tuple[str, ...]]:
    return [c.words for c in shell_parse.simple_commands(text) if c.words]


class SimpleCommands(unittest.TestCase):
    def test_separators_and_groups_split(self) -> None:
        self.assertEqual(
            programs("a 1; b && c || d | e & f\ng"), [("a", "1"), ("b",), ("c",), ("d",), ("e",), ("f",), ("g",)]
        )
        self.assertEqual(programs("(a; b) && { c; }"), [("a",), ("b",), ("c",)])
        self.assertEqual(programs("ls 2>&1 | head"), [("ls", "2>&1"), ("head",)])

    def test_scope_names_the_group_a_command_runs_in(self) -> None:
        def kinds(text: str) -> list[tuple[str, str]]:
            return [(c.words[0], "/".join(s[0] for s in c.scope)) for c in shell_parse.simple_commands(text)]

        self.assertEqual(kinds("(cd a && b); c"), [("cd", "("), ("b", "("), ("c", "")])
        self.assertEqual(kinds("(a; (b)); c"), [("a", "("), ("b", "(/("), ("c", "")])
        self.assertEqual(kinds("bash -c 'cd a'; eval b"), [("cd", "-"), ("b", "-")])
        self.assertEqual(kinds("(x $(a))"), [("a", "(/$"), ("x", "(")])
        # why: a substitution runs after the cd before it; the guard reads them in that order.
        self.assertEqual(kinds("cd a && echo $(b); c"), [("cd", ""), ("b", "$"), ("echo", ""), ("c", "")])
        both = shell_parse.simple_commands("(a); (b)")
        self.assertNotEqual(both[0].scope, both[1].scope)

    def test_quotes_keep_words_whole(self) -> None:
        self.assertEqual(programs("echo 'a; b' \"c | d\" e\\ f"), [("echo", "a; b", "c | d", "e f")])
        self.assertEqual(programs("echo a#; b"), [("echo", "a#"), ("b",)])  # '#' never hides text

    def test_substitutions_nested_and_in_double_quotes(self) -> None:
        self.assertIn(("x", "1"), programs("echo $(echo $(x 1))"))
        self.assertIn(("x", "1"), programs('echo "$(echo "$(x 1)")"'))
        self.assertIn(("x", "1"), programs("echo `echo \\`x 1\\``"))
        self.assertIn(("x", "1"), programs("diff <(x 1) b"))
        self.assertNotIn(("x", "1"), programs("echo '$(x 1)'"))  # single quotes do not expand

    def test_marks_say_where_a_dollar_came_from(self) -> None:
        line = "echo '$a' \\$b \"$c \\$d\" $e '`f`'"
        lit, quoted, tick = shell_parse.LITERAL_DOLLAR, shell_parse.QUOTED_DOLLAR, shell_parse.LITERAL_TICK
        self.assertEqual(
            shell_parse.simple_commands(line, marked=True)[0].words,
            ("echo", lit + "a", lit + "b", f"{quoted}c {lit}d", "$e", f"{tick}f{tick}"),
        )
        self.assertEqual(programs(line), [("echo", "$a", "$b", "$c $d", "$e", "`f`")])  # unmarked by default
        self.assertEqual(
            shell_parse.simple_commands("echo $'a'", marked=True)[0].words, ("echo", shell_parse.ANSI_C + "a")
        )
        # a shell's -c text is read again, so its own quotes count, not the outer ones
        self.assertEqual(shell_parse.simple_commands("bash -c 'git $F'", marked=True)[0].words, ("git", "$F"))

    def test_wrappers_and_keywords_are_removed(self) -> None:
        for line in (
            "env -u A B=1 x 1",
            "nohup x 1",
            "time -p x 1",
            "timeout -k 5 -s KILL 10 x 1",
            "sudo -u pi -g g x 1",
            "nice -n 5 x 1",
            "exec -a n x 1",
            "command x 1",
            "builtin x 1",
            "stdbuf -o L x 1",
            "caffeinate -t 5 x 1",
            "uv run --with a x 1",
            "uv --cache-dir a run -q --color never --python-preference only-system x 1",
            "if x 1; then :; fi",
            "while x 1; do :; done",
            "until x 1; do :; done",
            "! x 1",
            "{ x 1; }",
            "eval 'x 1'",
            "watch -n 2 'x 1'",
            "bash -c 'x 1'",
            "sh -ec 'x 1'",
            "zsh -o err -c 'x 1'",
            "bash s.sh",
            "for h in a; do x 1; done",
            "xargs -I {} -P 2 x 1",
            "find . -exec x 1 \\;",
        ):
            with self.subTest(line=line):
                found = programs(line)
                want = ("s.sh",) if line == "bash s.sh" else ("x", "1")
                self.assertIn(want, found)

    def test_a_program_word_with_a_substitution_or_spaces_stays_a_program(self) -> None:
        cmds = shell_parse.simple_commands("$(git rev-parse --show-toplevel)/factory/check.sh -q")
        self.assertEqual(
            [c.words for c in cmds],
            [("git", "rev-parse", "--show-toplevel"), ("$(git rev-parse --show-toplevel)/factory/check.sh", "-q")],
        )
        self.assertEqual(programs('"/Applications/My App/x" 1'), [("/Applications/My App/x", "1")])
        self.assertEqual(programs("'x 1' 2"), [("x 1", "2")])

    def test_leading_redirections_are_dropped(self) -> None:
        for line in (
            "2>/dev/null x 1",
            "2>&1 x 1",
            ">f x 1",
            "> f x 1",
            "<f x 1",
            "< f x 1",
            "&>f x 1",
            "2>>log A=1 x 1",
            "env 2>/dev/null x 1",
        ):
            with self.subTest(line=line):
                self.assertEqual(programs(line), [("x", "1")])

    def test_more_launchers_are_removed(self) -> None:
        for line in (
            "setsid -f x 1",
            "ionice -c 3 -n 7 x 1",
            "flock -w 5 /tmp/lock x 1",
            "flock -c 'x 1' /tmp/l",
            "doas -u root x 1",
            "chronic x 1",
            "unbuffer -p x 1",
            "stdbuf -oL x 1",
            "caffeinate -i x 1",
        ):
            with self.subTest(line=line):
                self.assertIn(("x", "1"), programs(line))
        self.assertEqual(programs("flock 9"), [])  # a lock on a descriptor runs nothing

    def test_assignments_and_input_words_are_marked(self) -> None:
        last = shell_parse.simple_commands("A=1 B='2 3' bash -c 'x'")[-1]
        self.assertEqual((last.words, dict(last.assigned)), (("x",), {"A": "1", "B": "2 3"}))
        only = shell_parse.simple_commands("HOSTS=--pi")[0]
        self.assertEqual((only.words, dict(only.assigned)), ((), {"HOSTS": "--pi"}))
        self.assertTrue(shell_parse.simple_commands("echo a | xargs -I{} x {}")[-1].from_input)
        self.assertTrue(shell_parse.simple_commands("find . -exec x {} +")[-1].from_input)
        self.assertFalse(shell_parse.simple_commands("x {}")[-1].from_input)

    def test_heredoc_bodies_are_input_not_commands(self) -> None:
        cmds = shell_parse.simple_commands("cat <<'EOF' | y\nit's x 1\nEOF\nz")
        self.assertEqual([c.words for c in cmds], [("cat",), ("y",), ("z",)])
        self.assertEqual(cmds[0].stdin, "it's x 1")
        self.assertEqual(shell_parse.simple_commands("cat <<EOF\na\nb")[0].stdin, "a\nb")  # no closing line
        self.assertIn(("x", "1"), programs("echo $(echo ')' \"(\" <<E\n)\nE\n); x 1"))
        self.assertIn(("x", "1"), programs("cat <<EOF\n$(x 1)\nEOF"))  # an unquoted body expands
        self.assertNotIn(("x", "1"), programs("cat <<'EOF'\n$(x 1)\nEOF"))
        self.assertIn(("x", "1"), programs("bash <<EOF\nx 1\nEOF"))  # a shell runs its body
        self.assertIn(
            ("git", "commit", "-m"),
            [c.words[:3] for c in shell_parse.simple_commands("git commit -m \"$(cat <<'EOF'\nit's done\nEOF\n)\"")],
        )

    def test_unbalanced_lines_raise_and_the_rough_split_still_reads_them(self) -> None:
        for line in ("echo 'a", 'echo "a', "echo $(a", "echo `a", "echo $(a 'b)", "cat <<"):
            with self.subTest(line=line), self.assertRaises(shell_parse.ParseError):
                shell_parse.simple_commands(line)
        self.assertIn(("x", "1"), [c.words for c in shell_parse.rough_commands("echo 'a; x 1")])

    def test_deep_nesting_raises_too_deep(self) -> None:
        line = "x"
        for _ in range(shell_parse.MAX_DEPTH + 2):
            line = f"echo $({line})"
        self.assertRaises(shell_parse.TooDeep, shell_parse.simple_commands, line)

    def test_env_split_string_and_su_command_are_read_again(self) -> None:
        for text in (
            'env -S "git push"',
            "env --split-string='git push'",
            'env -i -S"git push"',
            'env -uX -S "git" push',
            'su -c "git push"',
            "su root -c 'git push'",
            "su --command='git push' root",
            "su -lc 'git push'",
            "for p in a; do su -c 'git push $p'; done",
        ):
            with self.subTest(text=text):
                self.assertIn(("git", "push"), [c.words[:2] for c in shell_parse.simple_commands(text)])
        self.assertEqual(programs("env A=1 git log"), [("git", "log")])
        self.assertEqual(programs("su root"), [("su", "root")])


class HiddenProgramsAndStdin(unittest.TestCase):
    """zsh's precommand modifiers, arch, trap actions, `=git`, herestrings and operands."""

    def test_zsh_modifiers_arch_and_trap_actions_are_unwrapped(self) -> None:
        for line in (
            "noglob git push",
            "nocorrect git push",
            "- git push",
            "arch -arm64 git push",
            "arch -arch x86_64 -e A=1 git push",
            "trap 'git push' EXIT",
            "noglob - nocorrect git push",
        ):
            with self.subTest(line=line):
                self.assertIn(("git", "push"), [c.words[:2] for c in shell_parse.simple_commands(line)])

    def test_a_herestring_starts_no_heredoc(self) -> None:
        self.assertEqual(programs("grep x <<< 'a b'; ls"), [("grep", "x", "<<<", "a b"), ("ls",)])
        self.assertIn(("git", "push"), programs("bash <<< 'git push'"))
        self.assertIn(("git", "push"), programs("echo $(cat <<< x; git push)"))
        self.assertEqual(shell_parse.operands(["-r", "x", "<<<", "a", "2>", "f"]), (["-r", "x"], ["a"], False))
        self.assertEqual(shell_parse.operands(["<", "f"]), ([], [], True))

    def test_zsh_equals_expansion_names_the_program(self) -> None:
        self.assertEqual(shell_parse.base("=git"), "git")  # zsh runs =git as the path of git
        self.assertEqual(shell_parse.base("/usr/bin/git"), "git")
        self.assertEqual(shell_parse.base("a=b"), "a=b")

    def test_piped_or_redirected_shell_input_is_marked_unseen(self) -> None:
        unseen = {c.words[0]: c.input_unseen for c in shell_parse.simple_commands("echo x | bash") if c.words}
        self.assertEqual(unseen, {"echo": False, "bash": True})
        self.assertTrue(shell_parse.simple_commands("bash < f")[0].input_unseen)
        self.assertTrue(any(c.input_unseen for c in shell_parse.simple_commands("echo x | xargs bash -c")))
        self.assertFalse(shell_parse.simple_commands("bash factory/check.sh")[0].input_unseen)
        self.assertEqual(shell_parse.simple_commands("command -v git")[0].words, ("command", "-v", "git"))
        self.assertEqual(shell_parse.simple_commands("bash --version"), [])


class SubagentGuardThroughTheParser(unittest.TestCase):
    """Forms the shared parser added to the subagent guard."""

    def test_more_forms_are_blocked(self) -> None:
        for command in (
            "echo $(echo $(gh pr merge 5))",
            'echo "$(gh pr merge 5)"',
            "bash <<EOF\ngh pr merge 5\nEOF",
            "time -p gh pr merge 5",
            "nice -n 5 gh pr merge 5",
            "echo x | xargs -n1 gh pr merge 5",
            "echo $(make deploy-layout",
            "ssh fakepi.test 'cat x",
            "2>&1 gh pr merge 5",
            "2>/dev/null gh pr merge 5",
            "setsid gh pr merge 5",
            "flock /tmp/l gh pr merge 5",
            "doas gh pr merge 5",
            "sudo -- gh pr merge 5",
            'echo "`gh pr merge 5`"',
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 2)

    def test_heredoc_text_and_searches_pass(self) -> None:
        for command in (
            "cat > /tmp/notes.txt <<'EOF'\ngit push is the main session's\nEOF",
            "grep -rn 'git push' docs",
            "echo ssh",
            "ssh fakepi.test uptime",
            "$(git rev-parse --show-toplevel)/factory/check.sh",
            '"/Applications/My App/x" --version',
        ):
            with self.subTest(command=command):
                done = run(SUBAGENT_GUARD, command, str(ROOT))
                self.assertEqual(done.returncode, 0, done.stderr)


class SpelledCommands(unittest.TestCase):
    def spelled(self, text: str) -> list[tuple[str, ...]]:
        found = shell_parse.spelled_commands(text)
        return [tuple(w.translate(shell_parse.UNMARK) for w in c.words) for c in found if c.words]

    def test_a_literal_set_at_the_start_is_written_out(self) -> None:
        self.assertEqual(self.spelled("R=/v/ruff; $R check ${R}x"), [("/v/ruff", "check", "/v/ruffx")])
        self.assertEqual(self.spelled("cd /w && S=/s && python3 $S/a.py"), [("cd", "/w"), ("python3", "/s/a.py")])
        self.assertEqual(self.spelled("C='/a b'; \"$C\" -x"), [("/a b", "-x")])
        self.assertEqual(self.spelled('H=f00; gh api "a?ref=$H" -H x'), [("gh", "api", "a?ref=f00", "-H", "x")])
        self.assertEqual(self.spelled("R=/v; echo $(ls $R)"), [("ls", "/v"), ("echo", "$(ls /v)")])

    def test_a_literal_set_mid_line_is_written_out_after_it(self) -> None:
        self.assertEqual(self.spelled("true; R=/v; $R x"), [("true",), ("/v", "x")])
        self.assertEqual(self.spelled("$R a; R=/v; $R b"), [("$R", "a"), ("/v", "b")])
        self.assertEqual(self.spelled("t && R=/v && $R a; $R b"), [("t",), ("/v", "a"), ("$R", "b")])
        self.assertEqual(self.spelled("t; R=/v; echo $($R a)"), [("t",), ("/v", "a"), ("echo", "$(/v a)")])
        self.assertEqual(shell_parse.line_values("a; R=/v; b"), [{}, {}, {"R": "/v"}])
        self.assertEqual(shell_parse.line_values("a; R=/v; R=/w; b"), [{}, {}, {}, {}])

    def test_a_value_the_line_may_change_or_cannot_show_stays(self) -> None:
        for text in (
            "R=/v; unset R; $R x",
            "R=/v; printf -vR y; $R x",
            "R=/v; R+=y; $R x",
            "R=/v; read R; $R x",
            "R=/v; source f; $R x",
            "R=/v; . f; $R x",
            "R=/v; eval y; $R x",
            "R=$(ls); $R x",
            "true && R=/v; $R x",
            "true || R=/v; $R x",
            "true | R=/v; $R x",
            "(true); R=/v; $R x",
            "(R=/v); $R x",
            "R=/v; ${R:-y} x",
            "R=/v; $RX x",
            "R=/v; read -raR y; $R x",
            "X=; $X git stash",
            "X=; $X make deploy-site",
            "E=; git $E stash",
            "REPLY=/v; read; $REPLY x",
            "BASH_X=/v; $BASH_X x",
            "c=/v; $c[2,-1] x",
            "c=/v; $c:h x",
        ):
            with self.subTest(text=text):
                self.assertIn("$", "".join(w for c in self.spelled(text) for w in c))

    def test_quoted_text_and_text_a_shell_reads_again_keep_the_name(self) -> None:
        self.assertEqual(self.spelled("R=/v; echo '$R' \\$R"), [("echo", "$R", "$R")])
        self.assertEqual(self.spelled("R=/v; bash -c '$R x'"), [("$R", "x")])
        self.assertEqual(self.spelled("C='/a b'; $C x"), [("$C", "x")])

    def test_a_quoted_lead_value_that_is_not_plain_text_is_never_spelled(self) -> None:
        text = 'cd /w; Q=\'.[] | "\\(.a) $b"\'; R=/v; gh api x --jq "$Q"'
        self.assertEqual(shell_parse.lead_values(text), {})
        self.assertIn(("gh", "api", "x", "--jq", "$Q"), self.spelled(text))
        for changed in ("Q='.x'; z; Q=y", "Q='.x'; unset Q", "Q='.x'; eval z", "Q='.x'; for Q in a; do z; done"):
            with self.subTest(text=changed):
                self.assertNotIn("Q", shell_parse.lead_values(changed))


if __name__ == "__main__":
    unittest.main()
