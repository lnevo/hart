"""The subagent guard (.claude/hooks/subagent_guard.py) against hidden programs and code a shell reads from
a pipe, a file or stdin, ported from the claude_env template. Command text is data here, never run; host names are
fake. guard_corpus.json holds ordinary lines that must pass and lines that hide a write that must block."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, load  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
CORPUS = Path(__file__).resolve().parent / "guard_corpus.json"


class HiddenCode(unittest.TestCase):
    def test_program_names_the_line_hides_are_blocked(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_hidden_program")
        for command in (
            "noglob git push",
            "nocorrect git push",
            "- git push",
            "=git push",
            "noglob =git push",
            "arch -arm64 git push",
            "trap 'git push' EXIT; ls",
            "hash -p /usr/bin/git g; g push",
            "hash g=/usr/bin/git; g push",
            "noglob make deploy-site",
            "trap 'make ops-pull' EXIT",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(guard.problem(command), "")
        self.assertEqual(guard.problem("hash -r; hash"), "")

    def test_review_false_positives_pass(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_review_fp")
        for command in (
            "command -v python3",
            "command -v node",
            "bash --version",
            "sh --version",
            "zsh --version",
            "python3",
            "node",
            "f=a.py; git diff -- $f; echo ${HOME:-/tmp}",
            "f=a.py; git diff -- $f; echo ${f:-none}",
            "d=tools; git -C $d log -1; [[ ${d:0:1} == t ]]",
            "f=a.py; git diff -- $f; [ $? -eq 0 ] && echo ok",
            "f=a.py; git log -1 -- $f; echo ${arr[0]}",
            "f=a.py; git log -1 -- $f; n=$((n+1))",
            'f=a.py; make ready FILES="$f" MSG="fix: let it pass"',
            "n=0; ((n++)); f=a.py; git diff -- $f",
            "f=a.py; git diff -- $f; source .venv/bin/activate",
            "f=a.py; git diff -- $f; . ./env.sh",
            # python's -I takes no value: the next word is the script
            "cat data.csv | python3 -I tools/x.py",
            "python3 -I tools/x.py < data.csv",
            # a loop that starts after the source binds its name each round
            'source .venv/bin/activate; for t in a b; do python3 tools/x.py "$t"; done',
            'source .venv/bin/activate && for t in a b; do python3 tools/x.py "$t"; done',
        ):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")
        for command in (
            "source ./env.sh; for t in push; do git $t; done",
            "for c in log; do source ./env.sh; for t in a; do git $c $t; done; done",
            "for c in log; do source ./x.sh; git $c; done",
        ):
            with self.subTest(command=command):
                self.assertTrue(guard.problem(command).startswith("[expansion-subcommand]"))
        self.assertEqual(guard.problem("f=a.py; source ./env.sh; git diff -- $f"), "")

    def test_code_a_shell_reads_from_stdin_is_read_or_blocked(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_stdin_code")
        for command in (
            "bash <<< 'git push'",
            "zsh <<<'git push'",
            "python3 <<< 'import os; os.system(\"git push\")'",
            "bash < <(printf 'g\\x69t push')",
            "bash <(printf 'g\\x69t push')",
            "printf 'g\\151t push' | bash",
            "printf 'g\\151t push' | bash -",
            "printf 'g\\151t push' | bash /dev/stdin",
            "printf 'g\\151t push' | zsh -s",
            "printf x | python3",
            "c=log; source <(printf '\\x63=push'); git $c",
            "printf x | python3 -u -",
            "printf x | python3 -I",
            "printf x | python3 -W ignore",
            "printf 'git push' | sh -s -- a",
            ". /dev/stdin <<< 'ls'",
            "source -",
            "printf 'git push' | xargs -0 bash -c",
            "c=log; . ./env.sh; git $c",
            "bash <<< 'make deploy-layout'",
            "echo 'make deploy-site' | bash",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(guard.problem(command), "")
        for command in (
            "bash <<EOF\nls\nEOF",
            "python3 - <<EOF\nprint(1)\nEOF",
            "python3 -V",
            "bash factory/check.sh",
            "bash -c ls",
            "grep x <<< 'a<<b'",
            "diff <(git log -1) <(git log -2)",
            "source .venv/bin/activate; python3 -m unittest",
        ):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")

    def test_corpus_of_ordinary_lines_passes_and_bypasses_block(self) -> None:
        """guard_corpus.json: lines a subagent runs every day (each passed the guard before it learned the
        bypasses), and lines that hide a git write, a deploy or a merge. The write words are spelled pXsh and mXrge
        in the file."""
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_corpus")
        corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
        for key, blocks in (("pass", False), ("block", True)):
            for line in corpus[key]:
                command = line.replace("pXsh", "pu" + "sh").replace("mXrge", "mer" + "ge")
                with self.subTest(command=command):
                    self.assertEqual(bool(guard.problem(command)), blocks)


if __name__ == "__main__":
    unittest.main()
