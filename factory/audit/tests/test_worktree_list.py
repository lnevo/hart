"""factory/agent/worktree_list.py: the scripts that read worktrees load with the land code gone."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent", "factory/audit/tests")
import capacity  # noqa: E402
import worktree_list as WL  # noqa: E402
from host_case import no_host  # noqa: E402

SWEEP_NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
GONE = ("worktree_mirrors", "land_main_red", "land_wait", "ready", "land")
KEPT = (
    "worktree_list",
    "reconcile",
    "orient_desk",
)
LOAD = """
import importlib, sys
sys.path[:0] = [{agent!r}, {repo!r}, {status!r}]
class Gone:
    def find_spec(self, name, path=None, target=None):
        if name in {gone!r}:
            raise ImportError(name + " is gone")
sys.meta_path.insert(0, Gone())
for name in {kept!r}:
    importlib.import_module(name)
"""


class LoadsWithoutTheOldCode(unittest.TestCase):
    def test_each_kept_script_imports_with_the_land_modules_blocked(self) -> None:
        code = LOAD.format(
            agent=str(ROOT / "factory/agent"),
            repo=str(ROOT / "factory/repo"),
            status=str(ROOT / "factory/status"),
            gone=GONE,
            kept=KEPT,
        )
        done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)


class Listing(unittest.TestCase):
    def test_the_busy_scan_reads_no_process_when_nothing_asks(self) -> None:
        busy = WL.Busy.scan()
        self.assertEqual(busy.scans, 0)
        self.assertTrue(WL.at_or_under(str(ROOT / "factory/agent"), str(ROOT)))

    def test_a_tree_in_the_sweeps_hold_folder_is_neither_listed_nor_counted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HOME": f"{tmp}/home"}):
            held = f"{tmp}/home/.cache/hart/held-worktrees/x-1/tree"
            said = "".join(f"worktree {p}\nHEAD 1\ndetached\n\n" for p in ("/r", "/r/.claude/worktrees/a", held))
            with mock.patch.object(WL, "git", return_value=said):
                self.assertEqual([t.path for t in WL.worktrees("/r")], ["/r", "/r/.claude/worktrees/a"])
                self.assertEqual(len(WL.worktrees("/r", held=True)), 3)
            self.assertEqual(capacity.worktrees_live(lambda *a: (0, said)), 1)

    def test_a_folder_git_cannot_read_counts_as_dirty_and_a_missing_one_does_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(WL.is_dirty(tmp))
            self.assertFalse(WL.is_dirty(f"{tmp}/gone"))


class Locks(unittest.TestCase):
    def test_a_dead_sessions_worktree_waits_until_it_is_idle(self):
        dead = WL.Worktree("/r/dead", "abc", "b", True, "claude agent agent-x (pid 111 start Sat Nov 21 14:25:32 2026)")
        with mock.patch.object(WL, "pid_running", return_value=False):
            with mock.patch.object(WL, "idle_since", return_value=SWEEP_NOW - timedelta(minutes=20)):
                self.assertTrue(WL.lock_held(dead, SWEEP_NOW))
            with mock.patch.object(WL, "idle_since", return_value=None):
                self.assertTrue(WL.lock_held(dead, SWEEP_NOW))
            with mock.patch.object(WL, "idle_since", return_value=SWEEP_NOW - timedelta(hours=2)):
                self.assertFalse(WL.lock_held(dead, SWEEP_NOW))

    def test_a_reused_pid_counts_as_a_gone_session(self):
        reason = "claude agent agent-x (pid 333 start Sat Nov 21 14:25:32 2026)"
        with mock.patch.object(WL, "pid_running", return_value=True):
            with mock.patch.object(WL, "process_start", return_value=datetime(2026, 11, 22, 9, 0, 0)):
                self.assertTrue(WL.lock_session_gone(reason))
            with mock.patch.object(WL, "process_start", return_value=datetime(2026, 11, 21, 14, 25, 33)):
                self.assertFalse(WL.lock_session_gone(reason))
            with mock.patch.object(WL, "process_start", return_value=None):
                self.assertFalse(WL.lock_session_gone(reason))

    def test_a_lock_written_in_utc_matches_a_local_ps_time(self):
        """Claude Code records the session start in UTC; ps prints local time. The same moment is the same
        session, so a live session's lock must not count as gone (it did, hours off, before 2026-11-25)."""
        local = datetime(2026, 11, 24, 23, 8, 5)
        utc = local.astimezone(UTC).replace(tzinfo=None)
        reason = f"claude agent agent-x (pid 333 start {utc:%a %b %d %H:%M:%S %Y})"
        with (
            mock.patch.object(WL, "pid_running", return_value=True),
            mock.patch.object(WL, "process_start", return_value=local),
        ):
            self.assertFalse(WL.lock_session_gone(reason))
        with (
            mock.patch.object(WL, "pid_running", return_value=True),
            mock.patch.object(WL, "process_start", return_value=local + timedelta(minutes=7)),
        ):
            self.assertTrue(WL.lock_session_gone(reason))

    def test_odd_pids_never_count_as_gone(self):
        self.assertFalse(WL.lock_session_gone("pid 99999999999999999999 start x"))  # too long for the pattern
        with mock.patch.object(WL.os, "kill", side_effect=OverflowError):
            self.assertTrue(WL.pid_running(2**40))
        with mock.patch.object(WL.os, "kill", side_effect=ProcessLookupError):
            self.assertFalse(WL.pid_running(12345))
        self.assertTrue(WL.pid_running(os.getpid()))

    @unittest.skipUnless(shutil.which("ps"), "ps not installed")
    def test_process_start_of_this_process_is_a_time_before_now(self):
        started = WL.process_start(os.getpid())
        self.assertIsInstance(started, datetime)
        self.assertLessEqual(started, datetime.now())

    def test_process_start_reads_ps_and_a_failing_or_blank_ps_is_none(self):
        said = subprocess.CompletedProcess([], 0, stdout="Sat Nov 21 14:25:32 2026\n", stderr="")
        with mock.patch.object(WL.subprocess, "run", return_value=said) as run:
            self.assertEqual(WL.process_start(4242), datetime(2026, 11, 21, 14, 25, 32))
        self.assertEqual(run.call_args.args[0], ["ps", "-o", "lstart=", "-p", "4242"])
        for failure in (OSError("no ps"), subprocess.TimeoutExpired("ps", 10)):
            with self.subTest(failure=failure), mock.patch.object(WL.subprocess, "run", side_effect=failure):
                self.assertIsNone(WL.process_start(4242))
        gone = subprocess.CompletedProcess([], 1, stdout="", stderr="")
        with mock.patch.object(WL.subprocess, "run", return_value=gone):
            self.assertIsNone(WL.process_start(4242))


