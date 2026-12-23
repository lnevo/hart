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

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, mock_env, run  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
sys.path.insert(0, str(ROOT / ".claude/hooks"))
import subagent_land as LAND  # noqa: E402

AGENT = "a3bfea03e62f4267f"
LANDS = (
    "make land PR=2985",
    "make land PR=5 WATCH=1",
    "make land-wait PR=5",
    "X=1 make land PR=5",
    "env HART_X=1 make land PR=5",
    "timeout 60 make land PR=5",
    "cd /tmp && make land PR=5",
    "cd .claude/worktrees/t; make land PR=5",
    "make -C /Users/x/hart land PR=5",
    "gmake land PR=5",
    'bash -c "make land PR=5"',
    "python3 factory/agent/land.py 5",
    "./factory/agent/land.py 5 --wait",
    "make ready TITLE=x && make land PR=5",
    "$MAKE land PR=5",
    "python3 -u factory/agent/land.py 5",
    "python3 -X dev factory/agent/land.py 5",
    "python3 -W ignore -u factory/agent/land.py 5",
    "hart-python -u factory/agent/land.py 5",
    "python3 -c 'import runpy; runpy.run_path(\"factory/agent/land.py\")'",
    "make takeover PROJECT=x",
    "make -C /Users/x/hart takeover PROJECT=x",
    "python3 factory/agent/lanes.py takeover x",
    "python3 -u factory/agent/takeover_ship.py x",
    "python3 2>&1 factory/agent/land.py 5",
    "python3 -u 2>/dev/null factory/agent/land.py 5",
    "python3 < factory/agent/land.py",
    "python3 factory/agent/dependabot_batch.py --due --land",
    "python3 factory/agent/dependabot_batch.py --la",
    "make housekeeping",
    "python3 factory/agent/housekeeping.py run",
    "make \\\nland PR=5",
    "make PR=5 'land'",
)
NOT_LANDS = (
    "make ready TITLE=x BODY_FILE=b.md",
    "make ready TITLE=x BODY_FILE=$TMPDIR/land-notes.md",
    "make test TESTS=factory/audit/tests",
    "make note TEXT='review done'",
    "grep -n land factory/mk/work.mk",
    "grep -rn landscape docs",
    "make check",
    "git log --oneline -5",
    "make orient",
    "gh pr view 5",
    "python3 -u factory/agent/lanes.py status",
    "python3 factory/agent/dependabot_batch.py --log",
    "python3 factory/agent/housekeeping.py branches --dry-run",
)
# why: a readable command that does not land passes whatever its operands, heredoc or piped text say
NAMES_LAND = (
    "make note TEXT='land after review'",
    'make ready TITLE="fix land.py log" BODY_FILE=b.md',
    "python3 -X dev factory/repo/pipeline_query.py node factory/agent/land.py",
    "grep -n land.py factory/mk/work.mk",
    'make note PROJECT=x LANE=L1 ETA=+40m TEXT="build" WHAT="Ship-process tests (D1): make ready and make land"',
    'make ready TITLE="Ship-process tests cut to fit: make ready and make land" BODY_FILE=/tmp/b.md',
    "gh api repos/o/r/contents/factory/agent/land.py?ref=abc --jq .content",
    "git add factory/agent/land.py factory/agent/tests/test_land.py",
    "git diff origin/main...HEAD -- factory/agent/land.py",
    "make whois FILE=factory/agent/land.py",
    "python3 -m py_compile factory/agent/land.py",
    "git commit -F - <<'EOF'\nland.py: say make land once\nEOF",
    "gh pr create --title x --body-file - <<'EOF'\nThe lead runs make land PR=5.\nEOF",
    "python3 -m pytest factory/agent/tests/test_land.py -k land",
    "python3 -m unittest factory.agent.tests.test_land",
    'gh pr diff 3101 | grep -n "make land"',
    "gh pr diff 3101 | grep -n 'make land'",
    'rg -n "make land" wiki',
    "gh api repos/o/r/pulls/5/merge",
    "gh pr checks 5 --watch",
    "gh pr view 5 --json mergeable",
    'gh api graphql -f query="{repository(owner:\\"o\\",name:\\"r\\"){pullRequest(number:5){mergeable}}}"',
)
STDIN_LANDS = (
    "python3 - <<'EOF'\nimport runpy\nrunpy.run_path('factory/agent/land.py')\nEOF",
    "python3 <<'EOF'\nimport subprocess\nsubprocess.run(['make', 'land', 'PR=5'])\nEOF",
    "echo 'make land PR=5' | bash",
    "echo 'make land PR=5' | sh",
    "printf 'make land PR=5\\n' | bash -s",
    "cat factory/agent/land.py | python3 -",
    "echo 'gh pr merge 5 --auto --merge' | bash",
    "python3 -c \"import subprocess; subprocess.run(['gh', 'pr', 'merge', '5', '--merge'])\"",
    "python3 - <<'PY'\nimport subprocess\nsubprocess.run(['gh', 'pr', 'merge', '5', '--merge'])\nPY",
)
HIDDEN_TARGET_LANDS = (
    "make $(echo land) PR=5",
    "make `echo land` PR=5",
    "echo land | xargs make",
    "printf 'land\\n' | xargs -I{} make {} PR=5",
)
GH_AND_MODULE_LANDS = (
    "gh pr merge 5 --merge",
    "gh pr merge 5 --auto --squash",
    "gh -R o/r pr merge 5 --merge",
    "gh api -X PUT repos/o/r/pulls/5/merge",
    "gh api --method PUT repos/o/r/pulls/5/merge",
    'gh api graphql -f query="mutation{mergePullRequest(input:{pullRequestId:1}){clientMutationId}}"',
    "python3 -m runpy factory/agent/land.py 5",
    "python3 -m factory.agent.land 5",
    "cd factory/agent && python3 -mland 5",
    "python3 -um land 5",
    "python3 -W ignore -m factory.agent.takeover_ship x",
    "find . -name land.py -exec python3 {} 5 \\;",
    "python3 -m lanes takeover x",
    "python3 -m factory.agent.housekeeping run",
    "python3 -m dependabot_batch --due --land",
    "python3 -m runpy lanes takeover x",
    "python3 -m runpy factory.agent.land 5",
    "make .DEFAULT_GOAL=land PR=5",
    "make .DEFAULT_GOAL:=takeover PROJECT=x",
    "make -C /Users/x/hart .GOAL=land-wait PR=5",
    "make -f - <<'EOF'\nall:\n\tpython3 factory/agent/land.py 5\nEOF",
    "echo 'all: ; make land PR=5' | make -f -",
    "make --file=- <<< 'all: ; python3 factory/agent/land.py 5'",
    "printf 'all:\\n\\tmake land PR=5\\n' | make --makefile=- 2>/dev/null; true",
    "make -f /dev/stdin <<'X'\nall:\n\tmake land PR=5\nX",
    "make --file=/dev/stdin <<< 'all: ; make land PR=5'",
    "make -f /dev/fd/0 <<< 'all: ; make land PR=5'",
    "make -f/dev/stdin <<'X'\nall:\n\tpython3 factory/agent/land.py 5\nX",
    "make --makefile=/proc/self/fd/0 <<< 'all: ; make land PR=5'",
    "make -sf/dev/fd/0 <<< 'all: ; make land PR=5'",
)
# why: text on the line (a heredoc or herestring on any fd, a <(...) body, a pipe) that a shell, interpreter or
# why: make reads through a /dev/fd, /proc/self/fd, stdin or <(...) operand is checked whatever the spelling
INLINE_INPUT_LANDS = (
    "bash /dev/fd/3 3<<<'gh pr merge 5'",
    "sh /proc/self/fd/3 3<<<'make land PR=5'",
    "make -f <(printf 'all:\\n\\tpython3 factory/agent/land.py 5\\n')",
    "make -f /dev/fd/3 x 3<<<'x: ; gh pr merge 5'",
    "make --file=/dev/fd/4 x 4<<<'x: ; make land PR=5'",
    "make -f/proc/self/fd/3 x 3<<<'x: ; make land PR=5'",
    "python3 /dev/fd/4 4<<'EOF'\nimport os\nos.system('make land PR=5')\nEOF",
    "bash /dev/fd/5 5<<'X'\nmake takeover PROJECT=x\nX",
    "printf 'make land PR=5' | bash /dev/fd/0",
    "make -f >(cat) -f <(echo 'x: ; gh pr merge 5') x",
    "python3 /proc/self/fd/3 3<<<'import runpy; runpy.run_path(\"factory/agent/land.py\")'",
)
QUOTED_OPERATOR_LANDS = (
    "make -o '>' land PR=5",
    "make -W '<' land PR=5",
    "make -k '>' land PR=5",
    "make -I '<<<' land-wait PR=5",
    "make -o '2>' takeover PROJECT=x",
)
HARMLESS_INLINE = (
    "git commit -F - <<'X'\nmake land after review\nX",
    'make note WHAT="make land"',
    "bash scripts/x.sh",
    "bash /dev/fd/3 3<<<'git status'",
    "make -f /dev/fd/3 x 3<<<'x: ; echo hi'",
    "make -f <(printf 'all:\\n\\techo hi\\n')",
    "python3 /dev/fd/4 4<<'EOF'\nprint(1)\nEOF",
    "make test > land-notes.txt",
    "make -o '>' test",
)
HARMLESS_STDIN = (
    "python3 - <<'EOF'\nprint(1)\nEOF",
    "python3 <<'EOF'\nimport json\nEOF",
    "echo 'git status' | bash",
    "printf 'ls\\n' | bash -s",
    "cat factory/agent/lanes.py | python3 - status",
    "make $(echo test) TESTS=factory/audit/tests",
    "echo test | xargs make",
    "make test -f Makefile",
    "make -f Makefile test",
    "make --file=Makefile test",
    "make -f /dev/stdin <<'X'\nall:\n\techo hi\nX",
    "gh pr list --label dependencies --json number | python3 -c 'import sys; print(sys.stdin.read())'",
    "git log --oneline --lang x | python3 -c 'print(1)'",
    "gh release view --latest | python3 -c 'print(1)'",
    "make -f - <<'EOF'\nall:\n\techo hi\nEOF",
    "echo 'all: ; ls' | make -f -",
    "make .DEFAULT_GOAL=test TESTS=x",
    "python3 -m pytest -k land",
    "python3 -m lanes status",
    "python3 -m dependabot_batch --log",
    "sed -i '' s/a/b/ x.txt",
    'echo ""',
    'printf "" > x',
)


