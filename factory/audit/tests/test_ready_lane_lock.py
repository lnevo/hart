"""wiki/AGENTS_GIT.md (the worktree sweep): make ready's lane lock, ready.lock_lane."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import R, ReadyCase, sh  # noqa: E402

CLAUDE = "claude agent agent-a0123456789abcdef (pid 4242 start Sat Dec 12 10:00:00 2026)"


class LockLane(ReadyCase):
    def locked(self, folder: str, lock: str | None = None) -> tuple[str | None, list[str]]:
        # why: a worktree of that folder name with that lock; its lock after lock_lane, and what lock_lane said
        path = self.main / ".claude/worktrees" / folder
        sh("git", "worktree", "add", "-q", "-b", f"b-{folder}", str(path), cwd=self.main)
        if lock is not None:
            sh("git", "worktree", "lock", "--reason", lock, str(path), cwd=self.main)
        said: list[str] = []
        R.lock_lane(path, "agent/claude/x", said.append)
        held = Path(sh("git", "rev-parse", "--absolute-git-dir", cwd=path)) / "locked"
        return held.read_text().strip() if held.exists() else None, said

    def test_a_workflow_or_agent_worktree_is_locked_for_its_lane(self) -> None:
        ours = "hart: lane branch agent/claude/x"
        self.assertEqual((ours, []), self.locked("wf_0123abcd-1f2-3"))
        self.assertEqual((f"{ours}; was: {CLAUDE}", []), self.locked("agent-a0123456789abcdef", CLAUDE))

    def test_a_foreign_or_own_lock_and_a_make_wt_folder_are_left_alone(self) -> None:
        for folder, lock in (
            ("agent-a0123456789abcdef0", "owner keeps this"),
            ("wf_0123abcd-1f2-4", "hart: lane branch agent/claude/old"),
            ("wf_0123abcd-1f2-5", ""),
            ("wl-1", None),
        ):
            with self.subTest(folder=folder):
                self.assertEqual((lock, []), self.locked(folder, lock))

    def test_a_failed_lock_only_warns_and_puts_claude_codes_lock_back(self) -> None:
        real = R.git

        def git(repo: Path, *args: str) -> str:
            if args[:2] == ("worktree", "lock") and args[3].startswith("hart:"):
                raise R.ReadyError("git worktree lock failed (128):\nfatal: refused for the test")
            return str(real(repo, *args))

        with mock.patch.object(R, "git", git):
            held, said = self.locked("agent-a0123456789abcdef", CLAUDE)
        self.assertEqual((CLAUDE, 1), (held, len(said)))


if __name__ == "__main__":
    unittest.main()
