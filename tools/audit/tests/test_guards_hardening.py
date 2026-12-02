"""The subagent guard (.claude/hooks/subagent_guard.py) against names a line sets unseen and code a shell reads from
a pipe, a file or stdin, ported from the claude_env template. Command text is data here, never run; host names are
fake. guard_corpus.json holds ordinary lines that must pass and lines that hide a write that must block."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from guards_case import ROOT, load  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
CORPUS = Path(__file__).resolve().parent / "guard_corpus.json"


class NamesSetUnseen(unittest.TestCase):
    def test_builtins_spelled_with_quotes_still_set_their_names(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_spelled")
        for command in ('REPLY=log; re""ad <<< push; git $REPLY', "REPLY=log; re''ad <<< push; git $REPLY",
                        "REPLY=log; r\\ead <<< push; git $REPLY", 'MAPFILE=log; "mapfile" <<< push; git $MAPFILE',
                        "OPTARG=log; get''opts a: x -a push; git $OPTARG",
                        "REPLY=log; trap 're\"\"ad <<< push' DEBUG; git $REPLY",
                        # a name spelled with quotes is still the name it sets
                        'pp=log; read -r p""p <<< push; git $pp', "c=log; echo ${c::=push}; git $c"):
            with self.subTest(command=command):
                self.assertIn("cannot resolve", guard.problem(command))

    def test_regex_matches_set_their_match_names(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_rematch")
        for name in ("BASH_REMATCH", "MATCH", "match", "MBEGIN", "MEND", "mbegin", "mend"):
            with self.subTest(name=name):
                self.assertIn("cannot resolve", guard.problem(f"{name}=log; [[ push =~ p.* ]]; git ${name}"))
        for command in ("match=log; [[ push = (#b)(p*) ]]; git $match", "MATCH=log; pcre_match p.* push; git $MATCH"):
            with self.subTest(command=command):
                self.assertIn("cannot resolve", guard.problem(command))
        self.assertEqual(guard.problem("MATCH=log; git $MATCH -1"), "")

    def test_zsh_parameter_flags_are_unresolved(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_zsh_flags")
        for command in ("c=push; git $=c", "c=push; git $~c", "c=push; git $^c", "c=push; git $+c",
                        "c=push; git $#c", 'c=push; git "$=c"', "c=push; git ${=c}", "c=push; git $==c"):
            with self.subTest(command=command):
                self.assertIn("cannot resolve", guard.problem(command))
        self.assertEqual(guard.problem("git log --format='$=c'"), "")

    def test_a_name_the_line_does_not_write_out_may_set_any_name(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_computed")
        for command in (
            'read -r "$(printf I)FS" <<< x; c=.xpush; git -C $c', 'printf -v "$(printf I)FS" x; c=.xpush; git -C $c',
            'printf -v"$(printf I)FS" x; c=.xpush; git -C $c', 'mapfile -t "$(printf I)FS" <<< x; c=.xpush; git -C $c',
            'readarray "$(printf I)FS" <<< x; c=.xpush; git -C $c',
            'getopts a: "$(printf I)FS" -a x; c=.xpush; git -C $c', "x=I; let ${x}FS=1; c=.1push; git -C $c",
            # any name, not only IFS: quoted expansions stay unresolved too
            "c=log; read -r $'\\x63' <<< push; git \"$c\"", "c=log; printf -v $'\\x63' push; git \"$c\"",
            "c=log; declare -n r=$'\\x63'; r=push; git $c", "for c in log; do read -r $'\\x63' <<< push; git $c; done",
            # arithmetic sets a name a value spells
            "x=I; y=FS=7; v=$x$y; (( n, v )); c=.7push; git -C $c", "x=I; (( ${x}FS = 1 )); c=.1push; git -C $c",
            "x=I; y=FS=7; v=$x$y; [[ 1 -eq v ]]; c=.7push; git -C $c",
        ):
            with self.subTest(command=command):
                self.assertIn("cannot resolve", guard.problem(command))
        for command in ('read -r x <<< "$HOME"; F=log; git $F -1', "read -r x; F=log; git $F -1",
                        "printf '%s' \"$HOME\"; F=log; git $F -1", "mapfile -t lines < a.txt; F=log; git $F -1"):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")


class HiddenCode(unittest.TestCase):
    def test_program_names_the_line_hides_are_blocked(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_hidden_program")
        for command in ("noglob git push", "nocorrect git push", "- git push", "=git push", "noglob =git push",
                        "arch -arm64 git push", "trap 'git push' EXIT; ls", "hash -p /usr/bin/git g; g push",
                        "hash g=/usr/bin/git; g push", "noglob make deploy-site", "trap 'make ops-pull' EXIT"):
            with self.subTest(command=command):
                self.assertNotEqual(guard.problem(command), "")
        self.assertEqual(guard.problem("hash -r; hash"), "")

    def test_review_false_positives_pass(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_review_fp")
        for command in ("command -v python3", "command -v node", "bash --version", "sh --version", "zsh --version",
                        "python3", "node", "f=a.py; git diff -- $f; echo ${HOME:-/tmp}",
                        "f=a.py; git diff -- $f; echo ${f:-none}", "d=tools; git -C $d log -1; [[ ${d:0:1} == t ]]",
                        "f=a.py; git diff -- $f; [ $? -eq 0 ] && echo ok", "f=a.py; git log -1 -- $f; echo ${arr[0]}",
                        "f=a.py; git log -1 -- $f; n=$((n+1))", 'f=a.py; make ready FILES="$f" MSG="fix: let it pass"',
                        "n=0; ((n++)); f=a.py; git diff -- $f", "f=a.py; git diff -- $f; source .venv/bin/activate",
                        "f=a.py; git diff -- $f; . ./env.sh",
                        # python's -I takes no value: the next word is the script
                        "cat data.csv | python3 -I tools/x.py", "python3 -I tools/x.py < data.csv",
                        # a loop that starts after the source binds its name each round
                        'source .venv/bin/activate; for t in a b; do python3 tools/x.py "$t"; done',
                        'source .venv/bin/activate && for t in a b; do python3 tools/x.py "$t"; done'):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")
        self.assertNotEqual(guard.problem("source ./env.sh; for t in push; do git $t; done"), "")
        self.assertIn("cannot resolve",
                      guard.problem("for c in log; do source ./env.sh; for t in a; do git $c $t; done; done"))
        # after source, the names the commands after it use are unresolved
        for command in ("f=a.py; source ./env.sh; git diff -- $f", "for c in log; do source ./x.sh; git $c; done"):
            with self.subTest(command=command):
                self.assertIn("cannot resolve", guard.problem(command))

    def test_code_a_shell_reads_from_stdin_is_read_or_blocked(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_stdin_code")
        for command in ("bash <<< 'git push'", "zsh <<<'git push'", "python3 <<< 'import os; os.system(\"git push\")'",
                        "bash < <(printf 'g\\x69t push')", "bash <(printf 'g\\x69t push')",
                        "printf 'g\\151t push' | bash", "printf 'g\\151t push' | bash -",
                        "printf 'g\\151t push' | bash /dev/stdin", "printf 'g\\151t push' | zsh -s",
                        "printf x | python3", "c=log; source <(printf '\\x63=push'); git $c",
                        "printf x | python3 -u -", "printf x | python3 -I", "printf x | python3 -W ignore",
                        "printf 'git push' | sh -s -- a", ". /dev/stdin <<< 'ls'", "source -",
                        "printf 'git push' | xargs -0 bash -c", "c=log; . ./env.sh; git $c",
                        "bash <<< 'make deploy-layout'", "echo 'make deploy-site' | bash"):
            with self.subTest(command=command):
                self.assertNotEqual(guard.problem(command), "")
        for command in ("bash <<EOF\nls\nEOF", "python3 - <<EOF\nprint(1)\nEOF", "python3 -V", "bash tools/check.sh",
                        "bash -c ls", "grep x <<< 'a<<b'", "diff <(git log -1) <(git log -2)",
                        "source .venv/bin/activate; python3 -m unittest"):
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
