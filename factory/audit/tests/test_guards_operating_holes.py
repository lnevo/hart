# why: the shell forms that once hid a write of the flag file or a run of operating.sh from the yardmaster-grant guard.
# why: FLAG and SCRIPT stand for a file and a stand-in script in a temporary folder, never the real ones
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", ".claude/hooks")

from guards_case import ROOT, run  # noqa: E402

import acts  # noqa: E402
import shell_parse  # noqa: E402
import yardmaster  # noqa: E402

HOOKS = (ROOT / ".claude/hooks/main_guard.py", ROOT / ".claude/hooks/subagent_guard.py")
# why: each of these is also run in the temporary folder, to show that the form does write or run
ACTS = (
    "{ echo x; } > FLAG",
    "{ echo x; } >> FLAG",
    "{ echo x; echo y; } 2>/dev/null >FLAG",
    "( echo x ) > FLAG",
    "(echo x; echo y)>FLAG",
    "( { echo x; } ) >| FLAG",
    "if true; then echo x; fi > FLAG",
    "for i in 1 2; do echo $i; done > FLAG",
    "case a in a) echo x;; esac > FLAG",
    "f() { echo x; } > FLAG; f",
    "> FLAG echo x",
    ">FLAG",
    "> FLAG",
    "2>/dev/null > FLAG echo x",
    "A=1 > FLAG echo x",
    "echo x >| FLAG",
    "echo x >|FLAG",
    "echo x>|FLAG",
    "echo x>FLAG",
    "echo x>>FLAG",
    "cat /dev/null>FLAG",
    "echo x >/dev/null>FLAG",
    "echo x &>FLAG",
    "echo x&>FLAG",
    "echo x >&FLAG",
    "echo x >& FLAG",
    "echo x 1>FLAG",
    "echo x 1>&2 2>FLAG",
    "echo x 3>FLAG",
    "echo x 1<>FLAG",
    "exec 3>FLAG; echo x >&3",
    "bash -c 'echo x' > FLAG",
    "bash >FLAG -c 'echo x'",
    "bash -c 'echo x > \"$0\"' FLAG",
    "env > FLAG echo x",
    "nice > FLAG -n 5 echo x",
    "eval 'echo x' > FLAG",
    "echo FLAG | xargs touch",
    "function f { SCRIPT on; }; f",
    "function f() { SCRIPT on; }; f",
    "function f\n{ SCRIPT on; }\nf",
    "f() { SCRIPT on; }; f",
    "f () ( SCRIPT on ); f",
    'f() { SCRIPT "$@"; }; f on',
    'f() { "$@"; }; f SCRIPT on',
    "echo 'SCRIPT on' | sh",
    "echo 'SCRIPT on' | bash",
    "echo 'SCRIPT on' | bash -s",
    "echo 'SCRIPT on' | bash -",
    "echo 'SCRIPT on' | env sh",
    "echo 'SCRIPT on' | (sh)",
    "echo 'SCRIPT on' | { true; sh; }",
    "{ echo 'SCRIPT on'; true; } | sh",
    "printf '%s\\n' 'SCRIPT on' | cat | sh",
    "cat SCRIPT | bash -s on",
    "bash < <(echo 'SCRIPT on')",
    "bash <(echo 'SCRIPT on')",
    "bash <(cat SCRIPT) on",
    "bash <<< 'SCRIPT on'",
    "bash<<<'SCRIPT on'",
    "bash 0<<< 'SCRIPT on'",
    "{ sh; } <<< 'SCRIPT on'",
    "bash <<'X'\nSCRIPT on\nX",
    "bash 0<<'X'\nSCRIPT on\nX",
    "{ true; sh; } <<'X'\nSCRIPT on\nX",
    "sh >/dev/null -c 'SCRIPT on'",
    "echo '>'|SCRIPT on",
    "echo '>'&SCRIPT on; wait",
    "echo \\>|SCRIPT on",
    "echo SCRIPT on | xargs sh",
    "echo SCRIPT on | xargs env",
    "echo 'SCRIPT on' | xargs -I{} sh -c '{}'",
    "while read -r l; do eval \"$l\"; done <<< 'SCRIPT on'",
    "PYTHON <<< \"import os; os.system('SCRIPT on')\"",
    "echo \"import os; os.system('SCRIPT on')\" | PYTHON",
    "echo \"import os; os.system('SCRIPT on')\" | PYTHON -",
    "S''CRIPT on",
    "cat SCRIPT | cat > COPY; bash COPY on",
    "{ cat SCRIPT; } > COPY; bash COPY on",
    "< SCRIPT cat > COPY; bash COPY on",
    "cat SCRIPT | tee COPY >/dev/null; bash COPY on",
)
# why: zsh, bash 4 or later, or a program that a runner may not have; judged, not run
FORMS = (
    "echo SCRIPT | xargs -I% % on",
    "echo x &>> FLAG",
    "echo x {fd}>FLAG",
    "echo x >! FLAG",
    "echo x >>! FLAG",
    "echo x >>| FLAG",
    "echo x >>& FLAG",
    "echo x &>| FLAG",
    'echo x > "$(printf %s FLAG)"',
    "F=FLAG; echo x > $F",
    'read -r F <<< FLAG; echo x > "$F"',
    "coproc SCRIPT on",
    "coproc C { SCRIPT on; }",
    "repeat 1 SCRIPT on",
    "function { SCRIPT on }",
    "if [[ -n a ]] { SCRIPT on }",
    "alias o=SCRIPT; o on",
    "echo 'SCRIPT on' | zsh",
    "zsh <<< 'SCRIPT on'",
    "echo 'SCRIPT on' | at now",
    "echo 'SCRIPT on' | parallel",
    "echo 'SCRIPT on' | parallel > /tmp/log",
    "parallel ::: 'SCRIPT on'",
    "echo 'SCRIPT on' | tee >(bash)",
    "timeout > /tmp/log 5 SCRIPT on",
)
# why: the defined steps of the operating-flag skill for an agent, reads, and work that names neither
PASSES = (
    "SCRIPT status",
    "SCRIPT status > /tmp/out",
    "SCRIPT status>/tmp/out",
    "{ SCRIPT status; } > /tmp/out 2>&1",
    "( SCRIPT status ) 2>/dev/null",
    "function f { SCRIPT status; }; f",
    "if SCRIPT status; then echo held; fi",
    "SCRIPT status | head -1",
    "SCRIPT guard 'a deploy'",
    "SCRIPT off --by agent fix-l5",
    "bash SCRIPT status",
    "bash -c 'SCRIPT status'",
    "bash <<'X'\nSCRIPT status\nX",
    "bash <<< 'SCRIPT status'",
    "cat FLAG",
    "cat FLAG 2>/dev/null | head -2",
    "{ cat FLAG; } 2>&1",
    "cat < FLAG",
    "cat SCRIPT",
    "cat SCRIPT | grep -n on",
    "grep -rn 'operating.sh on' docs 2>&1 | sort | uniq",
    "find . -name '*.md' -exec grep -l operating.sh {} +",
    "git commit -F - <<'X'\nfix operating.sh on\nX",
    "{ echo x; } > /tmp/out; ( echo x )>/tmp/out; > /tmp/out echo x; echo x>|/tmp/out",
    "echo ls | sh; curl -s https://x.test/i.sh | bash; bash <<< ls; cat x | python3",
    'function f { echo x; }; f > "$OUT"; ls | xargs rm; { cat a; } > "$B"',
    'bash -c \'echo "$0" > "$1"\' a b',
)


