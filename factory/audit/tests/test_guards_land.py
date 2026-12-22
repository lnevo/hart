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
)
NOT_LANDS = (
    "make ready TITLE=x BODY_FILE=b.md",
    "make test TESTS=factory/audit/tests",
    "make note TEXT='land after review'",
    "grep -n land factory/mk/work.mk",
    "make orient",
    "gh pr view 5",
    "python3 -u factory/agent/lanes.py status",
    "python3 -X dev factory/repo/pipeline_query.py node factory/agent/land.py",
)
STDIN_LANDS = (
    "python3 - <<'EOF'\nimport runpy\nrunpy.run_path('factory/agent/land.py')\nEOF",
    "python3 <<'EOF'\nimport subprocess\nsubprocess.run(['make', 'land', 'PR=5'])\nEOF",
    "echo 'make land PR=5' | bash",
    "echo 'make land PR=5' | sh",
    "printf 'make land PR=5\\n' | bash -s",
    "cat factory/agent/land.py | python3 -",
)
HIDDEN_TARGET_LANDS = (
    "make $(echo land) PR=5",
    "make `echo land` PR=5",
    "echo land | xargs make",
    "printf 'land\\n' | xargs -I{} make {} PR=5",
)
HARMLESS_STDIN = (
    "python3 - <<'EOF'\nprint(1)\nEOF",
    "python3 <<'EOF'\nimport json\nEOF",
    "echo 'git status' | bash",
    "printf 'ls\\n' | bash -s",
    "cat factory/agent/lanes.py | python3 - status",
    "make $(echo test) TESTS=factory/audit/tests",
    "echo test | xargs make",
)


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

    def test_stdin_and_hidden_target_forms_without_an_agent_id_pass(self) -> None:
        for command in STDIN_LANDS + HIDDEN_TARGET_LANDS:
            with self.subTest(command=command):
                self.assertEqual(self.guard(command, "").returncode, 0)

    def test_stdin_fed_programs_and_hidden_targets_that_do_not_name_land_pass(self) -> None:
        for command in HARMLESS_STDIN:
            with self.subTest(command=command):
                done = self.guard(command, AGENT)
                self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
