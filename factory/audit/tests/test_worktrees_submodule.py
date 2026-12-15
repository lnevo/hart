"""factory/agent/worktrees.py: the sweep and plan for worktrees of a submodule (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from worktrees_case import WT  # noqa: E402
from host_case import hermetic  # noqa: E402

SWEEP_NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


def fake_tree(name, branch="b", locked=False):
    return WT.Worktree(f"/r/{name}", "abc", branch, locked)


class SubmodulePlanTest(unittest.TestCase):
    def run_plan(self, trees, when, keep=(), dirty=()):
        return WT.plan(
            [fake_tree("main", "main")] + trees,
            WT.Rules(lambda t: when.get(t.path), lambda p: p in dirty),
            list(keep),
            now=SWEEP_NOW,
        )

    def test_only_old_clean_merged_worktrees_are_removed(self):
        old, fresh, dirty, openw = fake_tree("old"), fake_tree("fresh"), fake_tree("dirty"), fake_tree("open")
        when = {
            old.path: SWEEP_NOW - timedelta(hours=2),
            fresh.path: SWEEP_NOW - timedelta(minutes=29),
            dirty.path: SWEEP_NOW - timedelta(hours=2),
        }
        remove, kept = self.run_plan([old, fresh, dirty, openw], when, dirty={dirty.path})
        self.assertEqual(remove, [old])
        self.assertEqual({t.path for t, _ in kept}, {fresh.path, dirty.path})  # open work is not even listed

    def test_the_grace_period_is_thirty_minutes(self):
        t = fake_tree("t")
        remove, _ = self.run_plan([t], {t.path: SWEEP_NOW - timedelta(minutes=30)})
        self.assertEqual(remove, [t])

    def test_locked_and_kept_directories_stay(self):
        locked, mine = fake_tree("locked", locked=True), fake_tree("mine")
        when = {t.path: SWEEP_NOW - timedelta(days=1) for t in (locked, mine)}
        remove, kept = self.run_plan([locked, mine], when, keep=["/r/mine/sub"])
        self.assertEqual(remove, [])
        self.assertEqual(len(kept), 2)

    def test_a_lock_whose_session_has_exited_does_not_keep_it(self):
        dead = WT.Worktree("/r/dead", "abc", "b", True, "claude agent agent-x (pid 111 start Sat Nov 21 14:25:32 2026)")
        live = WT.Worktree("/r/live", "abc", "b", True, "claude agent agent-y (pid 222 start Sat Nov 21 14:25:32 2026)")
        bare = WT.Worktree("/r/bare", "abc", "b", True, "")
        when = {t.path: SWEEP_NOW - timedelta(days=1) for t in (dead, live, bare)}
        with (
            mock.patch.object(WT, "pid_running", side_effect=lambda pid: pid == 222),
            mock.patch.object(WT, "process_start", return_value=datetime(2026, 11, 21, 14, 25, 32)),
            mock.patch.object(WT, "idle_since", return_value=SWEEP_NOW - timedelta(hours=2)),
        ):
            remove, kept = self.run_plan([dead, live, bare], when)
        self.assertEqual(remove, [dead])
        self.assertEqual({t.path: why for t, why in kept}, {live.path: "locked", bare.path: "locked"})

    def test_a_dead_sessions_worktree_waits_until_it_is_idle(self):
        dead = WT.Worktree("/r/dead", "abc", "b", True, "claude agent agent-x (pid 111 start Sat Nov 21 14:25:32 2026)")
        with mock.patch.object(WT, "pid_running", return_value=False):
            with mock.patch.object(WT, "idle_since", return_value=SWEEP_NOW - timedelta(minutes=20)):
                self.assertTrue(WT.lock_held(dead, SWEEP_NOW))
            with mock.patch.object(WT, "idle_since", return_value=None):
                self.assertTrue(WT.lock_held(dead, SWEEP_NOW))
            with mock.patch.object(WT, "idle_since", return_value=SWEEP_NOW - timedelta(hours=2)):
                self.assertFalse(WT.lock_held(dead, SWEEP_NOW))

    def test_a_reused_pid_counts_as_a_gone_session(self):
        reason = "claude agent agent-x (pid 333 start Sat Nov 21 14:25:32 2026)"
        with mock.patch.object(WT, "pid_running", return_value=True):
            with mock.patch.object(WT, "process_start", return_value=datetime(2026, 11, 22, 9, 0, 0)):
                self.assertTrue(WT.lock_session_gone(reason))
            with mock.patch.object(WT, "process_start", return_value=datetime(2026, 11, 21, 14, 25, 33)):
                self.assertFalse(WT.lock_session_gone(reason))
            with mock.patch.object(WT, "process_start", return_value=None):
                self.assertFalse(WT.lock_session_gone(reason))

    def test_a_lock_written_in_utc_matches_a_local_ps_time(self):
        """Claude Code records the session start in UTC; ps prints local time. The same moment is the same
        session, so a live session's lock must not count as gone (it did, hours off, before 2026-11-25)."""
        local = datetime(2026, 11, 24, 23, 8, 5)
        utc = local.astimezone(UTC).replace(tzinfo=None)
        reason = f"claude agent agent-x (pid 333 start {utc:%a %b %d %H:%M:%S %Y})"
        with (
            mock.patch.object(WT, "pid_running", return_value=True),
            mock.patch.object(WT, "process_start", return_value=local),
        ):
            self.assertFalse(WT.lock_session_gone(reason))
        with (
            mock.patch.object(WT, "pid_running", return_value=True),
            mock.patch.object(WT, "process_start", return_value=local + timedelta(minutes=7)),
        ):
            self.assertTrue(WT.lock_session_gone(reason))

    def test_odd_pids_never_count_as_gone(self):
        self.assertFalse(WT.lock_session_gone("pid 99999999999999999999 start x"))  # too long for the pattern
        with mock.patch.object(WT.os, "kill", side_effect=OverflowError):
            self.assertTrue(WT.pid_running(2**40))
        with mock.patch.object(WT.os, "kill", side_effect=ProcessLookupError):
            self.assertFalse(WT.pid_running(12345))
        self.assertTrue(WT.pid_running(os.getpid()))

    @unittest.skipUnless(shutil.which("ps"), "ps not installed")
    def test_process_start_of_this_process_is_a_time_before_now(self):
        started = WT.process_start(os.getpid())
        self.assertIsInstance(started, datetime)
        self.assertLessEqual(started, datetime.now())

    def test_process_start_reads_ps_and_a_failing_or_blank_ps_is_none(self):
        said = subprocess.CompletedProcess([], 0, stdout="Sat Nov 21 14:25:32 2026\n", stderr="")
        with mock.patch.object(WT.subprocess, "run", return_value=said) as run:
            self.assertEqual(WT.process_start(4242), datetime(2026, 11, 21, 14, 25, 32))
        self.assertEqual(run.call_args.args[0], ["ps", "-o", "lstart=", "-p", "4242"])
        for failure in (OSError("no ps"), subprocess.TimeoutExpired("ps", 10)):
            with self.subTest(failure=failure), mock.patch.object(WT.subprocess, "run", side_effect=failure):
                self.assertIsNone(WT.process_start(4242))
        gone = subprocess.CompletedProcess([], 1, stdout="", stderr="")
        with mock.patch.object(WT.subprocess, "run", return_value=gone):
            self.assertIsNone(WT.process_start(4242))

    def test_a_merged_worktree_outside_the_home_folder_is_kept(self):
        inside, outside = fake_tree("main/.claude/worktrees/a"), fake_tree("elsewhere/b")
        when = {t.path: SWEEP_NOW - timedelta(days=1) for t in (inside, outside)}
        remove, kept = WT.plan(
            [fake_tree("main", "main"), inside, outside],
            WT.Rules(lambda t: when.get(t.path), lambda p: False),
            [],
            now=SWEEP_NOW,
            home="/r/main/.claude/worktrees",
        )
        self.assertEqual(remove, [inside])
        self.assertEqual([(t, why.split(",")[0]) for t, why in kept], [(outside, "outside")])


