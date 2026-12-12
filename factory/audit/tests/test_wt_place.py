"""make wt refuses inside a subagent's own worktree: lane HK-L10 of wiki/projects/housekeeping-rest.md."""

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

hartlib.root.use("factory/agent")
import wt_place  # noqa: E402

A1, B2, C3, D4, E5 = (f"agent-a{n}{'0' * 14}f" for n in range(5))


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
        for name, branch in ((A1, f"worktree-{A1}"), (B2, f"agent/claude/{B2}")):
            found = wt_place.problem(self.tree(name, branch))
            self.assertIn("refused", found)
            self.assertIn("make note PROJECT=<p> LANE=<id>", found)
            self.assertIn("Lane <id> of wiki/projects/<p>.md", found)

    def test_a_subagents_folder_refuses_with_a_renamed_branch_or_a_detached_head(self) -> None:
        renamed = self.tree(C3, "agent/claude/report-card-ratchet-rc-l1")
        self.assertIn("refused", wt_place.problem(renamed))
        detached = self.main / ".claude/worktrees" / D4
        self.git("worktree", "add", "-q", "--detach", str(detached))
        found = wt_place.problem(detached)
        self.assertIn("refused", found)
        self.assertIn("detached HEAD", found)

    def test_an_agent_branch_refuses_in_any_folder(self) -> None:
        self.assertIn("refused", wt_place.problem(self.tree("renamed-folder", f"worktree-{E5}")))

    def test_a_named_lane_or_harness_worktree_passes(self) -> None:
        for folder, branch in (("hk-l10", "agent/claude/hk-l10"), ("wf_x-1", "worktree-wf_x-1")):
            self.assertEqual(wt_place.problem(self.tree(folder, branch)), "")

    def test_a_make_wt_topic_that_starts_with_agent_passes(self) -> None:
        # why: HK-L10 review finding 2: make wt made agent/claude/agent-docs-ratchet in folder agent-docs-ratchet
        for topic in ("agent-docs-ratchet", "agent-a1", "agent-abcdef0123456789x"):
            self.assertEqual(wt_place.problem(self.tree(topic, f"agent/claude/{topic}")), "")

    def test_a_folder_git_cannot_read_refuses(self) -> None:
        with tempfile.TemporaryDirectory() as bare:
            self.assertIn("git cannot say", wt_place.problem(Path(bare)))


class GitFailuresRaiseWhatSubprocessRunRaised(unittest.TestCase):
    def test_an_exit_is_a_called_process_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(subprocess.CalledProcessError) as caught:
                wt_place.git("status", cwd=tmp)
        self.assertEqual(caught.exception.cmd, ["git", "-C", tmp, "status"])

    def test_a_hang_or_missing_git_raises_its_cause(self) -> None:
        for err in (subprocess.TimeoutExpired("git", 10), FileNotFoundError("git")):
            with mock.patch.object(wt_place.git_cmd.subprocess, "run", side_effect=err):
                with self.assertRaises(type(err)) as caught:
                    wt_place.git("status", cwd="/r")
            self.assertIs(caught.exception, err)


if __name__ == "__main__":
    unittest.main()
