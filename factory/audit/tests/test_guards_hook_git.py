from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, load  # noqa: E402

HG = load(ROOT / ".claude/hooks/hook_git.py", "hart_hook_git_test")
MAIN_GUARD = load(ROOT / ".claude/hooks/main_guard.py", "hart_main_guard_hook_git_test")
PUSH_GATE = load(ROOT / ".claude/hooks/push_gate.py", "hart_push_gate_hook_git_test")


class HookGitAnswersEmptyWhenGitCannotAnswer(unittest.TestCase):
    def test_an_answer_is_stripped(self) -> None:
        self.assertEqual(HG.git(ROOT, "rev-parse", "--show-toplevel"), str(ROOT.resolve()))

    def test_a_folder_that_is_no_repo_answers_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(HG.git(tmp, "rev-parse", "--show-toplevel"), "")

    def test_a_hang_or_missing_git_answers_empty(self) -> None:
        for err in (subprocess.TimeoutExpired("git", 10), FileNotFoundError("git")):
            with mock.patch.object(HG.subprocess, "run", side_effect=err):
                self.assertEqual(HG.git(ROOT, "status"), "")

    def test_each_guard_keeps_its_time_limit(self) -> None:
        seen: list[float] = []

        def fake(*_args: object, **kwargs: float) -> subprocess.CompletedProcess[str]:
            seen.append(kwargs["timeout"])
            return subprocess.CompletedProcess([], 0, "x\n", "")

        with mock.patch.object(subprocess, "run", side_effect=fake):
            self.assertEqual(MAIN_GUARD.git("/r", "status"), "x")
            self.assertEqual(PUSH_GATE.git("/r", "status"), "x")
        self.assertEqual(seen, [5, 10])


if __name__ == "__main__":
    unittest.main()