def git_in(*args, cwd):
    subprocess.run(
        ["git", "-c", "protocol.file.allow=always", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


class SubmoduleSweepTest(unittest.TestCase):
    """A parent repository whose submodule has a merged and an unmerged worktree."""

    def setUp(self):
        hermetic(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(os.path.realpath(tmp.name))
        sub_src = base / "sub-src"
        sub_src.mkdir()
        git_in("init", "-q", "-b", "master", cwd=sub_src)  # not main: the default branch is looked up
        (sub_src / "f").write_text("1")
        git_in("add", "f", cwd=sub_src)
        git_in("commit", "-q", "-m", "one", cwd=sub_src)
        self.parent = base / "parent"
        self.parent.mkdir()
        git_in("init", "-q", "-b", "main", cwd=self.parent)
        git_in("submodule", "add", "-q", str(sub_src), "ext/sub", cwd=self.parent)
        git_in("commit", "-q", "-m", "add sub", cwd=self.parent)
        self.sub = self.parent / "ext" / "sub"
        # the submodule's git folder was absorbed: its worktree list starts with .git/modules/ext/sub
        self.assertTrue((self.parent / ".git" / "modules" / "ext" / "sub").is_dir())
        self.wts = self.sub / ".claude" / "worktrees"
        for name in ("merged", "open"):
            git_in("worktree", "add", "-q", "-b", f"agent/{name}", str(self.wts / name), cwd=self.sub)
        self.head = subprocess.run(
            ["git", "-C", str(self.sub), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        self.old = (SWEEP_NOW - timedelta(days=1)).isoformat()

    def sweep(self, **kw):
        merged = {"agent/merged": [{"headRefOid": self.head, "mergedAt": self.old}]}
        for p in (
            mock.patch.object(WT, "ROOT", self.parent),
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: merged),
            mock.patch.object(WT.shutil, "which", lambda name: "/usr/bin/gh"),
        ):
            p.start()
            self.addCleanup(p.stop)
        return WT.sweep(**kw)

    def test_a_merged_submodule_worktree_outside_its_folder_is_kept(self):
        out = self.wts.parent.parent.parent / "elsewhere"
        git_in("worktree", "remove", "--force", str(self.wts / "merged"), cwd=self.sub)
        git_in("worktree", "add", "-q", str(out), "agent/merged", cwd=self.sub)
        lines = self.sweep()
        self.assertTrue(out.is_dir())
        self.assertTrue(any(str(out) in l and "outside, kept" in l for l in lines), lines)

    def test_the_first_worktree_entry_is_the_git_folder_and_the_real_ones_are_still_found(self):
        self.assertIn(".git/modules", WT.worktrees(str(self.sub))[0].path)
        self.assertTrue(any("worktrees/merged" in l for l in self.sweep(dry_run=True)))

    def test_every_submodule_line_names_its_repository(self):
        lines = self.sweep(dry_run=True)
        self.assertTrue(lines)
        self.assertTrue(all(l.endswith("[submodule ext/sub]") for l in lines), lines)

    def test_the_default_branch_is_master(self):
        self.assertEqual(WT.default_branch(str(self.sub)), "master")

    def test_only_agent_branches_are_swept_in_a_submodule(self):
        git_in("worktree", "add", "-q", "-b", "sts/line", str(self.wts / "line"), cwd=self.sub)
        merged = {
            "sts/line": [{"headRefOid": self.head, "mergedAt": self.old}],
            "agent/merged": [{"headRefOid": self.head, "mergedAt": self.old}],
        }
        for p in (
            mock.patch.object(WT, "ROOT", self.parent),
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: merged),
            mock.patch.object(WT.shutil, "which", lambda name: "/usr/bin/gh"),
        ):
            p.start()
            self.addCleanup(p.stop)
        lines = WT.sweep(dry_run=True)
        self.assertEqual([l for l in lines if "worktrees/line" in l], [])
        self.assertTrue(any("worktrees/merged" in l for l in lines))

    def test_a_vendor_submodule_is_never_entered(self):
        with mock.patch.object(WT, "SKIP_SUBMODULES", ("ext/sub",)):
            self.assertEqual(WT.submodule_repos(str(self.parent)), [])
            self.assertEqual(self.sweep(dry_run=True), [])
        self.assertTrue((self.wts / "merged").is_dir())

    def test_a_spent_budget_skips_the_submodules_and_their_network_calls(self):
        for p in (
            mock.patch.object(WT, "ROOT", self.parent),
            mock.patch.object(WT, "merged_by_branch", side_effect=AssertionError("network call")),
            mock.patch.object(WT.shutil, "which", lambda name: "/usr/bin/gh"),
        ):
            p.start()
            self.addCleanup(p.stop)
        lines = WT.sweep(budget=-1)
        self.assertEqual(len(lines), 1)
        self.assertIn("left the remaining submodules", lines[0])
        self.assertTrue(lines[0].endswith("[submodule ext/sub]"))

    def test_a_git_timeout_in_a_submodule_is_reported_and_the_sweep_goes_on(self):
        real = WT.worktrees

        def listing(cwd=None):
            if cwd is not None and os.path.realpath(cwd) == os.path.realpath(self.sub):
                raise subprocess.TimeoutExpired("git", 60)
            return real(cwd)

        with mock.patch.object(WT, "worktrees", listing):
            lines = self.sweep()
        self.assertEqual(lines, ["left this submodule for the next sweep: a git call timed out [submodule ext/sub]"])

    def test_a_listing_timeout_leaves_the_submodules_for_later(self):
        with mock.patch.object(WT, "submodule_repos", side_effect=subprocess.TimeoutExpired("git", 60)):
            lines = self.sweep()
        self.assertEqual(lines, ["left the submodules for the next sweep: listing them timed out"])

    def test_a_repository_with_only_its_main_checkout_makes_no_network_call(self):
        with mock.patch.object(WT, "merged_by_branch", side_effect=AssertionError("network call")):
            run, parent = WT.SweepRun(False, [], None, WT.Clock()), str(self.parent)
            self.assertEqual(WT.sweep_repo(parent, WT.worktrees(parent), run, WT.Scope("main")), [])

    def test_submodule_repos_lists_the_checked_out_submodule(self):
        self.assertEqual(WT.submodule_repos(str(self.parent)), [str(self.sub)])

    def test_dry_run_names_only_the_merged_submodule_worktree(self):
        lines = self.sweep(dry_run=True)
        self.assertEqual(
            [l for l in lines if l.startswith("would remove")],
            [f"would remove {self.wts}/merged (agent/merged) [submodule ext/sub]"],
        )
        self.assertTrue((self.wts / "merged").is_dir())

    def test_sweep_removes_the_merged_one_and_keeps_the_rest(self):
        lines = self.sweep()
        self.assertTrue(any(l.startswith("removed") and "worktrees/merged" in l for l in lines), lines)
        self.assertFalse((self.wts / "merged").exists())
        self.assertTrue((self.wts / "open").is_dir())

    def test_uncommitted_work_keeps_a_merged_submodule_worktree(self):
        (self.wts / "merged" / "new.txt").write_text("x")
        lines = self.sweep()
        self.assertTrue(any("worktrees/merged" in l and "uncommitted" in l for l in lines), lines)
        self.assertTrue((self.wts / "merged").is_dir())

    def test_a_commit_after_the_merge_keeps_it(self):
        (self.wts / "merged" / "g").write_text("2")
        git_in("add", "g", cwd=self.wts / "merged")
        git_in("commit", "-q", "-m", "later", cwd=self.wts / "merged")
        lines = self.sweep(dry_run=True)
        self.assertEqual([l for l in lines if l.startswith("would remove")], [])


if __name__ == "__main__":
    unittest.main()
