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

hartlib.root.use("factory/audit/tests")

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

    def test_checkout_of_paths_after_a_separator_passes_like_restore(self) -> None:
        for command in (
            "git checkout -- a.txt",
            "git checkout -q -- a.txt b.txt",
            "git checkout HEAD -- a.txt",
            "git checkout origin/main -- a.txt",
            "git checkout --theirs -- a.txt",
            "git checkout -- . && git status --short",
        ):
            with self.subTest(command):
                self.assertEqual(self.rule(command, self.wt), "")
        self.assertEqual(run(SUBAGENT_GUARD, "git checkout -- a.txt", self.wt, "builder", "a1b2").returncode, 0)

    def test_checkout_that_could_switch_or_reach_out_is_refused(self) -> None:
        for command in (
            "git checkout a.txt",
            "git checkout main",
            "git checkout --theirs a.txt",
            "git checkout -b x -- a.txt",
            "git checkout -B x --",
            "git checkout -f HEAD -- a.txt",
            "git checkout HEAD main -- a.txt",
            "git checkout -- ../../../a.txt",
            f"git checkout -- {self.main}/a.txt",
            "git checkout --",
            "git checkout $R -- a.txt",
        ):
            with self.subTest(command):
                self.assertNotEqual(self.rule(command, self.wt), "")
        self.assertEqual(self.rule("git checkout -- a.txt", self.main), "git-write")
        self.assertEqual(self.rule("git checkout -- a.txt", self.other), "git-write")

    def test_a_leading_cd_even_into_the_own_worktree_is_refused(self) -> None:
        sub = os.path.join(self.wt, "sub")
        for command in (
            f"cd {self.wt} && git restore a.txt",
            f"cd {self.wt}; git checkout -- a.txt",
            f"cd {sub} && git restore ../a.txt",
            "cd ./sub && git restore ../a.txt",
            "cd . && git restore a.txt",
        ):
            with self.subTest(command):
                self.assertEqual(self.rule(command, self.wt), "git-write")

    def test_a_cd_through_a_symlink_and_dot_dot_is_refused(self) -> None:
        # why: the shell's cd is logical, so ./l/.. is the worktree and ../x leaves it; realpath would give sub
        os.makedirs(os.path.join(self.wt, "sub", "deep"))
        os.symlink(os.path.join(self.wt, "sub", "deep"), os.path.join(self.wt, "l"))
        for command in ("cd ./l/.. && git restore ../x", "cd l/.. && git checkout -- ../x"):
            with self.subTest(command):
                self.assertEqual(self.rule(command, self.wt), "git-write")

    def test_a_cd_anywhere_else_is_refused(self) -> None:
        for command in (
            f"cd {self.main} && git restore a.txt",
            f"cd {self.other} && git checkout -- a.txt",
            f"cd {self.wt} && cd {self.main} && git restore a.txt",
            f"cd {self.wt} && git -C {self.main} restore a.txt",
            f"cd {self.wt} && (cd {self.main}; git restore a.txt)",
            "cd .. && git restore a.txt",
            "cd $HOME && git restore a.txt",
            f"ls; cd {self.wt} && git restore a.txt",
            f"cd {self.wt} && git restore ../../../a.txt",
        ):
            with self.subTest(command):
                self.assertNotEqual(self.rule(command, self.wt), "")

    def test_a_quoted_escaped_wrapped_or_nested_cd_after_the_leading_cd_is_refused(self) -> None:
        w, m, o = self.wt, self.main, self.other
        for command in (
            f"cd {w} && \\cd {m} && git restore a.txt",
            f"cd {w} && 'cd' {m} && git checkout -- a.txt",
            f'cd {w} && "cd" {m} && git restore a.txt',
            f"cd {w} && c\\d {m} && git restore a.txt",
            f"cd {w} && builtin cd {m} && git restore a.txt",
            f"cd {w} && command cd {o} && git checkout -- a.txt",
            f"cd {w} && exec cd {m}; git restore a.txt",
            f"cd {w} && eval cd {m}; git restore a.txt",
            f"cd {w} && pushd {m} && git restore a.txt",
            f"cd {w} && pushd {m} && popd && git restore a.txt",
            f"cd {w} && echo $(cd {m}) && git restore a.txt",
            f"cd {w} && echo `cd {m}` && git restore a.txt",
            f"cd {w} && (\\cd {m}; git restore a.txt)",
            f"cd {w} && {{ 'cd' {m}; git restore a.txt; }}",
            f"cd {w} && x=cd; $x {m} && git restore a.txt",
            f"cd {w} && {m} && git restore a.txt",
            f"cd {w} && echo 'unclosed && git restore a.txt",
            f"cd {w} && chdir {m} && git restore a.txt",
            f"cd {w} && 'chdir' {m} && git checkout -- a.txt",
            f"cd {w} && ~ && git restore a.txt",
            f"cd {w} && ~/x && git checkout -- a.txt",
        ):
            with self.subTest(command):
                self.assertNotEqual(self.rule(command, self.wt), "")

    def test_a_quoted_or_escaped_cd_without_a_leading_cd_is_refused(self) -> None:
        for command in (
            f"\\cd {self.main} && git restore a.txt",
            f"'cd' {self.main} && git checkout -- a.txt",
            f'"cd" {self.other} && git restore a.txt',
            f"builtin cd {self.main} && git restore a.txt",
            f"command cd {self.main} && git restore a.txt",
            f"pushd {self.main}; git checkout -- a.txt",
            f"chdir {self.main} && git restore a.txt",
            f"builtin chdir {self.main}; git checkout -- a.txt",
            "~ && git restore a.txt",
            "~/hart && git restore a.txt",
            f"echo $(cd {self.main}); git restore a.txt",
            f"(\\cd {self.main}; git restore a.txt)",
        ):
            with self.subTest(command):
                self.assertEqual(self.rule(command, self.wt), "git-write")

    def test_a_cd_word_the_shell_reads_as_an_option_or_through_cdpath_is_refused(self) -> None:
        for name in ("-P", "-L", "-2", "+1", "sub"):
            os.makedirs(os.path.join(self.wt, name), exist_ok=True)
        for command in (
            "cd -P && git restore a.txt",
            "cd -L && git restore a.txt",
            "cd -2 && git checkout -- a.txt",
            "cd +1 && git restore a.txt",
            "cd - && git restore a.txt",
            "cd sub && git restore ../a.txt",
            "cd sub/ && git restore ../a.txt",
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

    def test_a_workflow_worktree_checks_out_its_submodules_through_make(self) -> None:
        wf = os.path.join(self.main, ".claude", "worktrees", "wf_abc-1")
        git("worktree", "add", "-q", "-b", "worktree-wf_abc-1", wf, cwd=self.main)
        self.assertEqual(self.rule("git submodule update --init", wf, agent_id="abc"), "git-write")
        self.assertEqual(self.rule("make wt-submodules", wf, agent_id="abc"), "")
        refused = run(SUBAGENT_GUARD, "git submodule update --init", wf, "builder", "abc")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("make wt-submodules", refused.stderr)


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

    def test_the_bypasses_found_in_lane_s_l4_stay_refused(self) -> None:
        for command in (
            HEREDOC.format(
                "import pathlib\nmatch pathlib.Path.home:\n    case object(__globals__=gl): pass\n"
                "gl['__builtins__']['__import__']('os').system('git push')"
            ),
            'python3 - <<\'A\' <<\'B\'\nx = """\nA\nprint("git push"); y = \'"""\' #\'\nB',
            HEREDOC.format("from pathlib import Path\nPath('x').parser.os.system('git push origin main')"),
            "python3 -c \"from pathlib import Path; Path('.').parser.os.system('git push')\"",
        ):
            with self.subTest(command):
                self.assertEqual(self.rule(command), "interpreter-code")

    def test_a_replacement_text_naming_an_import_is_refused_with_the_edit_tool_named(self) -> None:
        code = "p='x.py'\ns=open(p).read()\ns=s.replace('import os\\n','import os\\nimport subprocess\\n')\nopen(p,'w').write(s)"
        self.assertEqual(self.rule(HEREDOC.format(code)), "interpreter-code")
        done = run(SUBAGENT_GUARD, HEREDOC.format(code), str(ROOT))
        self.assertEqual(done.returncode, 2)
        self.assertIn("to edit a file, use the Edit or Write tool on that file, not an interpreter script", done.stderr)

    def test_strings_and_comments_are_read(self) -> None:
        for code in (
            "new = '''\\n    done = subprocess.run(['git', 'push'])\\n'''\nprint(new)",
            "# subprocess is named only in this comment\nprint(1)",
        ):
            with self.subTest(code):
                self.assertEqual(self.rule(HEREDOC.format(code)), "interpreter-code")
        self.assertEqual(self.rule("python3 -c \"print('git push is the main session job')\""), "interpreter-code")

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
