"""make wt refuses inside a subagent's own worktree: lane HK-L10 of wiki/projects/housekeeping-rest.md."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
import wt_place  # noqa: E402


class WtPlace(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = Path(tmp.name).resolve() / "repo"
        self.main.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "init")

    def git(self, *args: str) -> None:
        base = ["git", "-C", str(self.main), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run([*base, *args], check=True, capture_output=True)

    def tree(self, folder: str, branch: str) -> Path:
        path = self.main / ".claude/worktrees" / folder
        self.git("worktree", "add", "-q", str(path), "-b", branch)
        return path

    def test_the_main_checkout_passes(self) -> None:
        self.assertEqual(wt_place.problem(self.main), "")

    def test_a_subagents_worktree_refuses_and_points_to_make_note(self) -> None:
        for folder, branch in (("agent-a1", "worktree-agent-a1"), ("agent-b2", "agent/claude/agent-b2")):
            found = wt_place.problem(self.tree(folder, branch))
            self.assertIn("refused", found)
            self.assertIn("make note PROJECT=<p> LANE=<id>", found)
            self.assertIn("Lane <id> of wiki/projects/<p>.md", found)

    def test_a_subagents_folder_refuses_with_a_renamed_branch_or_a_detached_head(self) -> None:
        renamed = self.tree("agent-c3", "agent/claude/report-card-ratchet-rc-l1")
        self.assertIn("refused", wt_place.problem(renamed))
        detached = self.main / ".claude/worktrees" / "agent-d4"
        self.git("worktree", "add", "-q", "--detach", str(detached))
        found = wt_place.problem(detached)
        self.assertIn("refused", found)
        self.assertIn("detached HEAD", found)

    def test_an_agent_branch_refuses_in_any_folder(self) -> None:
        self.assertIn("refused", wt_place.problem(self.tree("renamed-folder", "worktree-agent-e5")))

    def test_a_named_lane_or_harness_worktree_passes(self) -> None:
        for folder, branch in (("hk-l10", "agent/claude/hk-l10"), ("wf_x-1", "worktree-wf_x-1")):
            self.assertEqual(wt_place.problem(self.tree(folder, branch)), "")

    def test_a_folder_git_cannot_read_refuses(self) -> None:
        with tempfile.TemporaryDirectory() as bare:
            self.assertIn("git cannot say", wt_place.problem(Path(bare)))


if __name__ == "__main__":
    unittest.main()