class Parse(unittest.TestCase):
    def test_lsof_fields_give_pid_and_folder(self) -> None:
        self.assertEqual(WL.parse_lsof("p12\nfcwd\nn/a b\np13\nfcwd\nn/c\n"), [(12, "/a b"), (13, "/c")])

    def test_the_scan_reads_lsof_and_keeps_its_output_when_it_exits_1(self) -> None:
        asked: list[list[str]] = []

        def lsof(argv: list[str]) -> subprocess.CompletedProcess[str]:
            asked.append(argv)
            return subprocess.CompletedProcess(argv, 1, stdout="p12\nfcwd\nn/w/x\n", stderr="")

        with mock.patch.object(WL.shutil, "which", return_value="/usr/sbin/lsof"), no_host():
            self.assertEqual(WL.process_cwds(run=lsof, proc=Path("/nowhere")), [(12, "/w/x")])
        self.assertEqual(asked, [["lsof", "-nP", "-w", "-a", "-d", "cwd", "-Fpn"]])

    def test_with_no_lsof_output_the_scan_reads_proc_and_with_neither_there_is_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            (proc / "12").mkdir()
            (proc / "12" / "cwd").symlink_to("/w/x")
            (proc / "13").mkdir()  # why: a process whose cwd cannot be read is left out
            (proc / "self").mkdir()
            failed = subprocess.CompletedProcess([], 1, stdout="", stderr="")
            with mock.patch.object(WL.shutil, "which", return_value="/usr/sbin/lsof"), no_host():
                self.assertEqual(WL.process_cwds(run=lambda argv: failed, proc=proc), [(12, "/w/x")])
            with mock.patch.object(WL.shutil, "which", return_value=None), no_host():
                self.assertEqual(WL.process_cwds(proc=proc), [(12, "/w/x")])
                self.assertIsNone(WL.process_cwds(proc=proc / "gone"))

    def test_the_callers_own_shell_in_it_says_to_cd_out(self) -> None:
        table = {5: (6, "python ship.py"), 6: (1, "-zsh")}
        why = WL.Busy([(6, "/w/x")], me=5, procs=lambda: table).why("/w/x")
        self.assertIn("your shell is in it: cd out, then run again", why)
        self.assertNotIn("runs in it", why)
        other = WL.Busy([(7, "/w/x")], me=5, procs=lambda: table).why("/w/x")
        self.assertEqual(other, "in use: process 7 runs in it")

    def test_no_scan_counts_every_worktree_busy(self) -> None:
        self.assertIn("no process scan", WL.Busy(None).why("/any"))

    def test_the_sweeps_own_process_does_not_count(self) -> None:
        self.assertIsNone(WL.Busy([(5, "/w/x")], me=5).why("/w/x"))
        self.assertIn("process 6", WL.Busy([(6, "/w/x/sub")], me=5, procs=dict).why("/w/x"))
        self.assertIsNone(WL.Busy([(6, "/w/xy")], me=5).why("/w/x"), "a sibling folder is not inside")

    def test_ps_lines_give_parent_and_command(self) -> None:
        self.assertEqual(
            WL.parse_ps("  7     1 python3 -m http.server 1\n 8 7 -zsh\nbad\n"),
            {
                7: (1, "python3 -m http.server 1"),
                8: (7, "-zsh"),
            },
        )


if __name__ == "__main__":
    unittest.main()
