"""The main guard's auto-merge rule (.claude/hooks/main_guard.py, auto_merge_problem): a
`gh pr merge --auto` is blocked while the land queue holds a live ticket, and passes
in any other case otherwise. The guard only reads the command text; nothing here runs gh."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from guards_case import ROOT, load, mock_env, run  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
GUARD = load(MAIN_GUARD, "hart_main_guard_auto_merge_test")

AUTO_FORMS = ("gh pr merge 5 --merge --auto",
              "gh pr merge 5 --auto --merge",
              "gh pr merge 5 --merge --auto=true",
              "gh pr merge -R lnevo/hart 5 --merge --auto",
              "gh pr merge --repo lnevo/hart 5 --squash --auto",
              "gh pr merge 5 --merge -- --auto",
              "git status && gh pr merge 5 --merge --auto",
              "echo ok; gh pr merge 5 --auto",
              "GH_TOKEN=x gh pr merge 5 --merge --auto",
              "env GH_PROMPT_DISABLED=1 gh pr merge 5 --auto",
              "/opt/homebrew/bin/gh pr merge 5 --auto")
NOT_AUTO = ("gh pr merge 5 --merge",
            "gh pr merge 5 --merge --auto=false",
            "gh pr merge 5 --disable-auto",
            "grep -n 'gh pr merge 5 --auto' .claude/skills/coordinate/merging.md",
            'git log --grep "gh pr merge --auto"',
            "gh pr view 5 --json autoMergeRequest",
            "echo --auto")


def dead_pid() -> int:
    done = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    return int(done.stdout)


class AutoMergeForms(unittest.TestCase):
    def test_each_form_is_an_auto_merge(self) -> None:
        for command in AUTO_FORMS:
            with self.subTest(command=command):
                self.assertTrue(any(GUARD.auto_merge(c) for c in GUARD.shell_parse.simple_commands(command)))

    def test_other_commands_are_not(self) -> None:
        for command in NOT_AUTO:
            with self.subTest(command=command):
                self.assertFalse(any(GUARD.auto_merge(c) for c in GUARD.shell_parse.simple_commands(command)))


class AutoMergeQueue(unittest.TestCase):
    """The hook started as Claude Code starts it, with a land queue folder of the test's own."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.queue = Path(tmp.name)
        self.repo = tempfile.mkdtemp()
        self.addCleanup(lambda: os.rmdir(self.repo))

    def ticket(self, number: int, pid: int, pr: int = 7) -> None:
        (self.queue / f"{number:06d}.ticket").write_text(json.dumps({
            "token": "t", "pid": pid, "pr": pr, "session": "hart-x", "since": None, "state": "queued",
            "head_since": None}), encoding="utf-8")

    def hook(self, command: str) -> subprocess.CompletedProcess:
        with mock_env(HART_LAND_QUEUE=str(self.queue)):
            return run(MAIN_GUARD, command, self.repo)

    def test_blocked_with_a_live_ticket(self) -> None:
        self.ticket(1, os.getpid())
        for command in AUTO_FORMS:
            with self.subTest(command=command):
                done = self.hook(command)
                self.assertEqual(done.returncode, 2)
                self.assertIn("1 live ticket(s): ticket 1 (PR #7, hart-x", done.stderr)
                self.assertIn("make land PR=N", done.stderr)

    def test_allowed_with_no_live_ticket(self) -> None:
        for command in AUTO_FORMS:
            with self.subTest(command=command, queue="empty"):
                self.assertEqual(self.hook(command).returncode, 0)
        self.ticket(1, dead_pid())
        self.assertEqual(self.hook("gh pr merge 5 --merge --auto").returncode, 0, "a ticket whose PID is gone")

    def test_other_commands_pass_with_a_live_ticket(self) -> None:
        self.ticket(1, os.getpid())
        for command in NOT_AUTO:
            with self.subTest(command=command):
                self.assertEqual(self.hook(command).returncode, 0)

class UnreadableQueue(unittest.TestCase):
    def test_a_queue_that_cannot_be_read_blocks(self) -> None:
        with mock.patch.object(GUARD, "load_module", side_effect=ImportError("no land_queue.py")):
            found = GUARD.auto_merge_problem("gh pr merge 5 --auto")
        self.assertEqual((found or ("", ""))[0], "auto-merge-queue")
        self.assertIn("could not be read (ImportError: no land_queue.py)", (found or ("", ""))[1])
        self.assertIsNone(GUARD.auto_merge_problem("gh pr merge 5 --merge"), "only --auto reads the queue")


if __name__ == "__main__":
    unittest.main()
