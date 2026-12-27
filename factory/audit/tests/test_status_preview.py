"""make status-preview (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


P = load(ROOT / "factory/status/preview.py", "hart_status_preview_test")


def sh(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Preview(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        origin, self.repo = self.tmp / "origin.git", self.tmp / "repo"
        sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=self.tmp)
        sh("git", "clone", "-q", str(origin), str(self.repo), cwd=self.tmp)
        for key, value in (("user.email", "t@example.invalid"), ("user.name", "t")):
            sh("git", "config", key, value, cwd=self.repo)
        sh("git", "checkout", "-q", "-b", "main", cwd=self.repo)
        self.commit("a.txt", "a\n", "init")
        sh("git", "push", "-q", "-u", "origin", "main", cwd=self.repo)
        for branch, name in (("agent/claude/one", "one.txt"), ("agent/claude/two", "two.txt")):
            sh("git", "checkout", "-q", "-b", branch, "main", cwd=self.repo)
            self.commit(name, f"{name}\n", branch)
            sh("git", "push", "-q", "origin", branch, cwd=self.repo)
        sh("git", "checkout", "-q", "main", cwd=self.repo)
        self.origin_refs = sh("git", "ls-remote", "origin", cwd=self.repo)
        self.scratch_dirs = sorted(Path(tempfile.gettempdir()).glob("hart-status-preview-*"))
        P.REPO = self.repo
        self.addCleanup(setattr, P, "REPO", P.CODE)

    def commit(self, name: str, text: str, msg: str) -> None:
        (self.repo / name).write_text(text)
        sh("git", "add", name, cwd=self.repo)
        sh("git", "commit", "-q", "-m", msg, cwd=self.repo)

    def test_branches_and_topics_merge_into_a_local_ref_and_nothing_is_pushed(self) -> None:
        sha, names = P.merged_ref(["one", "agent/claude/two"])
        self.assertEqual(["agent/claude/one", "agent/claude/two"], names)
        self.assertEqual(sha, sh("git", "rev-parse", P.PREVIEW_REF, cwd=self.repo))
        files = sh("git", "ls-tree", "--name-only", sha, cwd=self.repo).split()
        self.assertEqual(["a.txt", "one.txt", "two.txt"], files)
        self.assertEqual(self.origin_refs, sh("git", "ls-remote", "origin", cwd=self.repo))
        self.assertEqual(1, len(sh("git", "worktree", "list", cwd=self.repo).splitlines()))
        self.assertEqual(self.scratch_dirs, sorted(Path(tempfile.gettempdir()).glob("hart-status-preview-*")))

    def test_a_branch_that_holds_main_keeps_mains_merges_on_the_first_parent_line(self) -> None:
        sh("git", "checkout", "-q", "-b", "side", cwd=self.repo)
        self.commit("side.txt", "side\n", "side")
        sh("git", "checkout", "-q", "main", cwd=self.repo)
        sh("git", "merge", "-q", "--no-ff", "--no-edit", "side", cwd=self.repo)
        sh("git", "push", "-q", "origin", "main", cwd=self.repo)
        sh("git", "checkout", "-q", "agent/claude/one", cwd=self.repo)
        sh("git", "merge", "-q", "--no-ff", "--no-edit", "main", cwd=self.repo)
        sh("git", "push", "-q", "origin", "agent/claude/one", cwd=self.repo)
        sha, _ = P.merged_ref(["one"])
        line = sh("git", "rev-list", "--first-parent", sha, cwd=self.repo).split()
        self.assertIn(sh("git", "rev-parse", "origin/main", cwd=self.repo), line)

    def test_an_unknown_branch_or_a_conflict_stops(self) -> None:
        with self.assertRaisesRegex(P.PreviewError, "no branch nope"):
            P.merged_ref(["nope"])
        sh("git", "checkout", "-q", "-b", "agent/claude/clash", "agent/claude/one", cwd=self.repo)
        self.commit("one.txt", "clash\n", "clash")
        sh("git", "push", "-q", "origin", "agent/claude/clash", cwd=self.repo)
        sh("git", "checkout", "-q", "-b", "agent/claude/other", "main", cwd=self.repo)
        self.commit("one.txt", "other\n", "other")
        sh("git", "push", "-q", "origin", "agent/claude/other", cwd=self.repo)
        with self.assertRaisesRegex(P.PreviewError, "agent/claude/other does not merge cleanly"):
            P.merged_ref(["clash", "other"])
        self.assertEqual(1, len(sh("git", "worktree", "list", cwd=self.repo).splitlines()))


class GitFailures(unittest.TestCase):
    def test_an_exit_is_a_preview_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(P.PreviewError, "git status: .*not a git repository"):
                P.git("status", cwd=Path(tmp))

    def test_a_hang_or_missing_git_raises_its_cause(self) -> None:
        for err in (subprocess.TimeoutExpired("git", 120), FileNotFoundError("git")):
            with mock.patch.object(P.git_cmd.subprocess, "run", side_effect=err):
                with self.assertRaises(type(err)) as caught:
                    P.git("status", cwd=Path("/r"))
            self.assertIs(caught.exception, err)


if __name__ == "__main__":
    unittest.main()
