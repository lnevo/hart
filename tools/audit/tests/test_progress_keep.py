from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


KEEP = load(ROOT / "tools/agent/progress_keep.py", "hart_progress_keep_test")
WT = load(ROOT / "tools/agent/worktrees.py", "hart_worktrees_progress_test")


def write(path: Path, text: str, age: float = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Save(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(os.path.realpath(tmp.name))
        self.main, self.tree = base / "main", base / "main/.claude/worktrees/agent-x1"
        self.src, self.dest = self.tree / ".claude/progress", self.main / ".claude/progress"

    def test_a_file_the_main_checkout_lacks_is_copied_with_its_time(self) -> None:
        src = write(self.src / "tool-fixer-lane.md", "10:00 start\n", age=600)
        self.assertEqual(KEEP.save(self.tree, self.main), [self.dest / "tool-fixer-lane.md"])
        copied = self.dest / "tool-fixer-lane.md"
        self.assertEqual(copied.read_text(), "10:00 start\n")
        self.assertEqual(int(copied.stat().st_mtime), int(src.stat().st_mtime))

    def test_only_md_files_directly_in_the_folder_are_copied(self) -> None:
        write(self.src / "lane.log", "x\n")
        write(self.src / "archive/old.md", "x\n")
        self.assertEqual(KEEP.save(self.tree, self.main), [])

    def test_a_newer_file_in_the_main_checkout_is_kept(self) -> None:
        write(self.src / "lane.md", "worktree\n", age=600)
        write(self.dest / "lane.md", "main, newer\n")
        self.assertEqual(KEEP.save(self.tree, self.main), [])
        self.assertEqual((self.dest / "lane.md").read_text(), "main, newer\n")
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), ["lane.md"])

    def test_the_same_file_is_not_copied_again(self) -> None:
        write(self.dest / "lane.md", "same\n", age=600)
        write(self.src / "lane.md", "same\n")
        self.assertEqual(KEEP.save(self.tree, self.main), [])

    def test_a_clash_with_an_older_different_file_keeps_both_with_the_worktree_suffix(self) -> None:
        write(self.dest / "lane.md", "another session\n", age=600)
        write(self.src / "lane.md", "this worktree\n")
        self.assertEqual(KEEP.save(self.tree, self.main), [self.dest / "lane-agent-x1.md"])
        self.assertEqual((self.dest / "lane.md").read_text(), "another session\n")
        self.assertEqual((self.dest / "lane-agent-x1.md").read_text(), "this worktree\n")
        self.assertEqual(KEEP.save(self.tree, self.main), [])

    def test_no_progress_folder_copies_nothing(self) -> None:
        self.tree.mkdir(parents=True)
        self.assertEqual(KEEP.save(self.tree, self.main), [])
        self.assertFalse(self.dest.exists())
        self.assertEqual(KEEP.save(self.tree / "gone", self.main), [])


class Sweep(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = os.path.realpath(tmp.name) + "/repo"
        os.makedirs(self.main)
        sh("git", "init", "-q", "-b", "main", self.main, cwd=self.main)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, ".gitignore").write_text("/.claude/progress/\n/.claude/worktrees/\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "main", cwd=self.main)

    def test_the_sweep_copies_the_progress_files_before_it_removes_the_worktree(self) -> None:
        path = f"{self.main}/.claude/worktrees/agent-p1"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/p1", path, "origin/main", cwd=self.main)
        write(Path(path, ".claude/progress/tool-fixer-p1.md"), "10:00 report\n")
        stamp = time.time() - 2 * 3600
        for name in ("index", "HEAD"):
            os.utime(sh("git", "rev-parse", "--path-format=absolute", "--git-path", name, cwd=path), (stamp, stamp))
        with mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: {}), \
                mock.patch.object(WT, "open_branches", lambda main, limit=1000: frozenset()):
            lines = WT.sweep_repo(self.main, WT.worktrees(self.main), False, [], None, WT.Clock(), "main", None, None)
        self.assertFalse(os.path.isdir(path), lines)
        self.assertTrue(any("progress file tool-fixer-p1.md kept in the main checkout" in line for line in lines), lines)
        self.assertEqual(Path(self.main, ".claude/progress/tool-fixer-p1.md").read_text(), "10:00 report\n")


if __name__ == "__main__":
    unittest.main()
