from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, run  # noqa: E402
from test_guards_rules import git_repo  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
CLEARS = (
    "make clear-self HANDOVER=/tmp/h.md TASKS=closed",
    "make clear-self HANDOVER=/tmp/h.md TASKS=closed DRY=1",
    "make clear-ready HANDOVER=/tmp/h.md TASKS=closed",
    "make clear-session NAME=hart-1 DRY=1",
    "cd /Users/someone/hart && make clear-self HANDOVER=h TASKS=closed",
    "python3 factory/agent/clear_self.py start --handover h --tasks closed",
    "nohup hart-python factory/agent/clear_self.py wait --pid 1 --session s &",
    "python3 /Users/someone/hart/factory/agent/clear_session.py clear --name hart-1",
    "hart-python factory/agent/land.py 2992",  # why: the repo's interpreter wrapper runs a blocked script too
)


class SubagentsCannotClearTheirParent(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def test_a_subagent_cannot_clear_the_session_whose_pid_it_carries(self) -> None:
        for command in CLEARS:
            with self.subTest(command=command):
                done = run(SUBAGENT_GUARD, command, self.repo, agent="process-engineer", agent_id="a1")
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("BLOCKED [host-program]", done.stderr)

    def test_the_main_session_may_clear_itself(self) -> None:
        for command in CLEARS[:5]:
            with self.subTest(command=command):
                done = run(MAIN_GUARD, command, self.repo)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_reading_and_testing_the_clear_code_still_pass_in_a_subagent(self) -> None:
        for command in (
            "grep -n clear-self factory/mk/work.mk",
            'make note TEXT="clear-self tested"',
            "python3 -m unittest factory/audit/tests/test_clear_self.py",
            "sed -n 1,40p factory/agent/clear_session.py",
        ):
            with self.subTest(command=command):
                done = run(SUBAGENT_GUARD, command, self.repo, agent="process-engineer", agent_id="a1")
                self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
