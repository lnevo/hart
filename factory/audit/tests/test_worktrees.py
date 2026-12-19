"""Agent worktrees: the sweep removes only merged, clean worktrees; the main checkout stays on main.

Temporary repos stand in for hart; GitHub is replaced by a dict of merged PR heads, so nothing here touches the network.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from contextlib import redirect_stderr
from datetime import datetime, timedelta, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from worktrees_case import ROOT, WT, sh  # noqa: E402
from host_case import hermetic  # noqa: E402
from repo_template import RepoTemplate, forget_cached_git  # noqa: E402


class Repo(unittest.TestCase):
    """A repo that uses agent worktrees (it holds factory/agent/worktrees.py) plus one worktree."""

    template: RepoTemplate

    @classmethod
    def setUpClass(cls) -> None:
        cls.template = RepoTemplate(cls.build)
        cls.addClassCleanup(cls.template.close)

    @staticmethod
    def build(tmp: Path) -> None:
        main = str(tmp / "repo")
        os.makedirs(main + "/factory/agent")
        sh("git", "init", "-q", "-b", "main", main, cwd=str(tmp))
        sh("git", "config", "user.email", "t@example.invalid", cwd=main)
        sh("git", "config", "user.name", "t", cwd=main)
        Path(main, "factory/agent/worktrees.py").write_text("# marker\n")
        Path(main, ".gitignore").write_text("local.txt\n")
        sh("git", "add", ".", cwd=main)
        sh("git", "commit", "-q", "-m", "init", cwd=main)
        wt = str(tmp / "wt")
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/x", wt, cwd=main)
        Path(wt, "f.txt").write_text("work\n")
        sh("git", "add", "f.txt", cwd=wt)
        sh("git", "commit", "-q", "-m", "work", cwd=wt)

    def setUp(self) -> None:
        hermetic(self)
        tmp = self.template.fresh()
        forget_cached_git(WT.worktree_git)
        self.main = str(tmp / "repo")
        self.wt = str(tmp / "wt")
        self.head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}))  # why: never the real event log


LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)
IDENT = ("-c", "user.email=t@example.invalid", "-c", "user.name=t")


class GitErrors(unittest.TestCase):
    """git() raises GitCommandError with the command and stderr; callers that expect a failure say what it means."""

    def test_failure_names_command_folder_and_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(WT.GitCommandError, r"git status --porcelain failed in .*not a git repository"):
                WT.git("status", "--porcelain", cwd=tmp)

    def test_timeout_and_missing_git_keep_their_cause(self) -> None:
        for err in (subprocess.TimeoutExpired("git", 60), FileNotFoundError("git")):
            with mock.patch.object(WT.subprocess, "run", side_effect=err):
                with self.assertRaises(WT.GitCommandError) as caught:
                    WT.git("status")
            self.assertIs(caught.exception.__cause__, err)

    def test_unreadable_checkout_counts_as_dirty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(WT.is_dirty(tmp))

    def test_unset_default_branch_and_missing_branch_are_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(WT.default_branch(tmp))
            self.assertIsNone(WT.branch_head("agent/x", tmp))

    def test_main_prints_one_error_line(self) -> None:
        err = io.StringIO()
        with (
            mock.patch.object(WT, "worktrees", side_effect=WT.GitCommandError("git worktree list failed in /x: boom")),
            redirect_stderr(err),
        ):
            self.assertEqual(WT.main(["sweep", "--dry-run"]), 1)
        self.assertEqual(err.getvalue(), "error: git worktree list failed in /x: boom\n")

    def test_main_reports_a_bad_topic_in_one_line(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(WT.main(["new", "Bad Topic"]), 1)
        self.assertEqual(
            err.getvalue(), "error: topic must be lower-case letters and digits, words joined by - or _: 'Bad Topic'\n"
        )


class SweepGoesOn(unittest.TestCase):
    """A broken submodule or a failed cleanup after a removal is one line; the sweep carries on."""

    def test_a_broken_submodule_is_left_and_the_next_is_swept(self) -> None:
        main = WT.Worktree("/repo", "abc", "main")

        def trees(cwd=None):
            if cwd == "/repo/sub/a":
                raise WT.GitCommandError("git worktree list --porcelain failed in /repo/sub/a: fatal: broken")
            return [main]

        with (
            mock.patch.object(WT, "worktrees", side_effect=trees),
            mock.patch.object(WT.shutil, "which", return_value="/bin/gh"),
            mock.patch.object(WT, "submodule_repos", return_value=["/repo/sub/a", "/repo/sub/b"]),
            mock.patch.object(WT, "default_branch", return_value="main"),
            mock.patch.object(WT, "sweep_repo", side_effect=lambda m, *a: [f"swept {m}"]),
        ):
            lines = WT.sweep()
        self.assertEqual(
            lines,
            [
                "swept /repo",
                "left this submodule for the next sweep: git worktree list --porcelain failed in /repo/sub/a: "
                "fatal: broken [submodule sub/a]",
                "swept /repo/sub/b [submodule sub/b]",
            ],
        )

    def test_a_failed_branch_delete_is_a_note_on_the_removed_line(self) -> None:
        tree = WT.Worktree("/repo/.claude/worktrees/x", "abc", "agent/claude/x")

        def fake_git(*args, cwd=None):
            if args[:2] == ("branch", "-D"):
                raise WT.GitCommandError("git branch -D agent/claude/x failed in /repo: error: locked")
            return ""

        with (
            mock.patch.object(WT, "git", side_effect=fake_git),
            mock.patch.object(WT, "branch_head", return_value="abc"),
        ):
            self.assertEqual(
                WT.after_removal(tree, "/repo"),
                ["branch delete failed: git branch -D agent/claude/x failed in /repo: error: locked"],
            )
        with (
            mock.patch.object(WT, "git", side_effect=WT.GitCommandError("git worktree prune failed in /repo: x")),
            mock.patch.object(WT, "branch_head", return_value=None),
        ):
            self.assertEqual(
                WT.after_removal(tree, "/repo"), ["worktree prune failed: git worktree prune failed in /repo: x"]
            )


class Plan(Repo):
    def trees(self):
        return WT.worktrees(self.main)

    def merged(self, when=LONG_AGO):
        return lambda tree: when if tree.branch == "agent/claude/x" else None

    def test_merged_clean_worktree_is_removed(self) -> None:
        remove, kept = WT.plan(self.trees(), WT.Rules(self.merged(), WT.is_dirty), [])
        self.assertEqual([t.path for t in remove], [self.wt])
        self.assertEqual(kept, [])

    def test_open_work_is_not_planned(self) -> None:
        remove, kept = WT.plan(self.trees(), WT.Rules(lambda tree: None, WT.is_dirty), [])
        self.assertEqual((remove, kept), ([], []))

    def test_dirty_kept_and_own_or_project_dir_kept(self) -> None:
        Path(self.wt, "new.txt").write_text("unsaved\n")
        remove, kept = WT.plan(self.trees(), WT.Rules(self.merged(), WT.is_dirty), [])
        self.assertEqual((remove, len(kept)), ([], 1))
        os.remove(Path(self.wt, "new.txt"))
        for keep in ([self.wt + "/sub"], ["/elsewhere", self.wt]):
            remove, kept = WT.plan(self.trees(), WT.Rules(self.merged(), WT.is_dirty), keep)
            self.assertEqual((remove, len(kept)), ([], 1), keep)

    def test_recent_merge_waits_for_the_grace_period(self) -> None:
        now = datetime.now(UTC)
        remove, kept = WT.plan(self.trees(), WT.Rules(self.merged(now - timedelta(minutes=5)), WT.is_dirty), [], now)
        self.assertEqual((remove, len(kept)), ([], 1))
        late = WT.Rules(self.merged(now - WT.GRACE - timedelta(minutes=1)), WT.is_dirty)
        remove, _ = WT.plan(self.trees(), late, [], now)
        self.assertEqual(len(remove), 1)

    def test_the_landed_worktree_skips_only_the_grace_period(self) -> None:
        now = datetime.now(UTC)
        just = self.merged(now - timedelta(minutes=1))
        remove, _ = WT.plan(self.trees(), WT.Rules(just, WT.is_dirty, landed=lambda t: True), [], now)
        self.assertEqual([t.path for t in remove], [self.wt])
        remove, kept = WT.plan(self.trees(), WT.Rules(just, WT.is_dirty, landed=lambda t: False), [], now)
        self.assertEqual((remove, len(kept)), ([], 1))
        Path(self.wt, "new.txt").write_text("unsaved\n")
        remove, kept = WT.plan(self.trees(), WT.Rules(just, WT.is_dirty, landed=lambda t: True), [], now)
        self.assertEqual((remove, kept[0][1]), ([], "merged, but has uncommitted or untracked changes"))
        os.remove(Path(self.wt, "new.txt"))
        remove, _ = WT.plan(self.trees(), WT.Rules(just, WT.is_dirty, landed=lambda t: True), [self.wt], now)
        self.assertEqual(remove, [])

    def test_main_checkout_is_never_planned(self) -> None:
        remove, _ = WT.plan(self.trees(), WT.Rules(lambda tree: LONG_AGO, WT.is_dirty), [])
        self.assertNotIn(self.main, [t.path for t in remove])


class MergedAt(Repo):
    def tree(self):
        return next(t for t in WT.worktrees(self.main) if t.path == self.wt)

    def pr(self, oid):
        return [{"headRefOid": oid, "mergedAt": "2026-11-10T12:00:00Z"}]

    def test_exact_head_and_descendant_head_count(self) -> None:
        self.assertIsNotNone(WT.merged_at(self.tree(), self.main, self.pr(self.head)))
        # GitHub "Update branch" adds a commit on top before the merge: local HEAD is its ancestor
        sh("git", "commit", "-q", "--allow-empty", "-m", "update", cwd=self.wt)
        later = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        sh("git", "reset", "-q", "--hard", "HEAD~1", cwd=self.wt)
        self.assertIsNotNone(WT.merged_at(self.tree(), self.main, self.pr(later)))

    def test_local_work_after_the_merge_counts_as_open(self) -> None:
        merged = self.head
        sh("git", "commit", "-q", "--allow-empty", "-m", "more", cwd=self.wt)
        self.assertIsNone(WT.merged_at(self.tree(), self.main, self.pr(merged)))
        self.assertIsNone(WT.merged_at(self.tree(), self.main, []))


class Detached(Repo):
    """A detached worktree is judged by whether its commit is on the default branch and how long it sat idle."""

    def setUp(self) -> None:
        super().setUp()
        # origin/main stands in for the default branch: point it at main's commit.
        sh("git", "update-ref", "refs/remotes/origin/main", "main", cwd=self.main)
        self.det = self.wt + "-detached"
        sh("git", "worktree", "add", "-q", "--detach", self.det, "main", cwd=self.main)

    def tree(self):
        return next(t for t in WT.worktrees(self.main) if t.path == self.det)

    def test_idle_detached_on_main_counts_as_merged(self) -> None:
        later = datetime.now(UTC) + WT.idle_limit(self.det) + timedelta(minutes=1)
        self.assertIsNotNone(WT.merged_at(self.tree(), self.main, [], base="origin/main", now=later))

    def test_recent_detached_waits(self) -> None:
        self.assertIsNone(WT.merged_at(self.tree(), self.main, [], base="origin/main"))

    def test_detached_with_its_own_commit_is_never_merged(self) -> None:
        sh("git", "commit", "-q", "--allow-empty", "-m", "local", cwd=self.det)
        later = datetime.now(UTC) + WT.idle_limit(self.det) + timedelta(days=30)
        self.assertIsNone(WT.merged_at(self.tree(), self.main, [], base="origin/main", now=later))
        self.assertIsNone(WT.merged_at(self.tree(), self.main, [], base=None, now=later))

    def test_kept_worktrees_say_why(self) -> None:
        trees = WT.worktrees(self.main)
        why = lambda t: "detached reason" if t.path == self.det else None  # noqa: E731
        remove, kept = WT.plan(trees, WT.Rules(lambda t: None, WT.is_dirty, why), [])
        self.assertEqual(remove, [])
        self.assertEqual([(t.path, r) for t, r in kept], [(self.det, "detached reason")])

    def test_sweep_reports_a_fresh_detached_worktree(self) -> None:
        saved = (WT.ROOT, WT.merged_by_branch)
        WT.ROOT, WT.merged_by_branch = Path(self.wt), lambda main, limit=1000: {}
        try:
            run = WT.SweepRun(False, [], None, WT.Clock())
            lines = WT.sweep_repo(self.main, WT.worktrees(self.main), run, WT.Scope(None))
        finally:
            WT.ROOT, WT.merged_by_branch = saved
        self.assertTrue(any(self.det in l and "detached" in l for l in lines), lines)

    def test_missing_folder_is_skipped_not_fatal(self) -> None:
        shutil.rmtree(self.det)
        later = datetime.now(UTC) + WT.idle_limit(self.det) + timedelta(minutes=1)
        self.assertIsNone(WT.merged_at(self.tree(), self.main, [], base="origin/main", now=later))

    def test_stopped_operation_keeps_it(self) -> None:
        gitdir = sh("git", "rev-parse", "--path-format=absolute", "--git-dir", cwd=self.det)
        Path(gitdir, "BISECT_LOG").write_text("bisect\n")
        later = datetime.now(UTC) + WT.idle_limit(self.det) + timedelta(minutes=1)
        self.assertIsNone(WT.merged_at(self.tree(), self.main, [], base="origin/main", now=later))


class Sweep(Repo):
    def sweep(self, merged, budget=None, by_branch=None):
        """Sweep with GitHub replaced: `merged(tree)` answers per worktree, or `by_branch` stands in for the batch."""
        saved = (WT.ROOT, WT.merged_at, WT.merged_by_branch)
        WT.ROOT, WT.merged_by_branch = Path(self.wt), lambda main, limit=1000: by_branch
        if merged is not None:
            WT.merged_at = lambda tree, main, prs=None, **kw: merged(tree)
        try:
            return WT.sweep(budget=budget)
        finally:
            WT.ROOT, WT.merged_at, WT.merged_by_branch = saved

    def test_sweep_removes_worktree_and_branch(self) -> None:
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        self.assertFalse(os.path.exists(self.wt))
        self.assertEqual(sh("git", "branch", "--list", "agent/claude/x", cwd=self.main), "")

    def test_a_pr_body_file_alone_does_not_keep_a_merged_worktree(self) -> None:
        Path(self.wt, "pr-body.md").write_text("body\n")
        Path(self.wt, "pr-body-u-l10.md").write_text("body\n")
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        self.assertFalse(os.path.exists(self.wt))

    def test_any_other_untracked_file_still_keeps_it_within_a_day(self) -> None:
        os.makedirs(Path(self.wt, "notes"))
        hours_ago = datetime.now(UTC) - timedelta(hours=2)
        for extra in ("notes.md", "notes/pr-body.md", "pr-body.txt"):
            with self.subTest(extra):
                Path(self.wt, "pr-body.md").write_text("body\n")
                Path(self.wt, extra).write_text("work\n")
                lines = self.sweep(lambda t: hours_ago if t.branch == "agent/claude/x" else None)
                self.assertTrue(any("untracked" in line for line in lines), lines)
                self.assertTrue(Path(self.wt, "pr-body.md").exists())
                os.remove(Path(self.wt, extra))

    def ignore(self, *patterns: str) -> None:
        Path(self.main, ".git/info/exclude").write_text("".join(f"{p}\n" for p in patterns))

    def test_a_merged_clean_worktree_with_an_ignored_work_file_is_kept(self) -> None:
        self.ignore("*.csv", "/media")
        Path(self.wt, "out.csv").write_text("scratch output\n")
        os.makedirs(self.wt + "/media")  # why: a real folder where the mirror link goes holds the worktree's own files
        Path(self.wt, "media/photo.jpg").write_text("work\n")
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertEqual(
            lines,
            [f"kept {self.wt} (agent/claude/x): it has gitignored files that removal would delete: media, out.csv"],
        )
        self.assertTrue(Path(self.wt, "out.csv").exists())
        self.assertNotEqual(sh("git", "branch", "--list", "agent/claude/x", cwd=self.main), "")

    def test_mirror_links_caches_tool_output_and_progress_notes_alone_do_not_keep_it(self) -> None:
        self.ignore("/media", "__pycache__/", "/.cache/", "/.claude/progress/", "/.claude/logs/")
        os.symlink(self.main, self.wt + "/media")
        for rel in ("tools/__pycache__/a.pyc", ".cache/hart/stamp", ".claude/logs/worktree-sweep.log"):
            os.makedirs(os.path.dirname(f"{self.wt}/{rel}"), exist_ok=True)
            Path(self.wt, rel).write_text("x\n")
        os.makedirs(self.wt + "/.claude/progress")
        Path(self.wt, ".claude/progress/process-engineer-x.md").write_text("note\n")
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        self.assertFalse(os.path.exists(self.wt))
        self.assertTrue(Path(self.main, ".claude/progress/process-engineer-x.md").exists())

    def test_a_progress_file_that_is_not_a_saved_note_keeps_it(self) -> None:
        self.ignore("/.claude/progress/")
        os.makedirs(self.wt + "/.claude/progress/raw")
        Path(self.wt, ".claude/progress/raw/data.txt").write_text("work\n")
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertIn("gitignored files that removal would delete: .claude/progress/raw", lines[0])
        self.assertTrue(os.path.isdir(self.wt))

    def lock(self, reason: str) -> None:
        sh("git", "worktree", "lock", "--reason", reason, self.wt, cwd=self.main)

    def lock_text(self) -> str:
        return next((t.lock_reason for t in WT.worktrees(self.main) if t.path == self.wt and t.locked), "")

    def test_a_dead_sessions_lock_is_lifted_and_the_worktree_removed(self) -> None:
        self.lock("claude agent agent-x (pid 111 start Sat Nov 21 14:25:32 2026)")
        with (
            mock.patch.object(WT, "pid_running", return_value=False),
            mock.patch.object(WT, "idle_since", return_value=LONG_AGO),
        ):
            lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        self.assertFalse(os.path.exists(self.wt))

    def test_a_live_sessions_lock_keeps_the_worktree(self) -> None:
        self.lock(f"claude agent agent-x (pid {os.getpid()})")
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(os.path.exists(self.wt))
        self.assertTrue(any("locked" in l for l in lines), lines)

    def test_a_refused_removal_puts_the_lock_back(self) -> None:
        reason = "claude agent agent-x (pid 111 start Sat Nov 21 14:25:32 2026)"
        self.lock(reason)
        with (
            mock.patch.object(WT, "pid_running", return_value=False),
            mock.patch.object(WT, "idle_since", return_value=LONG_AGO),
            mock.patch.object(WT, "remove_worktree", return_value="refused for the test"),
        ):
            lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(os.path.exists(self.wt))
        self.assertTrue(any("refused for the test" in l for l in lines), lines)
        self.assertEqual(self.lock_text(), reason)

    def test_make_readys_lane_lock_is_lifted_once_the_pr_merged(self) -> None:
        self.lock("hart: lane branch agent/claude/x")
        self.assertFalse(WT.lock_held(WT.worktrees(self.main)[1]))
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        self.assertFalse(os.path.exists(self.wt))

    def test_make_readys_lane_lock_keeps_an_open_prs_worktree(self) -> None:
        self.lock("hart: lane branch agent/claude/x")
        self.sweep(lambda t: None)
        self.assertTrue(os.path.exists(self.wt))
        self.assertEqual("hart: lane branch agent/claude/x", self.lock_text())

    def test_make_readys_lane_lock_binds_while_the_claude_session_it_kept_runs(self) -> None:
        self.lock(f"hart: lane branch agent/claude/x; was: claude agent wf_x (pid {os.getpid()})")
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(os.path.exists(self.wt))
        self.assertTrue(any("locked" in l for l in lines), lines)

    def test_a_foreign_lock_still_waits(self) -> None:
        self.lock("owner: kept for the test")
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(os.path.exists(self.wt))
        self.assertTrue(any("locked" in l for l in lines), lines)
        self.assertEqual("owner: kept for the test", self.lock_text())

    def add_submodule(self) -> str:
        """Give the worktree a checked-out submodule cloned from a local 'remote' repo; return its path."""
        src = os.path.dirname(self.main) + "/subsrc"
        sh("git", "init", "-q", "-b", "main", src, cwd=os.path.dirname(self.main))
        sh("git", *IDENT, "commit", "-q", "--allow-empty", "-m", "s", cwd=src)
        sh("git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", src, "ext/sub", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "submodule", cwd=self.wt)
        return self.wt + "/ext/sub"

    def test_sweep_removes_a_clean_worktree_with_a_submodule(self) -> None:
        self.add_submodule()
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        self.assertFalse(os.path.exists(self.wt))

    def subcommit(self, sub: str, msg: str) -> None:
        sh("git", *IDENT, "commit", "-q", "--allow-empty", "-m", msg, cwd=sub)

    def assert_kept(self, reason: str) -> None:
        lines = self.sweep(lambda t: LONG_AGO if t.branch == "agent/claude/x" else None)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("kept"), lines)
        self.assertIn(reason, lines[0])
        self.assertTrue(os.path.exists(self.wt + "/ext/sub"))

    def test_sweep_keeps_a_submodule_commit_that_is_on_no_remote(self) -> None:
        sub = self.add_submodule()
        self.subcommit(sub, "local only")
        sh("git", "commit", "-q", "-am", "bump", cwd=self.wt)  # the worktree itself stays clean
        self.assert_kept("submodule ext/sub has commits on no remote branch")

    def test_sweep_keeps_an_unpushed_submodule_branch_behind_a_pushed_head(self) -> None:
        sub = self.add_submodule()
        pushed = sh("git", "rev-parse", "HEAD", cwd=sub)
        sh("git", "checkout", "-q", "-b", "side", cwd=sub)
        self.subcommit(sub, "side work")
        sh("git", "checkout", "-q", "--detach", pushed, cwd=sub)  # HEAD back on the remote's commit
        self.assert_kept("submodule ext/sub has commits on no remote branch")

    def test_sweep_keeps_a_submodule_stash(self) -> None:
        sub = self.add_submodule()
        Path(sub, "scratch.txt").write_text("x\n")
        sh("git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "stash", "push", "-q", "-u", cwd=sub)
        self.assert_kept("submodule ext/sub has a stash")

    def test_other_refusals_are_not_forced(self) -> None:
        self.add_submodule()
        saved = WT.git_run
        WT.git_run = lambda *a, cwd=None: subprocess.CompletedProcess(a, 1, "", "fatal: some other reason")
        try:
            self.assertEqual(
                WT.remove_worktree(self.wt, self.main), "git worktree remove refused: fatal: some other reason"
            )
        finally:
            WT.git_run = saved
        self.assertTrue(os.path.exists(self.wt))

    def test_spent_budget_leaves_removals_for_the_next_sweep(self) -> None:
        lines = self.sweep(lambda t: LONG_AGO, budget=-1)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("left 1 merged worktree(s) for the next sweep"), lines)
        self.assertTrue(os.path.exists(self.wt))

    def test_planning_time_does_not_count_against_the_budget(self) -> None:
        def slow(tree):
            time.sleep(0.3)
            return LONG_AGO

        lines = self.sweep(slow, budget=0.2)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)

    def test_one_batched_answer_feeds_every_worktree(self) -> None:
        with mock.patch.object(WT, "open_branches", lambda main, limit=1000: None):
            self.assertEqual(self.sweep(None, by_branch={}), [self.unknown()])  # no merged PR, GitHub unread: listed
        by_branch = {"agent/claude/x": [{"headRefOid": self.head, "mergedAt": "2026-01-01T00:00:00Z"}]}
        lines = self.sweep(None, by_branch=by_branch)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)

    def unknown(self) -> str:
        return f"waiting {self.wt} (agent/claude/x): GitHub did not say whether its branch has a PR"

    def test_sweep_keeps_unmerged_worktree(self) -> None:
        with mock.patch.object(WT, "open_branches", lambda main, limit=1000: None):
            self.assertEqual(self.sweep(lambda t: None), [self.unknown()])
        self.assertTrue(os.path.exists(self.wt))

    def test_topic_must_be_a_valid_branch_word(self) -> None:
        for bad in ("fix..ids", "x.lock", "x.", "Bad", "a b", "-x"):
            with self.assertRaises(WT.WorktreeError, msg=bad):
                WT.new(bad, "claude")


class New(Repo):
    def test_new_worktree_is_on_an_agent_branch_and_clean(self) -> None:
        origin = self.main + "-origin.git"
        sh("git", "clone", "-q", "--bare", self.main, origin, cwd=self.main)
        sh("git", "remote", "add", "origin", origin, cwd=self.main)
        os.makedirs(self.main + "/ops/hart-ops/.venv")  # a gitignored mirror to link
        saved = WT.ROOT
        WT.ROOT = Path(self.main)
        try:
            path = WT.new("probe", "claude")
            with self.assertRaises(WT.WorktreeError):
                WT.new("Bad Topic", "claude")
        finally:
            WT.ROOT = saved
        self.assertEqual(path, Path(self.main, ".claude/worktrees/probe"))
        self.assertEqual(sh("git", "branch", "--show-current", cwd=str(path)), "agent/claude/probe")
        self.assertTrue(Path(path, "ops/hart-ops/.venv").is_symlink())
        self.assertEqual(sh("git", "status", "--porcelain", cwd=str(path)), "")

    def new_with_submodule(self, url_ok: bool) -> tuple[Path, str]:
        """Commit a submodule ext/sub to main, push it to a bare origin, and run new() with it as a check
        submodule; return the new worktree and what new() wrote to stderr."""
        src = os.path.dirname(self.main) + "/subsrc"
        sh("git", "init", "-q", "-b", "main", src, cwd=os.path.dirname(self.main))
        sh("git", *IDENT, "commit", "-q", "--allow-empty", "-m", "s", cwd=src)
        sh("git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", src, "ext/sub", cwd=self.main)
        sh("git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "-m", "sub", cwd=self.main)
        origin = self.main + "-origin.git"
        sh("git", "clone", "-q", "--bare", self.main, origin, cwd=self.main)
        sh("git", "remote", "add", "origin", origin, cwd=self.main)
        if not url_ok:
            shutil.rmtree(src)
        n = int(os.environ.get("GIT_CONFIG_COUNT", "0"))  # add to the caller's own config entries, not over them
        env = {
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "protocol.file.allow",
            f"GIT_CONFIG_VALUE_{n}": "always",
        }
        err = io.StringIO()
        with (
            mock.patch.object(WT, "ROOT", Path(self.main)),
            mock.patch.object(WT, "CHECK_SUBMODULES", ("ext/sub",)),
            mock.patch.dict(os.environ, env),
            redirect_stderr(err),
        ):
            path = WT.new("probe", "claude")
        return path, err.getvalue()

    def test_new_checks_out_the_check_submodules(self) -> None:
        path, err = self.new_with_submodule(url_ok=True)
        self.assertTrue(Path(path, "ext/sub/.git").exists(), err)
        self.assertEqual(err, "")
        gitdir = sh("git", "rev-parse", "--absolute-git-dir", cwd=str(path) + "/ext/sub")
        self.assertFalse(Path(gitdir, "objects/info/alternates").exists(), "the borrowed objects were not copied in")

    def test_submodules_checks_out_a_missing_one_in_an_existing_worktree(self) -> None:
        path, _ = self.new_with_submodule(url_ok=True)
        sh("git", "submodule", "deinit", "-q", "-f", "ext/sub", cwd=str(path))
        self.assertFalse(Path(path, "ext/sub/.git").exists())
        n = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
        env = {
            "GIT_CONFIG_COUNT": str(n + 1),
            f"GIT_CONFIG_KEY_{n}": "protocol.file.allow",
            f"GIT_CONFIG_VALUE_{n}": "always",
        }
        code, err = self.run_submodules(path, env)
        self.assertEqual(code, 0, err)
        self.assertTrue(Path(path, "ext/sub/.git").exists(), err)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=str(path)), "")
        with mock.patch.object(WT, "init_submodule", side_effect=AssertionError("fetched again")):
            self.assertEqual(self.run_submodules(path, env)[0], 0)  # checked out already: left alone

    def test_make_wt_submodules_runs_the_submodules_command_on_the_current_folder(self) -> None:
        dry = subprocess.run(["make", "-n", "wt-submodules"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertRegex(dry.stdout.strip(), r"factory/agent/worktrees\.py submodules$")

    def run_submodules(self, path: Path, env: dict) -> tuple[int, str]:
        err = io.StringIO()
        with (
            mock.patch.object(WT, "CHECK_SUBMODULES", ("ext/sub",)),
            mock.patch.dict(os.environ, env),
            redirect_stderr(err),
        ):
            code = WT.main(["submodules", str(path)])
        return code, err.getvalue()

    def test_submodules_fails_when_the_fetch_fails_or_there_is_no_checkout(self) -> None:
        path, err = self.new_with_submodule(url_ok=False)
        code, err = self.run_submodules(path, {})
        self.assertEqual(code, 1)
        self.assertIn("warning: ext/sub is not checked out", err)
        self.assertIn("run make wt-submodules", err)
        code, err = self.run_submodules(Path(tempfile.mkdtemp()), {})
        self.assertEqual(code, 1)
        self.assertIn("is not a git checkout", err)

    def test_new_still_makes_the_worktree_when_a_submodule_cannot_be_fetched(self) -> None:
        path, err = self.new_with_submodule(url_ok=False)
        self.assertEqual(sh("git", "branch", "--show-current", cwd=str(path)), "agent/claude/probe")
        self.assertIn("warning: ext/sub is not checked out (fatal:", err)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=str(path)), "")
        self.assertIsNone(WT.submodule_risk(str(path), self.main))


class MainCheckoutRules(Repo):
    def guard(self, hook: str, payload: dict, cwd: str) -> int:
        payload = dict(payload, cwd=cwd)
        env = dict(os.environ, CLAUDE_PROJECT_DIR=cwd, HART_GUARD_JMRI_RUNNING="0")
        done = subprocess.run(
            [sys.executable, str(ROOT / ".claude/hooks" / hook)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env,
        )
        return done.returncode

    def bash(self, command: str, cwd: str) -> int:
        return self.guard("main_guard.py", {"tool_input": {"command": command}}, cwd)

    def edit(self, path: str, cwd: str) -> int:
        return self.guard("edit_guard.py", {"tool_input": {"file_path": path}}, cwd)

    def test_main_checkout_blocks_commits_and_branch_moves(self) -> None:
        for cmd in (
            "git commit -m x",
            "git switch -c agent/claude/y",
            "git checkout -b y",
            "git switch agent/claude/x",
            "git checkout agent/claude/x",
            f"git checkout {self.head[:8]}",
            "git checkout -",
            "git switch -",
            "git checkout HEAD~1",
            "git checkout @{-1}",
            "git checkout FETCH_HEAD",
            "git checkout main~1",
            f"git checkout {self.head[:8].upper()}",
        ):
            self.assertEqual(self.bash(cmd, self.main), 2, cmd)

    def test_main_checkout_allows_staying_on_main(self) -> None:
        for cmd in (
            "git checkout main",
            "git switch main",
            "git checkout -- f.txt",
            "git checkout .gitignore",
            "git pull --ff-only",
            "git status",
            "git worktree add ../wt2 -b agent/claude/z",
        ):
            self.assertEqual(self.bash(cmd, self.main), 0, cmd)

    def test_worktree_commits_and_branches_pass(self) -> None:
        for cmd in ("git commit -m x", "git switch -c agent/claude/y"):
            self.assertEqual(self.bash(cmd, self.wt), 0, cmd)

    def test_edits_blocked_in_main_checkout_only(self) -> None:
        self.assertEqual(self.edit(self.main + "/notes.md", self.main), 2)
        self.assertEqual(self.edit(self.main + "/new/dir/file.py", self.main), 2)
        self.assertEqual(self.edit(self.main + "/local.txt", self.main), 0)  # gitignored
        self.assertEqual(self.edit(self.wt + "/notes.md", self.main), 0)
        os.makedirs(self.main + "/mirror")
        Path(self.main, ".gitignore").write_text("local.txt\n/mirror\n")
        os.symlink(self.main + "/mirror", self.wt + "/mirror")  # a make wt mirror link
        self.assertEqual(self.edit(self.wt + "/mirror/new.png", self.wt), 0)
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(self.edit(other + "/x.md", other), 0)