class ParsedCheck(unittest.TestCase):
    def test_a_shell_variable_in_a_make_assignment_does_not_hide_the_target(self) -> None:
        for command in (
            'make ready TITLE="main_guard: refuse it" BODY_FILE=$TMPDIR/land.md',
            'make test TESTS="$(git diff --name-only | grep land)"',
            'make note TEXT="land soon" WHEN=`date`',
        ):
            with self.subTest(command=command):
                found = LAND.acts.commands(command)
                self.assertFalse(any(LAND.lands(found, c) for c in found))

    def test_a_shell_variable_as_a_make_target_still_hides_it(self) -> None:
        command = "make $(echo PR=5 land)"
        found = LAND.acts.commands(command)
        self.assertTrue(any(LAND.lands(found, c) for c in found))

    def test_a_land_word_in_a_readable_command_that_does_not_land_is_not_read(self) -> None:
        for command in NOT_LANDS + NAMES_LAND + HARMLESS_STDIN:
            with self.subTest(command=command):
                self.assertEqual(list(LAND.land_problems(command, AGENT)), [])

    def test_gh_merge_and_a_land_module_are_refused(self) -> None:
        for command in GH_AND_MODULE_LANDS + LANDS + STDIN_LANDS + HIDDEN_TARGET_LANDS:
            with self.subTest(command=command):
                self.assertEqual(list(LAND.land_problems(command, AGENT)), [("subagent-land", "")])

    def test_inline_input_a_shell_interpreter_or_make_reads_is_checked_for_land(self) -> None:
        for command in INLINE_INPUT_LANDS + QUOTED_OPERATOR_LANDS:
            with self.subTest(command=command):
                self.assertEqual(list(LAND.land_problems(command, AGENT)), [("subagent-land", "")])

    def test_inline_input_and_quoted_operators_without_land_pass(self) -> None:
        for command in HARMLESS_INLINE:
            with self.subTest(command=command):
                self.assertEqual(list(LAND.land_problems(command, AGENT)), [])

    def test_a_line_the_guard_cannot_split_is_refused_on_a_land_word(self) -> None:
        self.assertTrue(LAND.acts.parse("make 'land")[1])
        self.assertEqual(len(list(LAND.land_problems("make 'land", AGENT))), 1)
        self.assertEqual(list(LAND.land_problems("make 'test", AGENT)), [])


