"""The sweep's rule for a worktree whose PR closed unmerged (factory/agent/worktree_closed.py); wiki/AGENTS_GIT.md."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
BRANCH = "agent/claude/x"
CLOSED_AT = "2026-01-01T12:00:00Z"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # why: dataclasses look the module up by name
    spec.loader.exec_module(mod)
    return mod


WT = _load("hart_worktrees_closed_test", ROOT / "factory/agent/worktrees.py")
mock.patch.object(WT, "PrSearch", return_value=mock.Mock(result=lambda: None)).start()  # why: GitHub is mocked
hartlib.root.use("factory/audit/tests")
from host_case import hermetic  # noqa: E402

HOOK = _load("hart_worktree_sweep_closed_test", ROOT / ".claude/hooks/worktree_sweep.py")


def git(*args: str, cwd: str) -> str:
    return subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True, text=True).stdout.strip()


class ClosedUnmerged(unittest.TestCase):
    def setUp(self) -> None:
        hermetic(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = os.path.realpath(tmp.name)
        self.origin, self.main, self.wt = f"{base}/origin.git", f"{base}/repo", f"{base}/wt"
        git("init", "-q", "--bare", "-b", "main", self.origin, cwd=base)
        git("clone", "-q", self.origin, self.main, cwd=base)
        git("config", "user.email", "t@example.invalid", cwd=self.main)
        git("config", "user.name", "t", cwd=self.main)
        git("checkout", "-q", "-b", "main", cwd=self.main)
        git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)
        git("push", "-q", "origin", "main", cwd=self.main)
        git("worktree", "add", "-q", "-b", BRANCH, self.wt, cwd=self.main)
        self.head = self.commit("f.txt")
        git("push", "-q", "origin", BRANCH, cwd=self.wt)
        git("update-ref", "refs/pull/7/head", self.head, cwd=self.origin)  # why: GitHub keeps a closed PR's head
        self.open: frozenset[str] | None = frozenset()
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}))

    def commit(self, name: str) -> str:
        Path(self.wt, name).write_text(f"{name}\n", encoding="utf-8")
        git("add", name, cwd=self.wt)
        git("commit", "-q", "-m", name, cwd=self.wt)
        return git("rev-parse", "HEAD", cwd=self.wt)

    def delete_remote_branch(self) -> None:
        git("push", "-q", "origin", "--delete", BRANCH, cwd=self.main)

    def sweep(self) -> list[str]:
        closed = {
            BRANCH: [
                {"headRefName": BRANCH, "headRefOid": self.head, "number": 7, "closedAt": CLOSED_AT, "state": "CLOSED"}
            ]
        }
        with (
            mock.patch.object(WT, "ROOT", Path(self.main)),
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: {}),
            mock.patch.object(WT, "open_branches", lambda main, limit=1000: self.open),
            mock.patch.object(WT.worktree_closed, "closed_by_branch", lambda main, limit=1000: closed),
            mock.patch.object(WT.shutil, "which", lambda name: "/usr/bin/gh"),
        ):
            return WT.sweep()

    def test_a_clean_worktree_whose_branch_is_gone_is_removed_and_reported(self) -> None:
        self.delete_remote_branch()
        lines = self.sweep()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"removed {self.wt} ({BRANCH}, its PR #7 closed unmerged"), lines)
        self.assertFalse(os.path.exists(self.wt))
        self.assertEqual(git("branch", "--list", BRANCH, cwd=self.main), "")
        self.assertIn("removed 1, kept 0", HOOK.summary(lines, []))

    def test_a_branch_still_on_origin_needs_a_look(self) -> None:
        lines = self.sweep()
        self.assertEqual(
            lines,
            [
                f"kept {self.wt} ({BRANCH}): its PR #7 closed unmerged, and its branch is still on "
                "origin: delete it there or reopen the PR"
            ],
        )
        self.assertTrue(os.path.exists(self.wt))
        self.assertIn("1 need a look: wt", HOOK.summary(lines, []))

    def test_uncommitted_changes_keep_it(self) -> None:
        self.delete_remote_branch()
        Path(self.wt, "scratch.txt").write_text("work\n", encoding="utf-8")
        lines = self.sweep()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("kept") and "uncommitted or untracked changes" in lines[0], lines)
        self.assertTrue(os.path.exists(self.wt))

    def test_commits_after_the_closed_head_on_no_remote_keep_it(self) -> None:
        self.delete_remote_branch()
        self.commit("later.txt")
        lines = self.sweep()
        self.assertEqual(
            lines, [f"kept {self.wt} ({BRANCH}): its PR #7 closed unmerged, and it has commits on no remote"]
        )
        self.assertTrue(os.path.exists(self.wt))

    def test_a_head_behind_the_closed_pr_head_goes(self) -> None:
        later = self.commit("later.txt")
        git("push", "-q", "-f", "origin", f"{later}:refs/pull/7/head", cwd=self.wt)
        git("reset", "-q", "--hard", self.head, cwd=self.wt)
        self.delete_remote_branch()
        lines = self.sweep()
        self.assertTrue(lines and lines[0].startswith("removed"), lines)

    REUSED = "its branch's earlier PR is closed or merged; it goes once untouched for 6 hour(s)"

    def test_a_new_worktree_on_main_that_reuses_the_topic_name_waits_for_the_idle_rule(self) -> None:
        git("reset", "-q", "--hard", "origin/main", cwd=self.wt)
        self.delete_remote_branch()
        self.assertEqual(self.sweep(), [f"waiting {self.wt} ({BRANCH}): {self.REUSED}"])
        self.assertTrue(os.path.exists(self.wt))

    def test_a_closed_pr_with_no_head_named_leaves_a_worktree_on_main(self) -> None:
        git("reset", "-q", "--hard", "origin/main", cwd=self.wt)
        self.delete_remote_branch()
        self.head = ""
        self.assertEqual(self.sweep(), [f"waiting {self.wt} ({BRANCH}): {self.REUSED}"])
        self.assertTrue(os.path.exists(self.wt))

    def test_a_live_sessions_lock_keeps_it(self) -> None:
        self.delete_remote_branch()
        git("worktree", "lock", "--reason", f"claude agent wt (pid {os.getpid()})", self.wt, cwd=self.main)
        lines = self.sweep()
        self.assertEqual(lines, [f"waiting {self.wt} ({BRANCH}): locked"])
        self.assertTrue(os.path.exists(self.wt))

    def test_an_open_pr_on_the_branch_is_listed_as_waiting(self) -> None:
        self.delete_remote_branch()
        self.open = frozenset({BRANCH})
        self.assertEqual(self.sweep(), [f"waiting {self.wt} ({BRANCH}): its PR is open; it goes once the PR is merged"])
        self.assertTrue(os.path.exists(self.wt))

    def test_no_answer_on_open_prs_waits(self) -> None:
        self.delete_remote_branch()
        self.open = None
        lines = self.sweep()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("waiting") and "GitHub did not say" in lines[0], lines)
        self.assertTrue(os.path.exists(self.wt))

    def test_an_unreadable_origin_waits(self) -> None:
        self.delete_remote_branch()
        git("remote", "set-url", "origin", self.origin + "-gone", cwd=self.main)
        lines = self.sweep()
        self.assertEqual(lines, [f"waiting {self.wt} ({BRANCH}): its PR #7 closed unmerged; origin could not be read"])
        self.assertTrue(os.path.exists(self.wt))

    def test_a_merged_pr_wins_over_a_closed_one(self) -> None:
        self.delete_remote_branch()
        self.commit("later.txt")
        merged = {BRANCH: [{"headRefOid": self.head, "mergedAt": CLOSED_AT}]}
        with mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: merged):
            closed = {BRANCH: [{"headRefName": BRANCH, "number": 7, "closedAt": CLOSED_AT, "state": "CLOSED"}]}
            with (
                mock.patch.object(WT, "ROOT", Path(self.main)),
                mock.patch.object(WT, "open_branches", lambda main, limit=1000: frozenset()),
                mock.patch.object(WT.worktree_closed, "closed_by_branch", lambda main, limit=1000: closed),
                mock.patch.object(WT.shutil, "which", lambda name: "/usr/bin/gh"),
            ):
                lines = WT.sweep()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("its PR is merged, but", lines[0])


class ClosedBatch(unittest.TestCase):
    def test_merged_prs_in_the_closed_list_are_left_out(self) -> None:
        out = (
            '[{"headRefName":"a","headRefOid":"1","number":1,"closedAt":"x","state":"MERGED"},'
            '{"headRefName":"b","headRefOid":"2","number":2,"closedAt":"x","state":"CLOSED"}]'
        )
        done = subprocess.CompletedProcess([], 0, out, "")
        with mock.patch.object(WT.worktree_closed.subprocess, "run", return_value=done):
            self.assertEqual(list(WT.worktree_closed.closed_by_branch("/x")), ["b"])

    def test_a_gh_failure_or_odd_answer_is_none(self) -> None:
        for done in (subprocess.CompletedProcess([], 1, "", "no"), subprocess.CompletedProcess([], 0, "{}", "")):
            with mock.patch.object(WT.worktree_closed.subprocess, "run", return_value=done):
                self.assertIsNone(WT.worktree_closed.closed_by_branch("/x"))


if __name__ == "__main__":
    unittest.main()