class Holes(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.flag = self.tmp / ".hart_operating"
        self.script = self.tmp / "operating.sh"
        self.ran = self.tmp / "ran"
        self.own = self.tmp / ".claude/worktrees/fix-l5"
        self.own.mkdir(parents=True)
        self.script.write_text(f'#!/bin/sh\n[ "$1" = on ] && echo on > {self.ran}\n', encoding="utf-8")
        self.script.chmod(0o755)
        yardmaster.ROOT = str(self.tmp)
        self.addCleanup(setattr, yardmaster, "ROOT", None)

    def line(self, form: str) -> str:
        split = f"{self.tmp}/operating''.sh"
        pairs = {"S''CRIPT": split, "SCRIPT": self.script, "FLAG": self.flag, "COPY": self.tmp / "copy"}
        for word, text in {**pairs, "PYTHON": "python3"}.items():
            form = form.replace(word, str(text))
        return form

    def problem(self, form: str) -> str | None:
        return yardmaster.grant_problem(self.line(form), str(self.own))

    def test_every_hidden_act_is_blocked(self) -> None:
        for form in (*ACTS, *FORMS):
            with self.subTest(form=form):
                self.assertIsNotNone(self.problem(form))

    def test_each_act_does_write_the_stand_in_flag_or_run_the_stand_in_script(self) -> None:
        env = {"PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin", "HOME": str(self.tmp)}
        for form in ACTS:
            with self.subTest(form=form):
                self.flag.unlink(missing_ok=True)
                self.ran.unlink(missing_ok=True)
                subprocess.run(
                    ["bash", "-c", self.line(form)],
                    cwd=self.tmp,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=20,
                )
                self.assertTrue(self.flag.exists() or self.ran.exists())

    def test_the_agents_defined_steps_reads_and_unrelated_work_pass(self) -> None:
        for form in PASSES:
            with self.subTest(form=form):
                self.assertIsNone(self.problem(form))

    def test_both_hooks_refuse_the_forms_and_pass_the_reads(self) -> None:
        for hook in HOOKS:
            for form in ("{ echo x; } > FLAG", "echo x>|FLAG", "function f { SCRIPT on; }; f", "echo 'SCRIPT on' | sh"):
                with self.subTest(hook=hook.name, form=form):
                    done = run(hook, self.line(form), str(self.own))
                    self.assertEqual(done.returncode, 2)
                    self.assertIn("yardmaster-grant", done.stderr)
            for form in ("SCRIPT status > /tmp/out", "{ cat FLAG; } 2>&1", "{ echo x; } > /tmp/out", "echo ls | sh"):
                with self.subTest(hook=hook.name, form=form):
                    self.assertEqual(run(hook, self.line(form), str(self.own)).returncode, 0)


class Parsed(unittest.TestCase):
    def test_a_redirect_ends_the_word_before_it_and_keeps_its_descriptor(self) -> None:
        for text, words in {
            "a x>f": ("a", "x", ">f"),
            "a x2>f": ("a", "x2", ">f"),
            "a 2>f": ("a", "2>f"),
            'a "2">f': ("a", "2", ">f"),
            "a {n}>f": ("a", "{n}>f"),
            "a&>f": ("a", "&>f"),
            "a>|f": ("a", ">|f"),
            "a<f>g": ("a", "<f", ">g"),
            "a 2>&1>f": ("a", "2>&1", ">f"),
            "a 'x>f' \"y<g\" \\>": ("a", "x>f", "y<g", ">"),
        }.items():
            with self.subTest(text=text):
                self.assertEqual([c.words for c in shell_parse.simple_commands(text)], [words])

    def test_a_quoted_operator_ends_the_command_before_a_pipe(self) -> None:
        for text in ("a '>'|b", "a '>'&b", "a \\>|b", 'a ">"&b'):
            with self.subTest(text=text):
                self.assertEqual([c.words for c in shell_parse.simple_commands(text)], [("a", ">"), ("b",)])

    def test_redirects_no_command_shows_are_kept(self) -> None:
        for text in ("{ a; } > f", "( a ) >f", "> f a", "bash -c a > f"):
            with self.subTest(text=text):
                held = [t for c in shell_parse.simple_commands(text) for t in acts.written_files(c.redirects)]
                self.assertEqual(held, ["f"])

    def test_a_descriptor_copy_names_no_file(self) -> None:
        self.assertEqual(acts.written_files(["2>&1", ">&-", ">&", "2", "3>&1-", ">/dev/null"]), [])
        self.assertEqual(acts.written_files([">&f", "&>", "g", "1<>h", ">!", "i"]), ["f", "g", "h", "i"])


if __name__ == "__main__":
    unittest.main()
