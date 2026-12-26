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

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


KEEP = load(ROOT / "factory/agent/progress_keep.py", "hart_progress_keep_test")
WT = load(ROOT / "factory/agent/worktrees.py", "hart_worktrees_progress_test")


def write(path: Path, text: str, age: float = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class PrSearchMock(unittest.TestCase):
    def test_the_github_mock_is_started_by_the_sweep_tests_only(self) -> None:
        self.assertNotIsInstance(WT.PrSearch, mock.Mock)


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

    def test_a_newer_different_main_file_is_kept_and_the_older_worktree_copy_is_kept_beside_it(self) -> None:
        write(self.src / "lane.md", "worktree\n", age=600)
        write(self.dest / "lane.md", "main, newer\n")
        self.assertEqual(KEEP.save(self.tree, self.main), [self.dest / "lane-agent-x1.md"])
        self.assertEqual((self.dest / "lane.md").read_text(), "main, newer\n")
        self.assertEqual((self.dest / "lane-agent-x1.md").read_text(), "worktree\n")

    def test_the_suffixed_copy_is_refreshed_only_when_it_differs(self) -> None:
        write(self.dest / "lane.md", "another session\n")
        write(self.src / "lane.md", "first\n")
        KEEP.save(self.tree, self.main)
        write(self.dest / "lane-agent-x1.md", "first\n", age=900)
        self.assertEqual(KEEP.save(self.tree, self.main), [])
        write(self.src / "lane.md", "first\nsecond\n", age=1200)
        self.assertEqual(KEEP.save(self.tree, self.main), [self.dest / "lane-agent-x1.md"])
        self.assertEqual((self.dest / "lane-agent-x1.md").read_text(), "first\nsecond\n")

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


class OrientLine(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = Path(os.path.realpath(tmp.name)) / ".claude/worktrees/wf_abc-3"
        hartlib.root.use("factory/repo")
        self.orient = load(ROOT / "factory/repo/orient.py", "hart_orient_progress_test")

    def line(self) -> str:
        tree = self.orient.Tree(str(self.tree), "worktree-wf_abc-3", "a" * 40, "", 2)
        return self.orient.tree_line(tree, {}, "/")

    def test_a_worktree_line_names_each_progress_note_in_that_worktree(self) -> None:
        write(self.tree / ".claude/progress/process-engineer-p-l49.md", "21:45 start\n")
        write(self.tree / ".claude/progress/lane.log", "x\n")
        line = self.line()
        self.assertIn("worktree-wf_abc-3, 2 ahead, no commit, progress note process-engineer-p-l49.md,", line)
        self.assertNotIn("lane.log", line)
        self.assertEqual(KEEP.notes(self.tree), [self.tree / ".claude/progress/process-engineer-p-l49.md"])

    def test_a_worktree_without_notes_gets_no_progress_part(self) -> None:
        self.tree.mkdir(parents=True)
        self.assertNotIn("progress note", self.line())


class Sweep(unittest.TestCase):
    def setUp(self) -> None:
        pr_search = mock.patch.object(
            WT, "PrSearch", return_value=mock.Mock(result=lambda: None)
        )  # why: GitHub is mocked
        pr_search.start()
        self.addCleanup(pr_search.stop)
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

    def tree(self, name: str, locked: bool = False) -> str:
        path = f"{self.main}/.claude/worktrees/{name}"
        sh("git", "worktree", "add", "-q", "-b", f"agent/claude/{name}", path, "origin/main", cwd=self.main)
        write(Path(path, f".claude/progress/tool-fixer-{name}.md"), "10:00 report\n")
        if locked:
            sh("git", "worktree", "lock", "--reason", f"claude agent {name} (pid 4242)", path, cwd=self.main)
        stamp = time.time() - 2 * 3600
        for git_file in ("index", "HEAD"):
            os.utime(sh("git", "rev-parse", "--path-format=absolute", "--git-path", git_file, cwd=path), (stamp, stamp))
        return path

    def sweep(self) -> list[str]:
        with (
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: {}),
            mock.patch.object(WT, "open_branches", lambda main, limit=1000: frozenset()),
            mock.patch.object(sys.modules["worktree_list"], "pid_running", return_value=False),
        ):
            return WT.sweep_repo(
                self.main, WT.worktrees(self.main), WT.SweepRun(False, [], None, WT.Clock()), WT.Scope("main")
            )

    def locked(self, path: str) -> bool:
        return any(t.locked for t in WT.worktrees(self.main) if t.path == path)

    def test_a_refused_unlock_copies_nothing(self) -> None:
        path = self.tree("agent-p2", locked=True)
        real = WT.git_run

        def refuse_unlock(*args: str, cwd=None):
            if args[:2] == ("worktree", "unlock"):
                return subprocess.CompletedProcess(args, 1, "", "refused")
            return real(*args, cwd=cwd)

        with mock.patch.object(WT, "git_run", refuse_unlock):
            lines = self.sweep()
        self.assertIn(f"kept {path}: git worktree unlock refused: refused", lines)
        self.assertTrue(os.path.isdir(path), lines)
        self.assertFalse(Path(self.main, ".claude/progress").exists(), lines)

    def test_a_failed_copy_keeps_the_worktree_and_its_lock(self) -> None:
        path = self.tree("agent-p3", locked=True)
        with mock.patch.object(WT.progress_keep, "save", side_effect=OSError("disk full")):
            lines = self.sweep()
        self.assertTrue(os.path.isdir(path), lines)
        self.assertIn(f"kept {path}: copying its progress files failed: disk full", lines)
        self.assertTrue(self.locked(path))

    def test_the_sweep_copies_the_progress_files_before_it_removes_the_worktree(self) -> None:
        path = self.tree("agent-p1")
        Path(path, ".claude/progress/tool-fixer-agent-p1.md").rename(Path(path, ".claude/progress/tool-fixer-p1.md"))
        lines = self.sweep()
        self.assertFalse(os.path.isdir(path), lines)
        self.assertTrue(
            any("progress file tool-fixer-p1.md kept in the main checkout" in line for line in lines), lines
        )
        self.assertEqual(Path(self.main, ".claude/progress/tool-fixer-p1.md").read_text(), "10:00 report\n")


if __name__ == "__main__":
    unittest.main()
