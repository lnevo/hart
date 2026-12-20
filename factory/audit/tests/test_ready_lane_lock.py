"""wiki/AGENTS_GIT.md (the worktree sweep): make ready's lane lock, ready.lock_lane."""

from __future__ import annotations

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
from ready_case import R, sh  # noqa: E402

CLAUDE = "claude agent agent-a0123456789abcdef (pid 4242 start Sat Dec 12 10:00:00 2026)"


class LockLane(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = Path(tmp.name).resolve() / "repo"
        self.main.mkdir()
        sh("git", "init", "-q", "-b", "main", cwd=self.main)
        sh(
            "git",
            "-c",
            "user.email=t@example.invalid",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "i",
            cwd=self.main,
        )
        self.said: list[str] = []

    def tree(self, folder: str, lock: str | None = None) -> Path:
        path = self.main / ".claude/worktrees" / folder
        sh("git", "worktree", "add", "-q", "-b", f"b-{folder}", str(path), cwd=self.main)
        if lock is not None:
            sh("git", "worktree", "lock", "--reason", lock, str(path), cwd=self.main)
        return path

    def lock_text(self, path: Path) -> str | None:
        found, here = {}, None
        for line in sh("git", "worktree", "list", "--porcelain", cwd=self.main).splitlines():
            here = line[9:] if line.startswith("worktree ") else here
            if line.startswith("locked"):
                found[here] = line[len("locked") :].strip()
        return found.get(str(path))

    def lock(self, path: Path) -> None:
        R.lock_lane(path, "agent/claude/x", self.said.append)

    def test_a_workflow_worktree_is_locked_for_its_lane(self) -> None:
        path = self.tree("wf_0123abcd-1f2-3")
        self.lock(path)
        self.assertEqual("hart: lane branch agent/claude/x", self.lock_text(path))
        self.assertEqual([], self.said)

    def test_claude_codes_pid_lock_is_kept_after_was(self) -> None:
        path = self.tree("agent-a0123456789abcdef", CLAUDE)
        self.lock(path)
        self.assertEqual(f"hart: lane branch agent/claude/x; was: {CLAUDE}", self.lock_text(path))

    def test_a_foreign_or_own_lock_and_a_make_wt_folder_are_left_alone(self) -> None:
        for folder, lock in (
            ("agent-a0123456789abcdef0", "owner keeps this"),
            ("wf_0123abcd-1f2-4", "hart: lane branch agent/claude/old"),
            ("wf_0123abcd-1f2-5", ""),
            ("wl-1", None),
            ("agent-a0123", None),
        ):
            path = self.tree(folder, lock)
            self.lock(path)
            self.assertEqual(lock, self.lock_text(path), folder)
        self.assertEqual([], self.said)

    def test_a_failed_lock_only_warns_and_puts_claude_codes_lock_back(self) -> None:
        path = self.tree("agent-a0123456789abcdef", CLAUDE)
        real = R.ready_git.git

        def git(repo: Path, *args: str) -> str:
            if args[:2] == ("worktree", "lock") and args[3].startswith("hart:"):
                raise R.ReadyError("git worktree lock failed (128):\nfatal: refused for the test")
            return real(repo, *args)

        with mock.patch.object(R.ready_git, "git", git):
            self.lock(path)
        self.assertEqual(CLAUDE, self.lock_text(path))
        self.assertEqual(
            [
                "warning: worktree not locked against Claude Code's cleanup: git worktree lock failed (128): fatal: refused "
                "for the test"
            ],
            self.said,
        )


if __name__ == "__main__":
    unittest.main()
