"""make sync-main (tools/agent/sync_main.py): merge origin/main into an agent worktree, leave conflicts to resolve.

Each test builds a bare origin, a main checkout and an agent worktree under its .claude/worktrees/ in a temp folder;
fetches and merges reach only that origin.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


S = load(ROOT / "tools/agent/sync_main.py", "hart_sync_main_test")


def sh(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class SyncMain(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        origin, self.main = self.tmp / "origin.git", self.tmp / "main"
        sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=self.tmp)
        sh("git", "clone", "-q", str(origin), str(self.main), cwd=self.tmp)
        self.configure(self.main)
        sh("git", "checkout", "-q", "-b", "main", cwd=self.main)
        (self.main / "a.txt").write_text("one\ntwo\nthree\n")
        (self.main / "b.txt").write_text("bee\n")
        sh("git", "add", "a.txt", "b.txt", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        sh("git", "push", "-q", "-u", "origin", "main", cwd=self.main)
        self.wt = self.main / ".claude/worktrees/topic"
        sh("git", "worktree", "add", "-q", "-b", "worktree-agent-abc", str(self.wt), "origin/main", cwd=self.main)
        self.configure(self.wt)
        for key in S.DRIVER_KEYS:  # as the session-start hook sets them
            sh("git", "config", key, "true", cwd=self.wt)
        self.out: list[str] = []

    @staticmethod
    def configure(repo: Path) -> None:
        sh("git", "config", "user.email", "t@example.invalid", cwd=repo)
        sh("git", "config", "user.name", "t", cwd=repo)

    def commit(self, repo: Path, name: str, text: str) -> None:
        (repo / name).write_text(text)
        sh("git", "commit", "-q", "-am", f"{repo.name}: {name}", cwd=repo)

    def main_commit(self, name: str, text: str) -> None:
        self.commit(self.main, name, text)
        sh("git", "push", "-q", "origin", "main", cwd=self.main)

    def sync(self, *argv: str, repo: Path | None = None) -> int:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = S.main(list(argv), repo=repo or self.wt, say=self.out.append)
        self.out.append(err.getvalue())
        return code

    def text(self) -> str:
        return "\n".join(self.out)

    def merging(self) -> bool:
        return S.merging(self.wt)

    def conflict(self) -> None:
        self.main_commit("a.txt", "one\nTWO main\nthree\n")
        self.commit(self.wt, "a.txt", "one\ntwo lane\nthree\n")

    def test_a_clean_merge_commits(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        self.commit(self.wt, "a.txt", "one\ntwo lane\nthree\n")
        self.assertEqual(self.sync(), 0, self.text())
        self.assertEqual((self.wt / "b.txt").read_text(), "bee main\n")
        parents = sh("git", "rev-list", "--parents", "-n", "1", "HEAD", cwd=self.wt).split()
        self.assertEqual(len(parents), 3)
        self.assertIn(sh("git", "rev-parse", "origin/main", cwd=self.wt), parents)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.wt), "")
        self.assertIn("merged origin/main", self.text())

    def test_a_missing_hand_tables_driver_is_installed_too(self) -> None:
        """A clone set up before the hand_tables.csv driver has only the pipeline map's key: install runs."""
        sh("git", "config", "--unset", "merge.hand-tables.driver", cwd=self.wt)
        S.ensure_drivers(self.wt, self.out.append)  # this scratch repo has no tools/ops/merge_pipeline_map.py
        self.assertEqual(self.out, [f"merge.hand-tables.driver not set and {S.DRIVER_SCRIPT} is missing; "
                                    f"merging without it"])
        self.out.clear()
        sh("git", "config", "merge.hand-tables.driver", "true", cwd=self.wt)
        S.ensure_drivers(self.wt, self.out.append)
        self.assertEqual(self.out, [])

    def test_up_to_date_says_so(self) -> None:
        self.assertEqual(self.sync(), 0)
        self.assertIn("nothing to merge", self.text())

    def test_a_conflict_stays_in_place_with_its_hunks(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        self.assertTrue(self.merging())
        self.assertIn("<<<<<<<", (self.wt / "a.txt").read_text())
        self.assertIn("a.txt: changed on both sides, 1 hunk(s) at lines 2-6", self.text())
        self.assertEqual(self.sync(), 2)                 # a second plain run refuses the merge in progress
        self.assertIn("merge is in progress", self.text())

    def test_continue_refuses_markers_then_stages_by_name_and_commits(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        (self.wt / "c.txt").write_text("untracked, not staged\n")
        self.assertEqual(self.sync("--continue"), 1)
        self.assertIn("markers are still in", self.text())
        self.assertTrue(self.merging())
        (self.wt / "a.txt").write_text("one\ntwo both\nthree\n")
        self.assertEqual(self.sync("--continue"), 0, self.text())
        self.assertFalse(self.merging())
        self.assertEqual(sh("git", "show", "HEAD:a.txt", cwd=self.wt), "one\ntwo both\nthree")
        self.assertEqual(len(sh("git", "rev-list", "--parents", "-n", "1", "HEAD", cwd=self.wt).split()), 3)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.wt), "?? c.txt")

    def test_continue_stages_a_file_resolved_by_deleting_it(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        sh("git", "rm", "-q", "b.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "drop b", cwd=self.wt)
        self.assertEqual(self.sync(), 1)
        self.assertIn("b.txt: deleted here, no conflict markers", self.text())
        (self.wt / "b.txt").unlink()
        self.assertEqual(self.sync("--continue"), 0, self.text())
        self.assertNotIn("b.txt", sh("git", "ls-files", cwd=self.wt))

    def test_abort_restores_the_branch(self) -> None:
        self.conflict()
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        self.assertEqual(self.sync(), 1)
        self.assertEqual(self.sync("--abort"), 0)
        self.assertFalse(self.merging())
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.wt), head)
        self.assertEqual((self.wt / "a.txt").read_text(), "one\ntwo lane\nthree\n")

    def test_continue_and_abort_need_a_merge(self) -> None:
        self.assertEqual(self.sync("--continue"), 2)
        self.assertEqual(self.sync("--abort"), 2)
        self.assertIn("no merge in progress", self.text())

    def test_refuses_the_main_checkout_and_main(self) -> None:
        self.assertEqual(self.sync(repo=self.main), 2)
        self.assertIn("main checkout", self.text())
        other = self.main / ".claude/worktrees/on-main"
        sh("git", "checkout", "-q", "--detach", cwd=self.main)
        sh("git", "worktree", "add", "-q", str(other), "main", cwd=self.main)
        self.assertEqual(self.sync(repo=other), 2)
        self.assertIn("the branch is main", self.text())
        elsewhere = self.tmp / "elsewhere"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/x", str(elsewhere), "origin/main", cwd=self.main)
        self.assertEqual(self.sync(repo=elsewhere), 2)
        self.assertIn("is not an agent worktree", self.text())

    def test_an_unrelated_local_edit_survives_the_merge(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        (self.wt / "a.txt").write_text("unfinished\n")
        self.assertEqual(self.sync(), 0, self.text())
        self.assertEqual((self.wt / "b.txt").read_text(), "bee main\n")
        self.assertEqual((self.wt / "a.txt").read_text(), "unfinished\n")
        self.assertEqual(sh("git", "show", "HEAD:a.txt", cwd=self.wt), "one\ntwo\nthree")

    def test_git_refuses_a_merge_that_would_overwrite_a_local_edit(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        (self.wt / "b.txt").write_text("unfinished\n")
        self.assertEqual(self.sync(), 2)
        self.assertIn("would be overwritten by merge", self.text())
        self.assertFalse(self.merging())
        self.assertEqual((self.wt / "b.txt").read_text(), "unfinished\n")

    def test_a_resolved_file_may_hold_a_seven_equals_line(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        (self.wt / "a.txt").write_text("Title\n=======\none\ntwo both\nthree\n")
        self.assertEqual(self.sync("--continue"), 0, self.text())
        self.assertFalse(self.merging())

    def test_the_make_target_runs_the_script(self) -> None:
        out = subprocess.run(["make", "-n", "sync-main", "CONTINUE=1"], cwd=ROOT, capture_output=True, text=True)
        self.assertIn("tools/agent/sync_main.py --continue", out.stdout)


if __name__ == "__main__":
    unittest.main()
