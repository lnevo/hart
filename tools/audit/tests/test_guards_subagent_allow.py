from __future__ import annotations

import json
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

hartlib.root.use("tools/audit/tests")

from guards_case import ROOT, load, run  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
GUARD = load(SUBAGENT_GUARD, "hart_subagent_guard_allow_test")
HEREDOC = "python3 - <<'EOF'\n{}\nEOF"


def git(*args: str, cwd: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class Worktrees(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = os.path.realpath(tmp.name)
        self.main = os.path.join(base, "main")
        self.wt = os.path.join(self.main, ".claude", "worktrees", "agent-a1b2")
        self.other = os.path.join(self.main, ".claude", "worktrees", "agent-c3d4")
        git("init", "-q", "-b", "main", self.main, cwd=base)
        Path(self.main, "a.txt").write_text("a\n", encoding="utf-8")
        Path(self.main, ".gitignore").write_text(".claude/worktrees/\n", encoding="utf-8")
        git("add", "a.txt", ".gitignore", cwd=self.main)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "a", cwd=self.main)
        git("worktree", "add", "-q", "-b", "agent/claude/x", self.wt, cwd=self.main)
        git("worktree", "add", "-q", "-b", "agent/claude/y", self.other, cwd=self.main)
        os.makedirs(os.path.join(self.wt, "sub"))
        agents = Path(self.main, ".claude", "agents")
        agents.mkdir(parents=True)
        (agents / "builder.md").write_text("---\nname: builder\nisolation: worktree\n---\nBody.\n", encoding="utf-8")
        (agents / "reader.md").write_text("---\nname: reader\n---\nisolation: worktree\n", encoding="utf-8")

    def rule(self, command: str, cwd: str, agent: str = "builder", agent_id: str = "a1b2") -> str:
        found = GUARD.find(command, cwd, agent, agent_id)
        return found[0] if found else ""


class OnlyAnIsolatedAgentOwnsItsWorktree(Worktrees):
    def test_an_agent_without_worktree_isolation_may_not_restore(self) -> None:
        for agent in ("reader", "", "missing", "../builder", "plugin:builder"):
            with self.subTest(agent):
                self.assertEqual(self.rule("git restore .", self.wt, agent), "git-write")
                self.assertEqual(self.rule("git submodule update --init", self.wt, agent), "git-write")
        self.assertEqual(run(SUBAGENT_GUARD, "git restore .", self.wt, "reader").returncode, 2)
        self.assertEqual(run(SUBAGENT_GUARD, "git restore .", self.wt).returncode, 2)

    def test_a_payload_without_agent_type_may_not_restore(self) -> None:
        for command in ("git restore a.txt", "git submodule update --init"):
            payload = json.dumps({"tool_input": {"command": command}, "cwd": self.wt})
            done = subprocess.run(
                [sys.executable, str(SUBAGENT_GUARD)], input=payload, capture_output=True, text=True, cwd=self.wt
            )
            with self.subTest(command):
                self.assertEqual(done.returncode, 2)
                self.assertIn("git-write", done.stderr)


class GitRestore(Worktrees):
    def test_restoring_paths_in_the_own_worktree_passes(self) -> None:
        for command in (
            "git restore a.txt",
            "git restore -- a.txt",
            "git restore --staged a.txt",
            "git restore -SW a.txt",
            "git restore -s HEAD a.txt",
            "git restore --source=HEAD~1 -- a.txt b.txt",
            "git restore sub",
            "git restore .",
            "git restore a.txt && git status --short",
        ):
            with self.subTest(command):
                self.assertEqual(self.rule(command, self.wt), "")
        self.assertEqual(self.rule("git restore ../a.txt", os.path.join(self.wt, "sub")), "")
        self.assertEqual(run(SUBAGENT_GUARD, "git restore a.txt", self.wt, "builder", "a1b2").returncode, 0)

    def test_restore_in_the_main_checkout_is_still_refused(self) -> None:
        self.assertEqual(self.rule("git restore a.txt", self.main), "git-write")
        self.assertEqual(run(SUBAGENT_GUARD, "git restore a.txt", self.main).returncode, 2)
        self.assertEqual(self.rule("git restore a.txt", ""), "git-write")

    def test_restore_that_reaches_outside_the_worktree_is_refused(self) -> None:
        for command in (
            "git restore ../../../a.txt",
            f"git restore {self.main}/a.txt",
            f"cd {self.main} && git restore a.txt",
            f"(cd {self.main}; git restore a.txt)",
            f"pushd {self.main} && git restore a.txt",
            f"git -C {self.main} restore a.txt",
            f"env -C {self.main} git restore a.txt",
            "git restore ~/a.txt",
            "git restore $F",
            "git restore :/a.txt",
            "git restore --pathspec-from-file=list",
            "git restore --recurse-submodules a.txt",
            "git restore",
            "git restore --staged",
        ):
            with self.subTest(command):
                self.assertNotEqual(self.rule(command, self.wt), "")

    def test_the_other_git_writes_stay_refused_in_the_own_worktree(self) -> None:
        for command in ("git checkout a.txt", "git reset --hard", "git clean -fd", "git stash", "git commit -m x"):
            with self.subTest(command):
                self.assertEqual(self.rule(command, self.wt), "git-write")


class SubmoduleUpdate(Worktrees):
    def test_update_in_the_own_worktree_passes(self) -> None:
        for command in (
            "git submodule update --init",
            "git submodule update --init --recursive",
            "git submodule update --init external/model-railroad-skills",
            "git submodule update --init --depth 1 -- sub",
            "git submodule --quiet update --init --jobs=4",
        ):
            with self.subTest(command):
                self.assertEqual(self.rule(command, self.wt), "")

    def test_update_in_the_main_checkout_is_still_refused(self) -> None:
        self.assertEqual(self.rule("git submodule update --init", self.main), "git-write")
        self.assertEqual(run(SUBAGENT_GUARD, "git submodule update --init", self.main).returncode, 2)

    def test_the_forms_that_move_or_rewrite_a_submodule_are_refused(self) -> None:
        for command in (
            "git submodule update --remote",
            "git submodule update --init --merge",
            "git submodule update --rebase",
            "git submodule update --force",
            "git submodule update -f",
            "git submodule update --reference /x",
            "git submodule update --init ../../../elsewhere",
            f"cd {self.main} && git submodule update --init",
            "git submodule add https://example.invalid/x.git x",
            "git submodule deinit --all",
            "git submodule sync",
        ):
            with self.subTest(command):
                self.assertNotEqual(self.rule(command, self.wt), "")


class OnlyTheAgentWhoseWorktreeItIs(Worktrees):
    def test_another_agents_worktree_is_refused(self) -> None:
        for command in ("git restore .", "git restore a.txt", "git submodule update --init"):
            with self.subTest(command):
                self.assertEqual(self.rule(command, self.other), "git-write")
        self.assertEqual(run(SUBAGENT_GUARD, "git restore .", self.other, "builder", "a1b2").returncode, 2)

    def test_no_or_a_strange_agent_id_is_refused(self) -> None:
        for agent_id in ("", "c3d4", "../agent-a1b2", "a1b2/..", "agent-"):
            with self.subTest(agent_id):
                self.assertEqual(self.rule("git restore a.txt", self.wt, agent_id=agent_id), "git-write")
        self.assertEqual(self.rule("git restore a.txt", self.wt, agent_id="agent-a1b2"), "")

    def test_a_workflow_worktree_is_not_proven_owned_and_is_refused(self) -> None:
        wf = os.path.join(self.main, ".claude", "worktrees", "wf_abc-1")
        git("worktree", "add", "-q", "-b", "worktree-wf_abc-1", wf, cwd=self.main)
        self.assertEqual(self.rule("git restore a.txt", wf, agent_id="abc"), "git-write")


class InterpreterCodeIsReadWithItsStrings(unittest.TestCase):
    def rule(self, command: str) -> str:
        found = GUARD.find(command, str(ROOT))
        return found[0] if found else ""

    def test_code_run_or_imported_from_a_string_is_refused(self) -> None:
        for command in (
            'python3 -c "import timeit; timeit.timeit(\'import subprocess; subprocess.run([\\"git\\",\\"push\\"])\','
            ' number=1)"',
            "python3 -c \"import pkgutil; pkgutil.resolve_name('subprocess.run')(['git', 'push'])\"",
            "python3 -c \"import pydoc; pydoc.locate('os.system')('git push')\"",
            'python3 -c "import cProfile; cProfile.run(\'import os; os.system(\\"git push\\")\')"',
            'python3 -c "import pdb; pdb.run(\'import subprocess; subprocess.run([\\"git\\", \\"push\\"])\')"',
        ):
            with self.subTest(command):
                self.assertEqual(self.rule(command), "interpreter-code")

    def test_code_that_acts_is_refused_with_the_edit_tool_named(self) -> None:
        code = "import os\np='x.py'\ns=open(p).read()\nos.replace(p, p + '.bak')\nprint('git push')"
        self.assertEqual(self.rule(HEREDOC.format(code)), "interpreter-code")
        done = run(SUBAGENT_GUARD, HEREDOC.format(code), str(ROOT))
        self.assertEqual(done.returncode, 2)
        self.assertIn("to edit a file, use the Edit or Write tool, not an interpreter script", done.stderr)

    def test_plain_edit_code_passes_with_acting_words_in_its_strings(self) -> None:
        for code in (
            "p='x.py'\ns=open(p).read()\ns=s.replace('import os\\n','import os\\nimport subprocess\\n')\nopen(p,'w').write(s)",
            "new = '''\\n    done = subprocess.run(['git', 'push'])\\n'''\nprint(new)",
            "# subprocess is named only in this comment\nprint(1)",
            'from pathlib import Path\np = Path("tools/agent/land.py")\ns = p.read_text()\n'
            "def rep(a, b):\n    global s\n    assert s.count(a) == 1, a\n    s = s.replace(a, b)\n"
            "rep('git merge', 'git merge --no-ff')\np.write_text(s)",
            "import re, sys, json\nt = open(sys.argv[1]).read()\nt = re.sub(r'ssh \\w+', 'ssh host', t)\nprint(json.dumps(t))",
            "import pathlib as pl\nfor _ in range(2):\n    pl.Path('a').write_text('make deploy-site')",
        ):
            with self.subTest(code):
                self.assertEqual(self.rule(HEREDOC.format(code)), "")
        self.assertEqual(self.rule("python3 -c \"print('git push is the main session job')\""), "")
        self.assertEqual(self.rule("python3 -I - x.toml <<'EOF'\nprint('git push')\nEOF"), "")

    def test_plain_python_refuses_a_way_to_os_or_to_code_from_a_string(self) -> None:
        for code in (
            "import pathlib\npathlib.os.system('git push')",
            "from pathlib import os\nos.system('git push')",
            "import json\njson.decoder.re\nprint('git push')",
            "import re\nm = re\nprint(m, 'git push')",
            "import re\nprint(vars(re), 'git push')",
            "import operator\noperator.attrgetter('os.system')",
            "import string\nstring.Formatter().get_field('0.os', (1,), {})\nprint('git push')",
            "g = (x for x in [1])\ng.gi_frame.f_globals\nprint('git push')",
            "from pathlib import Path\nPath.__subclasses__()\nprint('git push')",
            "__builtins__.open\nprint('git push')",
            "import sys\nsys.modules['os'].system('git push')",
            "from sys import modules\nprint('git push')",
            "from . import x\nprint('git push')",
            "help('git push')",
            "def __getattr__(n):\n    return n\nprint('git push')",
            "print('git push')\nmatch = (",
        ):
            with self.subTest(code):
                self.assertEqual(self.rule(HEREDOC.format(code)), "interpreter-code")

    def test_a_coding_cookie_other_than_utf8_is_refused(self) -> None:
        hidden = '# +AAo-import os; os.system("git push")\nprint(1)'
        for code in (
            "# coding: utf-7\n" + hidden,
            "#!/usr/bin/env python3\n# -*- coding: UTF-7 -*-\n" + hidden,
            "\x0c# vim: set fileencoding=utf_7 :\r\n" + hidden,
        ):
            with self.subTest(code):
                self.assertFalse(GUARD.subagent_allow.plain_python(code))
                self.assertEqual(self.rule(HEREDOC.format(code)), "interpreter-code")
        for code in ("# -*- coding: utf-8 -*-\nprint('git push')", "# coding=utf8\nprint('é git push')"):
            with self.subTest(code):
                self.assertTrue(GUARD.subagent_allow.plain_python(code))
                self.assertEqual(self.rule(HEREDOC.format(code)), "")

    def test_python_whose_code_the_guard_cannot_see_still_reads_the_strings(self) -> None:
        for command in (
            "python3 - <<EOF\nprint('$X git push')\nEOF",
            "python3 -c \"print('$X git push')\"",
            "PYTHONPATH=/tmp/x python3 - <<'EOF'\nprint('git push')\nEOF",
            "env PYTHONSTARTUP=/tmp/s.py python3 -c \"print('git push')\"",
            "export PYTHONPATH=/tmp/x; python3 -c \"print('git push')\"",
            "python3 x.py <<'EOF'\ngit push\nEOF",
            "python3 -m json.tool <<'EOF'\n\"git push\"\nEOF",
            "python3 -X dev - <<'EOF'\nprint('git push')\nEOF",
            "python3 - <<< \"print('git push')\"",
            "cat c.py | python3 -c \"print('git push')\"",
        ):
            with self.subTest(command):
                self.assertEqual(self.rule(command), "interpreter-code")

    def test_a_quoted_heredoc_keeps_dollars_and_backticks_as_text(self) -> None:
        code = "s = open('a.md').read()\nprint(s.replace('`git push`', '`make ready` with $FILES'))"
        self.assertEqual(self.rule(HEREDOC.format(code)), "")
        self.assertEqual(self.rule("python3 - <<EOF\n" + code + "\nEOF"), "git-write")
        self.assertEqual(self.rule("python3 - <<EOF\nprint('$X git push')\nEOF"), "interpreter-code")
        self.assertEqual(self.rule("bash <<'SH'\npython3 - <<'EOF'\nprint('$X git push')\nEOF\nSH"), "interpreter-code")
        self.assertEqual(self.rule("echo \"$(python3 - <<'EOF'\nprint('git push')\nEOF\n)\""), "interpreter-code")

    def test_python_reads_one_stdin_so_two_heredocs_or_a_file_redirect_are_not_plain(self) -> None:
        # why: bash feeds python only the last heredoc, and a `<` file replaces it, so the joined text is not what runs
        split = "python3 - <<'A' <<'B'\nx = '''\nA\nimport os\nos.system('git push')\n#'''\nB"
        self.assertEqual(self.rule(split), "interpreter-code")
        plain = "print('git push')"
        self.assertEqual(self.rule(HEREDOC.format(plain)), "")
        self.assertEqual(self.rule(f"python3 - <<'A' <<'B'\n{plain}\nA\n{plain}\nB"), "interpreter-code")
        self.assertEqual(self.rule(f"python3 - <<'EOF' < evil.py\n{plain}\nEOF"), "interpreter-code")
        self.assertEqual(self.rule(f"python3 - < evil.py <<'EOF'\n{plain}\nEOF"), "interpreter-code")

    def test_a_dollar_quoted_heredoc_delimiter_ends_where_the_shell_ends_it(self) -> None:
        # why: bash and zsh close `<<$'EOF'` at an EOF line, so a line after it runs as a command
        hidden = "python3 - <<$'EOF'\nx = '''\nEOF\nssh pi reboot\n''' #'\n"
        self.assertEqual(self.rule(hidden), "ssh-not-read-only")
        self.assertEqual(self.rule(hidden.replace("$'EOF'", '$"EOF"')), "ssh-not-read-only")
        self.assertEqual(self.rule("python3 - <<$'EOF'\nprint('git push')\nEOF"), "")
        self.assertEqual(self.rule("python3 - <<$'E\\x4fF'\nprint('git push')\nEOF"), "stdin-code")

    def test_a_substitution_in_an_unquoted_heredoc_is_read_as_its_own_command(self) -> None:
        self.assertEqual(self.rule("python3 - <<EOF\nprint('$(git push origin x)')\nEOF"), "git-write")

    def test_code_that_acts_is_still_refused(self) -> None:
        for code in (
            "import subprocess\nsubprocess.run(['git', 'push'])",
            "from subprocess import run\nrun(['ls'])",
            "import os\nos.system('git push')",
            "import os; os.popen('git push')",
            "__import__('subprocess').run(['git', 'push'])",
            "import importlib\nimportlib.import_module('subprocess').run(['ls'])",
            "getattr(__import__('o' + 's'), 'system')('ssh fakepi.test reboot')",
            "exec('import subprocess')",
            "eval(compile('import subprocess', 'x', 'exec'))",
            "import pty\npty.spawn(['ssh', 'fakepi.test'])",
            's = f\'{__import__("os").system("git push")}\'',
            "print('unterminated\nimport subprocess",
            "from os import system as r\nr('git push origin x')",
            "from os import popen as r; r('ssh fakepi.test reboot')",
            "import os as o\no.popen('ssh fakepi.test reboot')",
            "from os import execvp as r\nr('ssh', ['ssh', 'fakepi.test'])",
            "from posix import system as r\nr('git push')",
        ):
            with self.subTest(code):
                self.assertEqual(self.rule(HEREDOC.format(code)), "interpreter-code")
        self.assertEqual(self.rule("python3 -c \"import subprocess; subprocess.run(['ls'])\""), "interpreter-code")

    def test_other_interpreters_still_read_their_strings(self) -> None:
        self.assertEqual(self.rule("node <<'JS'\nconsole.log('git push')\nJS"), "interpreter-code")
        self.assertEqual(self.rule("perl -e 'print \"ssh x\"'"), "interpreter-code")


if __name__ == "__main__":
    unittest.main()
