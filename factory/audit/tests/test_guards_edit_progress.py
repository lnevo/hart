from __future__ import annotations

import json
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

from guards_case import GIT_ONLY_PATH, ROOT  # noqa: E402

EDIT_GUARD = ROOT / ".claude/hooks/edit_guard.py"


def sh(*args: str, cwd: str) -> None:
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class ProgressFiles(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = os.path.join(os.path.realpath(tmp.name), "main")
        os.makedirs(os.path.join(self.main, "factory/agent"))
        Path(self.main, "factory/agent/worktrees.py").write_text("", encoding="utf-8")
        Path(self.main, ".gitignore").write_text(".claude/worktrees/\n/.claude/progress/\n", encoding="utf-8")
        sh("git", "init", "-q", "-b", "main", self.main, cwd=tmp.name)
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
            "init",
            cwd=self.main,
        )
        os.makedirs(os.path.join(self.main, ".claude/progress"))
        self.wt = os.path.join(self.main, ".claude/worktrees/topic")
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/topic", self.wt, cwd=self.main)

    def edit(self, path: str) -> int:
        payload = json.dumps({"tool_input": {"file_path": path}, "cwd": self.wt})
        return subprocess.run(
            [sys.executable, str(EDIT_GUARD)],
            input=payload,
            capture_output=True,
            text=True,
            env=dict(os.environ, PATH=GIT_ONLY_PATH),
        ).returncode

    def test_a_progress_file_in_the_main_checkout_passes_from_a_worktree(self) -> None:
        self.assertEqual(self.edit(os.path.join(self.main, ".claude/progress/tool-fixer-x.md")), 0)

    def test_other_main_checkout_paths_stay_blocked(self) -> None:
        for rel in ("tools/x.py", ".claude/agents/tool-fixer.md", ".claude/progress-x.md"):
            with self.subTest(rel=rel):
                self.assertEqual(self.edit(os.path.join(self.main, rel)), 2)

    def test_dot_dot_out_of_the_progress_folder_is_blocked(self) -> None:
        self.assertEqual(self.edit(os.path.join(self.main, ".claude/progress/../x.md")), 2)
        self.assertEqual(self.edit(os.path.join(self.main, ".claude/progress/../../tools/x.py")), 2)

    def test_a_symlink_in_the_progress_folder_to_a_tracked_path_is_blocked(self) -> None:
        link = os.path.join(self.main, ".claude/progress/link.md")
        os.symlink(os.path.join(self.main, "factory/agent/worktrees.py"), link)
        self.assertEqual(self.edit(link), 2)
        os.symlink(os.path.join(self.main, "tools"), os.path.join(self.main, ".claude/progress/dir"))
        self.assertEqual(self.edit(os.path.join(self.main, ".claude/progress/dir/x.py")), 2)

    def test_a_symlink_to_another_progress_file_passes(self) -> None:
        link = os.path.join(self.main, ".claude/progress/link.md")
        os.symlink(os.path.join(self.main, ".claude/progress/real.md"), link)
        self.assertEqual(self.edit(link), 0)

    def test_the_worktree_copy_passes(self) -> None:
        self.assertEqual(self.edit(os.path.join(self.wt, "tools/x.py")), 0)

    def test_a_notebook_path_is_read(self) -> None:
        payload = json.dumps(
            {
                "tool_name": "NotebookEdit",
                "cwd": self.wt,
                "tool_input": {"notebook_path": os.path.join(self.main, "n.ipynb")},
            }
        )
        done = subprocess.run(
            [sys.executable, str(EDIT_GUARD)],
            input=payload,
            capture_output=True,
            text=True,
            env=dict(os.environ, PATH=GIT_ONLY_PATH),
        )
        self.assertEqual(done.returncode, 2)
        self.assertIn("edit-main-checkout", done.stderr)


class EditGuardFailsClosed(unittest.TestCase):
    def guard(self, payload: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(EDIT_GUARD)],
            input=payload,
            capture_output=True,
            text=True,
            env=dict(os.environ, PATH=GIT_ONLY_PATH),
        )

    def test_an_edit_with_no_path_is_refused(self) -> None:
        for tool_input in ({}, {"file_path": ""}, {"file_path": ["a"]}):
            with self.subTest(tool_input=tool_input):
                done = self.guard(json.dumps({"tool_name": "Write", "tool_input": tool_input, "cwd": "/"}))
                self.assertEqual(done.returncode, 2)
                self.assertIn("edit-no-path", done.stderr)

    def test_a_crash_blocks(self) -> None:
        for payload in ("not json", json.dumps({"tool_input": {"file_path": "a.py"}, "cwd": 7})):
            with self.subTest(payload=payload):
                done = self.guard(payload)
                self.assertEqual(done.returncode, 2)
                self.assertIn("guard-error", done.stderr)


if __name__ == "__main__":
    unittest.main()
