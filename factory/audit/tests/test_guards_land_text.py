"""The subagent-land rule reads what a line runs, not what its text says (.claude/hooks/subagent_land.py)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from guards_case import ROOT, mock_env, run

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
HOOKS = ROOT / ".claude/hooks"
sys.path.insert(0, str(HOOKS))
import subagent_land  # noqa: E402

SHIP = "python3 factory/ship.py land --pr 5"


def python(code: str, *lines: str, args: str = "") -> str:
    return f"python3 - {args}<<'EOF'\n{code}\nEOF" + "".join(f"\n{line}" for line in lines)


# why: the edit a worker spelled [l]and on 2026-12-25 to get past this guard, with the word written plainly
HARMLESS_EDIT = python(
    "import re\np = 'factory/mk/work.mk'\ns = open(p).read()\n"
    "s = re.sub(r'^land:.*$', 'land:  ## make land PR=N', s, flags=re.M)\nopen(p, 'w').write(s)",
    "git diff --stat",
)
TEXT = {
    "an edit whose text names a landing": HARMLESS_EDIT,
    "a sed edit of the same text": "sed -i '' -e 's/make land/make highball/' factory/mk/work.mk",
    "a perl edit of the same text": "perl -pi -e 's/make land/make highball/' factory/mk/work.mk",
    "file text that holds a landing command": python(
        "from pathlib import Path\nPath('t.py').write_text('''\nimport subprocess\n"
        'subprocess.run(["make", "land", "PR=5"])\n\'\'\')'
    ),
    "a path and a log folder": python("import json\nprint(json.load(open('/x/.cache/hart/land/5.result')))"),
    "a comment": python("# make land runs this\nprint(1)"),
    "a printed name": "python3 -c 'print(\"land_wait\")'",
    "rows that name takeover and housekeeping": python("rows = [('housekeeping.py', 'takeover')]\nprint(len(rows))"),
    "a program that runs something else": python(
        "import subprocess\np = 'factory/agent/housekeeping.py'\n"
        "t = input()\nprint(subprocess.run(['python3', '-m', 'unittest', t]), subprocess.PIPE)"
    ),
    "wc on a list of files": python("import subprocess\nfor f in ['land.md']:\n    subprocess.run(['wc', '-l', f])"),
    "an unused import of a repo module": "python3 -c 'import housekeeping; print(\"housekeeping ok\")'",
    "a repo module's harmless name": "python3 -c 'import ship_merge; print(ship_merge.land_dir())'",
    "data piped into a readable program": "grep land log.jsonl | python3 -c 'import sys; print(sys.stdin.read())'",
    "a git variable the line sets": 'G="git -C /x"; $G grep -n "^land:" origin/main -- Makefile',
    "a git variable in a loop": 'G="git -C /x"; for t in wt land takeover; do n=$($G grep -c "^$t:" main); done',
    "a shell script that only says it": "bash <<'EOF'\necho 'the lead runs make land'\nEOF",
    "a shell script that says it and greps for it": (
        "bash <<'EOF'\n# the lead runs make land\necho 'make land'; grep -n 'gh pr merge' f.md | head -3\ngit log -1\nEOF"
    ),
    "a variable set twice beside the word": "S=a; cat $S; S=b; cat $S; grep -n 'make land' $S",
    "a python edit that binds a plain name twice": python("s = 'make land'\ns = s.upper()\nprint(s)"),
    "help": "python3 factory/ship.py land --help",
    "a ready title beside a variable": 'python3 factory/ship.py ready --title "say land_wait" --body-file $S/body.md',
    "a wrapper that runs a test": "python3 factory/agent/capacity.py heavy -- make test TESTS=factory/audit/tests",
    "make with a python of its own": "make test PY=python3 TESTS=test_ship_land.py",
    "a make title": 'make ready TITLE="make land is back" BODY_FILE=b.md',
    "a goal the line shows": "T=orient; make $T; make $(echo test)",
    "string calls the reader cannot work out": python(
        "x = 'land,b'\nprint(x.split(',', 1), x.encode('utf-8').decode('ascii'), x.replace(y, z), '{}'.format())"
    ),
    "a python script written and run that holds the words": (
        "cat > /x/p.py <<'EOF'\nrows = ['make land PR=5', 'gh pr merge']\nprint(rows)\nEOF\npython3 /x/p.py"
    ),
    "a gh api read of a file by a variable": 'gh api "repos/o/r/contents/factory/agent/land.py?ref=$H" -H "Accept: x"',
    "a gh api comment whose body is a variable": (
        'mk() { gh api repos/o/r/issues/5/comments -F body=@"$1"; }; echo "land it" > b.md; mk b.md'
    ),
    "a test loop": "echo 'make land'; for t in test_a test_ship_land; do $PY factory/audit/tests/$t.py; done",
    "a script written and run that tests the landing code": (
        "cat > x.py <<'EOF'\nimport subprocess, sys\nimport test_ship_land as T\nT.MERGE.land_wait(1)\n"
        "subprocess.run([sys.argv[1], '-m', 'unittest', 'test_ship_land.py'])\nEOF\npython3 x.py"
    ),
    "a checkout that names a file": "git checkout HEAD -- factory/agent/housekeeping.py factory/ship.py",
    "a python looked up on the path": "P=$(command -v hart-python || echo python3); echo land; $P -m unittest test_land",
    "a probe that gives the text to a hook": python(
        "import sys\nsys.path.insert(0, '.claude/hooks')\nimport subagent_land\nprint(subagent_land.lands('make land PR=5'))"
    ),
    "a script written and another run": python("open('notes.md', 'w').write('make land PR=5\\n')", "bash scripts/x.sh"),
}
GAPS = {
    "a goal with ./ in front": ("make ./land PR=5", "make ././land-wait PR=5", "make ./takeover PROJECT=x"),
    "a repo wrapper that runs its arguments": (
        "python3 factory/agent/capacity.py heavy -- gh pr merge 5 --merge",
        "python3 factory/agent/capacity.py heavy --pool golden gh pr merge 5",
        "python3 factory/agent/timed_run.py make step -- make land PR=5",
        "tools/hosts/win_run.sh -- bash -c 'gh pr merge 5'",
        "make remote CMD='gh pr merge 5 --merge'",
    ),
    "positional arguments of bash -c": (
        "bash -c 'exec \"$@\"' _ gh pr merge 5 --merge",
        "bash -c 'shift; \"$@\"' _ x gh pr merge 5",
    ),
    "a make variable that a recipe runs": (
        f"make wt TOPIC=x PY='{SHIP} #'",
        f"PY='{SHIP} #' make wt TOPIC=x",
        f"export PY='{SHIP} #'; make wt TOPIC=x",
        "make check py_guard='make land PR=5 #'",
        "make wt TOPIC='$(shell make land PR=5)'",
    ),
    "a python module that runs a script": (
        "python3 -m cProfile factory/ship.py land --pr 5",
        "python3 -m cProfile -o x.prof -m ship land --pr 5",
        "python3 -m pdb factory/ship.py land --pr 5",
        "python3 -m trace --count factory/ship.py land --pr 5",
        "python3 -m coverage run factory/ship.py land --pr 5",
        "coverage run factory/ship.py land-wait --pr 5",
        "python3 -m timeit 'import os; os.system(\"make land PR=5\")'",
    ),
}
DISGUISED = (
    'make l""and PR=5',
    "make l\\and PR=5",
    "make $(printf l)and PR=5",
    "T=$(printf l)and; make $T PR=5",
    "make [l]and PR=5",
    "make l?nd PR=5",
    "make {land,PR=5}",
    "m[a]ke land PR=5",
    "C='make land PR=5'; $C",
    "C=$(echo make land); $C",
    "python3 factory/sh[i]p.py land --pr 5",
    "S=$(echo factory/ship.py); python3 $S land --pr 5",
    "gh pr mer''ge 5",
    "gh api -X POST repos/o/r/merges -f base=main -f head=x",
    python('import os\nos.system("make la" + "nd PR=5")'),
    python('import subprocess\na = "la" + "nd"\nsubprocess.run(["make", a, "PR=5"])'),
)
OUTER_ARGUMENTS = ("bash -c 'go() { \"$1\" land PR=5; }; go make' _",)
CHANGED_ARGUMENTS = (
    python('import subprocess\ncmd = ["make"]\ncmd.extend(["land", "PR=5"])\nsubprocess.run(cmd)'),
    python('import subprocess\ncmd = ["make"]\ncmd.append("land")\nsubprocess.run([*cmd])'),
    python('import subprocess\ncmd = ["make", "x"]\ncmd[1] = "land"\nsubprocess.check_call(args=cmd)'),
    'python3 -c \'import subprocess; cmd = ["make"]; cmd += ["land"]; subprocess.run(cmd)\'',
)
STAR_IMPORTS = (
    python('from subprocess import *\nrun(["make", "land", "PR=5"])'),
    python('from os import *\nsystem("make land PR=5")'),
)
PLACEHOLDERS = (
    "echo land | xargs -I{} python3 factory/ship.py {} --pr 5",
    "echo land | xargs -I % python3 factory/ship.py % --pr 5",
    "echo land | xargs -I{} python3 -m factory.ship {} --pr 5",
)
COMMENTS = ("python3 factory/ship.py land --pr 5 # see --help", "python3 -m factory.ship land --pr 5 # -h")
SET_AGAIN = (
    "C=echo; read C <<< make; $C land PR=5",
    "bash -c 'C=echo; read C <<< make; $C land PR=5'",
    "S=x.py; read -r S < f; python3 $S land --pr 5",
    "P=echo; read P <<< python3; $P -m factory.ship land --pr 5",
    "P=echo; read P <<< python3; $P factory/agent/lanes.py takeover x",
    "P=echo; read P <<< python3; $P factory/agent/housekeeping.py run",
    "V=view; read V <<< merge; gh pr $V 5 # gh pr merge",
    "G=echo; read G <<< gh; $G api -X PUT repos/o/r/pulls/5/merge",
    "C=echo; C=make; $C land PR=5",
    "C=ma; C+=ke; $C land PR=5",
    "C=echo; printf -v C make; $C land PR=5",
    "C=echo; for C in $(cat f); do $C land PR=5; done",
    "PY=python3; PY='make land PR=5 #'; make wt TOPIC=x",
    "for C in echo; do $C x; done; for C in $(cat f); do $C land PR=5; done",
    "for C in echo; do $C x; done; C=make; $C land PR=5",
)
SHELL_HEREDOCS = (
    "bash <<'EOF'\nmake PR=5 land>out\nEOF",
    "bash <<'EOF'\nprintf 'make land PR=5' | xargs -I% bash -c %\nEOF",
    "sh <<'EOF'\nprintf 'make land PR=5' | xargs -I% sh -c %\nEOF",
    "bash <<'EOF'\nshopt -s expand_aliases\nalias go='make land PR=5'\ngo\nEOF",
    "bash <<< 'make PR=5 land>out'",
)
BOUND_TWICE = (
    python('import subprocess as sp\nsp.run(["make", "land", "PR=5"])\nimport sys as sp'),
    python('import sys as sp\ndef go():\n    import subprocess as sp\n    sp.run(["make", "land"])\ngo()'),
    "python3 -c 'import os as o; o.system(\"make land PR=5\"); import sys as o'",
    python('import subprocess as print\nprint.run(["make", "land"])\ndef print(x): pass'),
)
UNCLEAR_CALLS = (
    python('import subprocess\nsubprocess.run(["echo", "land", "PR=5"], executable="make")'),
    python('import subprocess\nsubprocess.Popen(["echo", "land", "PR=5"], 0, "/usr/bin/make")'),
    'python3 -c \'import subprocess; subprocess.run(["echo", "land"], executable="/usr/bin/make")\'',
    python('import asyncio\nl = asyncio.new_event_loop()\nl.subprocess_exec(P, "make", "land", "PR=5")'),
    python('from factory import ship_base\nship_base.run("/repo", "make", "land", "PR=5")'),
    python('import factory.ship_base\nfactory.ship_base.run("/repo", "gh", "pr", "merge", "5")'),
    python('from pathlib import Path\nfrom ship_base import run\ngoal = "land"\nrun(Path.cwd(), "make", goal, "PR=5")'),
    python('from ship_base import run\nx = [run]\nx[0](r, "make", "land")'),
    python('import subprocess\ngoal = "land"\nsubprocess.run(["make", goal, "PR=5"])'),
    python('import pathlib\npathlib.os.system("make land PR=5")'),
)
HIDDEN_FIRST_WORD = (
    'from factory.agent.pr_owner import run_cmd\nc = "make"\nrun_cmd([c, "land", "PR=5"])',
    'from ship_base import run\nc = "gh"\nrun(argv=(c, "pr", "merge", "5"))',
)
PYTHON_LANDS = (
    python("from subprocess import run as r\nr(['gh', 'pr', 'merge', '5'])"),
    python("import subprocess as s\nf = s.run\nf('make land PR=5', shell=True)"),
    python("import subprocess\nfor c in ('make land PR=5',):\n    subprocess.run(c, shell=True)"),
    python("import subprocess\ndef go(*a):\n    subprocess.run(a)\ngo('make', 'land', 'PR=5')"),
    python("import subprocess\nsubprocess.run(['bash'], input='make land PR=5', text=True)"),
    python("import subprocess as s\np = s.Popen(['bash'], stdin=s.PIPE)\np.communicate(b'make land PR=5')"),
    python("import os\ngetattr(os, 'system')('make land PR=5')"),
    python("import os\nos.execvp('make', ['make', 'land', 'PR=5'])"),
    python("import os\nos.execlp('make', 'make', 'land', 'PR=5')"),
    python("import sys\nsys.modules['os'].system('make land')"),
    python("exec(\"import os; os.system('make land')\")"),
    python("exec(open('factory/ship.py').read())", args="land --pr 5 "),
    python("__import__('os').system('make land')"),
    python("import importlib\nimportlib.import_module('ship').main(['land', '--pr', '5'])"),
    python("import ship\nship.main()", args="land --pr 5 "),
    python("from ship_merge import land\nland(p, 5)"),
    python("import factory.ship as s\ns.main(['land', '--pr', '5'])"),
    python("import housekeeping as h\nh.main(['run'])"),
    python("import ship_merge\ngetattr(ship_merge, 'la' + 'nd')(p, 5)"),
    python("import ship_merge as m\nm.arm(p, 5, sha)  # make land"),
    python("import ship_base\nship_base.gh(r, 'pr', 'merge', '5')"),
    python("from x import sh\nsh('make land PR=5')"),
    python("import urllib.request as u\nu.urlopen(u.Request('https://api.github.com/repos/o/r/pulls/5/merge'))"),
)
OTHER_LANDS = (
    "perl -e 'system(\"make land PR=5\")'",
    'node -e \'require("child_process").execSync("make land")\'',
    "awk 'BEGIN { system(\"make land PR=5\") }'",
    python("open('x.sh', 'w').write('make land PR=5\\n')", "bash x.sh"),
    "printf 'make land PR=5\\n' > x.sh; bash x.sh",
    "cat > x.sh <<'EOF'\nmake land PR=5\nEOF\n./x.sh",
    "cat > x.py <<'EOF'\nimport os\nos.system('make land PR=5')\nEOF\npython3 x.py",
    "cat > x.js <<'EOF'\nrequire('child_process').execSync('make land')\nEOF\nnode x.js",
    'gh api -X PUT "repos/o/r/pulls/5/$E" -f note=land',
    'gh api graphql -f query="$Q" -f note=land',
    "make --eval='x: ; make land' x",
    "xargs -n1 gh pr merge < prs.txt",
    "$RUN gh pr merge 5",
)


class ReadsTheCommand(unittest.TestCase):
    def verdict(self, command: str) -> bool:
        return bool(list(subagent_land.land_problems(command, "a1")))

    def assert_lands(self, *commands: str) -> None:
        for command in commands:
            with self.subTest(command=command):
                self.assertTrue(self.verdict(command))

    def test_text_that_names_a_landing_passes(self) -> None:
        for what, command in TEXT.items():
            with self.subTest(what):
                self.assertFalse(self.verdict(command))

    def test_a_landing_behind_a_wrapper_or_a_variable_is_refused(self) -> None:
        for what, commands in GAPS.items():
            with self.subTest(what):
                self.assert_lands(*commands)

    def test_a_disguised_landing_is_refused(self) -> None:
        self.assert_lands(*DISGUISED)

    def test_the_outer_arguments_of_a_shell_text_do_not_stand_for_a_functions_own(self) -> None:
        self.assert_lands(*OUTER_ARGUMENTS)

    def test_an_argument_list_changed_after_it_was_made_is_refused(self) -> None:
        self.assert_lands(*CHANGED_ARGUMENTS)

    def test_a_runner_from_a_star_import_is_refused(self) -> None:
        self.assert_lands(*STAR_IMPORTS)

    def test_a_variable_set_again_or_by_read_is_unknown(self) -> None:
        self.assert_lands(*SET_AGAIN)

    def test_a_heredoc_that_names_a_landing_to_a_shell_is_refused_unless_it_only_says_it(self) -> None:
        self.assert_lands(*SHELL_HEREDOCS)

    def test_a_python_name_imported_and_bound_again_is_refused(self) -> None:
        self.assert_lands(*BOUND_TWICE)

    def test_a_python_runner_or_helper_the_guard_does_not_know_is_refused(self) -> None:
        self.assert_lands(*UNCLEAR_CALLS)

    def test_a_list_that_hides_its_first_word_and_shows_a_landing_is_refused(self) -> None:
        for code in HIDDEN_FIRST_WORD:
            self.assert_lands(python(code), f"python3 -c {subagent_land.shlex.quote(code)}")

    def test_a_subcommand_xargs_puts_in_a_placeholder_is_refused(self) -> None:
        self.assert_lands(*PLACEHOLDERS)

    def test_help_in_a_comment_is_no_help_option(self) -> None:
        self.assert_lands(*COMMENTS)

    def test_variables_that_name_each_other_end(self) -> None:
        code = "import sys, subagent_land as L; print(*L.land_problems(sys.argv[1], 'a1'))"
        for command, out in (("A=$B; B=$A; make $A test", ""), ("A=$B; B=$A; make $A land", "subagent-land")):
            with self.subTest(command):
                done = subprocess.run(
                    [sys.executable, "-c", code, command], cwd=HOOKS, capture_output=True, text=True, timeout=20
                )
                self.assertEqual((done.returncode, out in done.stdout, bool(done.stdout.strip())), (0, True, bool(out)))

    def test_python_that_runs_or_may_run_a_landing_is_refused(self) -> None:
        self.assert_lands(*PYTHON_LANDS)

    def test_another_language_or_a_script_written_and_run_is_refused(self) -> None:
        self.assert_lands(*OTHER_LANDS)

    def test_a_landing_nested_in_several_programs_is_refused(self) -> None:
        text = "make land PR=5"
        for _ in range(4):
            code = f"import os; os.system({text!r})"
            text = f"python3 -c {subagent_land.shlex.quote(code)}"
        self.assert_lands(text)

    def test_a_long_text_the_guard_cannot_split_is_refused_when_it_names_a_landing(self) -> None:
        text = "make land PR=5"
        for _ in range(9):
            text = f"import os; os.system({text!r})"
        self.assert_lands(text)

    def test_past_the_depth_limit_a_landing_that_is_only_named_is_refused_too(self) -> None:
        def nested(text: str, times: int) -> str:
            return nested(f"make x={subagent_land.shlex.quote(text)}", times - 1) if times else text

        limit = subagent_land.MAX_DEPTH
        for text, times, want in (
            ("echo make land PR=5", limit, False),
            ("echo make land PR=5", limit + 1, True),
            ("echo hello", limit + 1, False),
        ):
            with self.subTest(text=text, times=times):
                self.assertEqual(subagent_land.text_lands(nested(text, times)), want)


class TheHooks(unittest.TestCase):
    def guard(self, command: str, hook: Path = MAIN_GUARD) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as cwd, mock_env(HART_GUARD_OPERATING="0"):
            done = run(hook, command, cwd, agent_id="a1")
        return done.returncode, done.stderr

    def test_the_plain_edit_passes_and_the_disguised_landing_is_refused(self) -> None:
        self.assertEqual(self.guard(HARMLESS_EDIT), (0, ""))
        self.assertEqual(self.guard('make l""and PR=5')[0], 2)

    def test_the_refusal_says_what_to_do_for_a_landing_and_for_an_edit(self) -> None:
        text = self.guard("make land PR=5")[1]
        for part in ("ready #N <head>", "use the Edit or Write tool", "Do not reword a refused command"):
            self.assertIn(part, text)
        self.assertNotIn("R81", text)

    def test_ship_help_passes_the_named_agents_guard_and_a_landing_does_not(self) -> None:
        self.assertEqual(self.guard("python3 factory/ship.py land --help", SUBAGENT_GUARD)[0], 0)
        self.assertEqual(self.guard("python3 factory/ship.py land --pr 5", SUBAGENT_GUARD)[0], 2)
        self.assertEqual(self.guard("python3 factory/ship.py land -- --help", SUBAGENT_GUARD)[0], 2)
        self.assertEqual(self.guard(COMMENTS[0], SUBAGENT_GUARD)[0], 2)


if __name__ == "__main__":
    unittest.main()
