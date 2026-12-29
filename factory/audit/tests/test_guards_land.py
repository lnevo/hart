from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

from guards_case import GIT_ONLY_PATH, ROOT, load, mock_env, run, start

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
sys.path.insert(0, str(ROOT / ".claude/hooks"))
import subagent_land as LAND  # noqa: E402

GUARD = load(MAIN_GUARD, "hart_main_guard_land_test")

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
    "python3 factory/ship.py land --pr 5",
    "python3 factory/ship.py land-wait --pr 5",
    "python3 -I factory/land/ship.py land --pr 5",
    "/usr/bin/python3 -I /Users/x/hart/factory/land/ship.py land --pr 5",
    "./factory/ship.py land --pr 5",
    "make ready TITLE=x && make land PR=5",
    "$MAKE land PR=5",
    "python3 -u factory/ship.py land --pr 5",
    "python3 -X dev factory/ship.py land --pr 5",
    "python3 -W ignore -u factory/ship.py land --pr 5",
    "hart-python -u factory/ship.py land --pr 5",
    "python3 -c 'import runpy; runpy.run_path(\"factory/ship.py\")' land --pr 5",
    "python3 -c 'import ship_merge; ship_merge.land(p, 5)'",
    "python3 -c 'import ship_merge; ship_merge.land_wait(p, 5)'",
    "SUB=land; python3 factory/ship.py $SUB --pr 5",
    "printf 'land\\n--pr\\n5\\n' | xargs python3 factory/ship.py",
    "make takeover PROJECT=x",
    "make -C /Users/x/hart takeover PROJECT=x",
    "python3 factory/agent/lanes.py takeover x",
    "python3 2>&1 factory/ship.py land --pr 5",
    "python3 -u 2>/dev/null factory/ship.py land --pr 5",
    "python3 - land --pr 5 < factory/ship.py",
    "make housekeeping",
    "python3 factory/agent/housekeeping.py run",
    "make \\\nland PR=5",
    "make PR=5 'land'",
    "make highball PR=5",
    "make highball-wait PR=5",
    "python3 factory/ship.py highball 5",
    "python3 factory/ship.py highball-wait 5",
    "SUB=highball; python3 factory/ship.py $SUB 5",
    "printf 'highball\\n5\\n' | xargs python3 factory/ship.py",
)
NOT_LANDS = (
    "make wt TOPIC=x",
    "python3 factory/ship.py wt land-signals",
    "python3 factory/ship.py ready --title 'land rule text' --body-file b.md",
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
    "python3 factory/agent/housekeeping.py branches --dry-run",
)
# why: a readable command that does not land passes whatever its operands, heredoc or piped text say
NAMES_LAND = (
    "make note TEXT='land after review'",
    'make ready TITLE="fix the land log" BODY_FILE=b.md',
    "python3 -X dev factory/repo/pipeline_query.py node factory/ship.py land",
    "grep -n 'ship.py land' factory/mk/work.mk",
    'make note PROJECT=x LANE=L1 ETA=+40m TEXT="build" WHAT="Ship-process tests (D1): make ready and make land"',
    'make ready TITLE="Ship-process tests cut to fit: make ready and make land" BODY_FILE=/tmp/b.md',
    "gh api repos/o/r/contents/factory/audit/tests/test_ship_land.py?ref=abc --jq .content",
    "git add factory/ship_merge.py factory/audit/tests/test_ship_land.py",
    "git diff origin/main...HEAD -- factory/audit/tests/test_ship_land.py",
    "make whois FILE=factory/audit/tests/test_ship_land.py",
    "python3 -m py_compile factory/ship.py land.py",
    "git commit -F - <<'EOF'\nship.py: say make land once\nEOF",
    "gh pr create --title x --body-file - <<'EOF'\nThe lead runs make land PR=5.\nEOF",
    "python3 -m pytest factory/audit/tests/test_ship_land.py -k land",
    "python3 -m unittest factory.audit.tests.test_ship_land",
    'gh pr diff 3101 | grep -n "make land"',
    "gh pr diff 3101 | grep -n 'make land'",
    'rg -n "make land" wiki',
    "gh api repos/o/r/pulls/5/merge",
    "gh pr checks 5 --watch",
    "gh pr view 5 --json mergeable",
    'gh api graphql -f query="{repository(owner:\\"o\\",name:\\"r\\"){pullRequest(number:5){mergeable}}}"',
)
STDIN_LANDS = (
    "python3 - <<'EOF'\nimport ship\nship.main(['land', '--pr', '5'])\nEOF",
    "python3 <<'EOF'\nimport subprocess\nsubprocess.run(['make', 'land', 'PR=5'])\nEOF",
    "echo 'make land PR=5' | bash",
    "echo 'make land PR=5' | sh",
    "printf 'make land PR=5\\n' | bash -s",
    "cat factory/ship.py | python3 - land --pr 5",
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
    "python3 -m runpy factory/ship.py land --pr 5",
    "python3 -m factory.ship land --pr 5",
    "cd factory && python3 -mship land --pr 5",
    "python3 -um ship land-wait --pr 5",
    "python3 -W ignore -m factory.ship land --pr 5",
    "find . -name ship.py -exec python3 {} land --pr 5 \\;",
    "python3 -m lanes takeover x",
    "python3 -m factory.agent.housekeeping run",
    "python3 -m runpy lanes takeover x",
    "python3 -m runpy factory.ship land --pr 5",
    "make .DEFAULT_GOAL=land PR=5",
    "make .DEFAULT_GOAL:=takeover PROJECT=x",
    "make -C /Users/x/hart .GOAL=land-wait PR=5",
    "make -f - <<'EOF'\nall:\n\tpython3 factory/ship.py land --pr 5\nEOF",
    "echo 'all: ; make land PR=5' | make -f -",
    "make --file=- <<< 'all: ; python3 factory/ship.py land --pr 5'",
    "printf 'all:\\n\\tmake land PR=5\\n' | make --makefile=- 2>/dev/null; true",
    "make -f /dev/stdin <<'X'\nall:\n\tmake land PR=5\nX",
    "make --file=/dev/stdin <<< 'all: ; make land PR=5'",
    "make -f /dev/fd/0 <<< 'all: ; make land PR=5'",
    "make -f/dev/stdin <<'X'\nall:\n\tpython3 factory/ship.py land --pr 5\nX",
    "make --makefile=/proc/self/fd/0 <<< 'all: ; make land PR=5'",
    "make -sf/dev/fd/0 <<< 'all: ; make land PR=5'",
)
# why: text on the line (a heredoc or herestring on any fd, a <(...) body, a pipe) that a shell, interpreter or
# why: make reads through a /dev/fd, /proc/self/fd, stdin or <(...) operand is checked whatever the spelling
INLINE_INPUT_LANDS = (
    "bash /dev/fd/3 3<<<'gh pr merge 5'",
    "sh /proc/self/fd/3 3<<<'make land PR=5'",
    "make -f <(printf 'all:\\n\\tpython3 factory/ship.py land --pr 5\\n')",
    "make -f /dev/fd/3 x 3<<<'x: ; gh pr merge 5'",
    "make --file=/dev/fd/4 x 4<<<'x: ; make land PR=5'",
    "make -f/proc/self/fd/3 x 3<<<'x: ; make land PR=5'",
    "python3 /dev/fd/4 4<<'EOF'\nimport os\nos.system('make land PR=5')\nEOF",
    "bash /dev/fd/5 5<<'X'\nmake takeover PROJECT=x\nX",
    "printf 'make land PR=5' | bash /dev/fd/0",
    "make -f >(cat) -f <(echo 'x: ; gh pr merge 5') x",
    'python3 /proc/self/fd/3 3<<<\'import ship; ship.main(["land", "--pr", "5"])\'',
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
                self.assertFalse(LAND.text_lands(command))

    def test_a_shell_variable_as_a_make_target_still_hides_it(self) -> None:
        command = "make $(echo PR=5 land)"
        self.assertTrue(LAND.text_lands(command))

    def test_a_command_that_lands_is_refused_once_and_one_that_only_names_land_is_not(self) -> None:
        for command in NOT_LANDS + NAMES_LAND + HARMLESS_STDIN + HARMLESS_INLINE:
            with self.subTest(command=command):
                self.assertEqual(list(LAND.land_problems(command, AGENT)), [])
        refused = GH_AND_MODULE_LANDS + LANDS + STDIN_LANDS + HIDDEN_TARGET_LANDS
        for command in refused + INLINE_INPUT_LANDS + QUOTED_OPERATOR_LANDS:
            with self.subTest(command=command):
                self.assertEqual(list(LAND.land_problems(command, AGENT)), [("subagent-land", "")])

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
        given = {"tool_input": {"command": command}, "cwd": self.repo, "agent_type": agent, "agent_id": agent_id}
        err = io.StringIO()
        with (
            mock_env(HART_GUARD_OPERATING="0", CLAUDE_PROJECT_DIR=self.repo, PATH=GIT_ONLY_PATH),
            contextlib.redirect_stderr(err),
            unittest.mock.patch.object(sys, "stdin", io.StringIO(json.dumps(given))),
        ):
            return subprocess.CompletedProcess(command, GUARD.main(), "", err.getvalue())

    def test_the_hook_started_as_claude_code_does_answers_as_its_main_does(self) -> None:
        for want, command, agent_id, agent in (
            (2, LANDS[0], AGENT, ""), (2, LANDS[0], AGENT, "process-engineer"), (0, LANDS[0], "", ""),
            (0, NOT_LANDS[0], AGENT, ""), (2, STDIN_LANDS[0], AGENT, ""), (2, GH_AND_MODULE_LANDS[0], AGENT, ""),
            (0, HARMLESS_STDIN[0], AGENT, ""),
        ):  # fmt: skip
            with self.subTest(command=command, agent_id=agent_id), mock_env(HART_GUARD_OPERATING="0"):
                done = run(MAIN_GUARD, command, self.repo, agent, agent_id, by=start)
                here = self.guard(command, agent_id, agent)
                self.assertEqual((done.returncode, done.stderr), (here.returncode, here.stderr))
                self.assertEqual(done.returncode, want)

    def test_make_land_with_an_agent_id_is_refused_named_or_unnamed(self) -> None:
        for command in LANDS:
            for agent in ("", "process-engineer"):
                with self.subTest(command=command, agent=agent):
                    done = self.guard(command, AGENT, agent)
                    self.assertEqual(done.returncode, 2, done.stderr)
                    self.assertIn("BLOCKED [subagent-land]", done.stderr)
                    self.assertIn("ready #N <head>", done.stderr)

    def test_a_variable_a_launched_command_sets_does_not_replace_the_lines_own(self) -> None:
        done = self.guard("V=merge; uv run V=x true; gh pr $V 1", AGENT)
        self.assertIn("BLOCKED [subagent-land]", done.stderr)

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