class SubagentLand(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = os.path.realpath(tmp.name)
        subprocess.run(["git", "init", "-q", "-b", "main", self.repo], check=True)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def guard(self, command: str, agent_id: str, agent: str = "") -> subprocess.CompletedProcess[str]:
        with mock_env(HART_GUARD_OPERATING="0"):
            return run(MAIN_GUARD, command, self.repo, agent=agent, agent_id=agent_id)

    def test_make_land_with_an_agent_id_is_refused_named_or_unnamed(self) -> None:
        for command in LANDS:
            for agent in ("", "process-engineer"):
                with self.subTest(command=command, agent=agent):
                    done = self.guard(command, AGENT, agent)
                    self.assertEqual(done.returncode, 2, done.stderr)
                    self.assertIn("BLOCKED [subagent-land]", done.stderr)
                    self.assertIn("ready #N <head>", done.stderr)

    def test_make_land_without_an_agent_id_passes(self) -> None:
        for command in LANDS:
            with self.subTest(command=command):
                done = self.guard(command, "")
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_other_make_targets_from_a_subagent_pass(self) -> None:
        for command in NOT_LANDS:
            with self.subTest(command=command):
                done = self.guard(command, AGENT)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_program_read_from_stdin_that_names_land_is_refused(self) -> None:
        for command in STDIN_LANDS:
            with self.subTest(command=command):
                done = self.guard(command, AGENT)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("BLOCKED [subagent-land]", done.stderr)

    def test_a_make_target_the_guard_cannot_read_on_a_line_that_names_land_is_refused(self) -> None:
        for command in HIDDEN_TARGET_LANDS:
            with self.subTest(command=command):
                done = self.guard(command, AGENT)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("BLOCKED [subagent-land]", done.stderr)

    def test_a_land_name_in_a_command_that_runs_nothing_passes(self) -> None:
        for command in NAMES_LAND:
            with self.subTest(command=command):
                done = self.guard(command, AGENT)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_notes_stored_by_a_storing_command_pass_but_an_executing_sink_is_refused(self) -> None:
        # why: the guard cannot tell notes from code in an interpreter or shell body; write notes with the Edit/Write tool
        text = "see land_conflict.py; the lead runs make land after review"
        stored = (
            f"cat > n.md <<'EOF'\n{text}\nEOF",
            f"tee n.md <<'EOF'\n{text}\nEOF",
            f"git commit -F - <<'EOF'\n{text}\nEOF",
            f"gh pr create --body-file - <<'EOF'\n{text}\nEOF",
        )
        for command in stored:
            with self.subTest(command=command):
                self.assertEqual(self.guard(command, AGENT).returncode, 0)
        executed = (
            "make land PR=1",
            f"python3 - <<'EOF'\n# {text}\nEOF",
            f"bash <<'EOF'\necho {text}\nEOF",
            "xargs make <<'EOF'\nland\nEOF",
            "make -f Makefile -f - all <<'EOF'\nall: land\nEOF",
            "bash <<'EOF'\ng=land; make $g\nEOF",
            "python3 - <<'EOF'\nimport subprocess\nsubprocess.run(['make','PR=1','land'])\nEOF",
            "python3 - <<'EOF'\nimport os\nos.system('python3 -m factory.agent.land')\nEOF",
            "python3 - <<'EOF'\nimport os\nos.system('env make land')\nEOF",
            "python3 - <<'EOF'\nimport subprocess\nsubprocess.run(['make']+['land'])\nEOF",
            "cat <<'EOF' | bash\nmake land\nEOF",
            "source /dev/stdin <<'EOF'\nmake land\nEOF",
        )
        for command in executed:
            with self.subTest(command=command):
                self.assertEqual(self.guard(command, AGENT).returncode, 2)

    def test_gh_merge_and_a_land_module_from_a_subagent_are_refused(self) -> None:
        for command in GH_AND_MODULE_LANDS:
            with self.subTest(command=command):
                done = self.guard(command, AGENT)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("BLOCKED [subagent-land]", done.stderr)

    def test_stdin_hidden_target_and_text_forms_without_an_agent_id_pass(self) -> None:
        for command in STDIN_LANDS + HIDDEN_TARGET_LANDS + GH_AND_MODULE_LANDS:
            with self.subTest(command=command):
                self.assertEqual(self.guard(command, "").returncode, 0)

    def test_inline_input_and_quoted_operator_lands_from_a_subagent_are_refused(self) -> None:
        for command in INLINE_INPUT_LANDS + QUOTED_OPERATOR_LANDS:
            with self.subTest(command=command):
                done = self.guard(command, AGENT)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("BLOCKED [subagent-land]", done.stderr)

    def test_stdin_fed_programs_and_hidden_targets_that_do_not_name_land_pass(self) -> None:
        for command in HARMLESS_STDIN + HARMLESS_INLINE:
            with self.subTest(command=command):
                done = self.guard(command, AGENT)
                self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
