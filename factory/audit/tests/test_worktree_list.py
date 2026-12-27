"""factory/agent/worktree_list.py: the scripts that read worktrees load with the land code gone."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent", "factory/audit/tests", "factory")
import capacity  # noqa: E402
import ship_locks  # noqa: E402
import worktree_list as WL  # noqa: E402
from host_case import no_host  # noqa: E402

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
        with mock.patch.object(ship_locks, "pid_alive", return_value=False):
            with mock.patch.object(WL, "idle_since", return_value=datetime.now(UTC) - timedelta(minutes=20)):
                self.assertTrue(WL.lock_held(dead))
            with mock.patch.object(WL, "idle_since", return_value=None):
                self.assertTrue(WL.lock_held(dead))
            with mock.patch.object(WL, "idle_since", return_value=datetime.now(UTC) - timedelta(hours=2)):
                self.assertFalse(WL.lock_held(dead))

    def held_when_the_idle_time_reads(self, *reads: datetime | None) -> bool:
        dead = WL.Worktree("/r/dead", "abc", "b", True, "claude agent agent-x (pid 111 start Sat Nov 21 14:25:32 2026)")
        with (
            mock.patch.object(ship_locks, "pid_alive", return_value=False),
            mock.patch.object(WL, "idle_since", side_effect=reads) as idle,
        ):
            held = WL.lock_held(dead)
        self.assertEqual(idle.call_count, 2)
        return held

    def test_a_dead_sessions_lock_is_held_when_the_second_idle_time_cannot_be_read(self):
        self.assertTrue(self.held_when_the_idle_time_reads(datetime.now(UTC) - timedelta(hours=2), None))

    def test_a_dead_sessions_lock_is_held_when_the_second_idle_time_is_the_earlier(self):
        last = datetime.now(UTC) - timedelta(hours=2)
        self.assertTrue(self.held_when_the_idle_time_reads(last, last - timedelta(hours=1)))

    def test_a_worktree_touched_while_ps_runs_is_held(self):
        reason = "claude agent agent-x (pid 333 start Sat Nov 21 14:25:32 2026)"
        for touch_at, held in ((0, False), (1, True), (2, True)):
            with self.subTest(touch_at=touch_at), tempfile.TemporaryDirectory() as tmp:
                index, calls = Path(tmp, ".git/index"), []
                index.parent.mkdir()
                index.touch()
                os.utime(index, (time.time() - 7200,) * 2)

                def ps(argv, **_):
                    calls.append(argv)
                    if len(calls) == touch_at:
                        os.utime(index)
                    return subprocess.CompletedProcess(argv, 0, stdout="Sun Nov 22 09:00:00 2026\n", stderr="")

                with (
                    mock.patch.object(ship_locks, "pid_alive", return_value=True),
                    mock.patch.object(ship_locks.subprocess, "run", ps),
                ):
                    self.assertEqual(WL.lock_held(WL.Worktree(tmp, "abc", "b", True, reason)), held)
                self.assertGreaterEqual(len(calls), touch_at)

    def test_a_lane_lock_binds_through_its_was_part_or_a_live_session_it_names(self):
        old = datetime.now(UTC) - timedelta(hours=2)
        rows = (
            (False, "", True),
            (True, "hart: lane branch b", False),
            (True, "hart: lane branch b (pid 1)", False),
            (True, "hart: lane branch b; was: claude agent x (pid 2)", False),
            (True, "hart: lane branch b; was: claude agent x (pid 1)", True),
            (True, "hart: lane branch b; was: the owner reads it", True),
            (True, "hart: lane pid 2; was: claude agent x (pid 1)", True),
            (True, "hart: lane pid 1; was: claude agent x (pid 2)", True),
            (True, "", True),
        )
        with (
            mock.patch.object(ship_locks, "pid_alive", lambda pid: pid == 1),
            mock.patch.object(WL, "idle_since", return_value=old),
        ):
            for locked, reason, held in rows:
                with self.subTest(reason=reason, locked=locked):
                    tree = WL.Worktree("/r/x", "abc", "b", locked, reason)
                    self.assertEqual(WL.lock_held(tree), held and locked)

    def test_the_idle_time_is_read_through_the_git_file_and_an_unreadable_one_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree, gitdir = Path(tmp, "tree"), Path(tmp, "gitdir")
            tree.mkdir()
            gitdir.mkdir()
            self.assertIsNone(WL.idle_since(str(tree)))
            (tree / ".git").write_text(f"gitdir: {gitdir}\n")
            self.assertIsNone(WL.idle_since(str(tree)))
            for name, stamp in (("HEAD", 1_000), ("index", 2_000)):
                (gitdir / name).touch()
                os.utime(gitdir / name, (stamp, stamp))
            self.assertEqual(WL.idle_since(str(tree)), datetime.fromtimestamp(2_000, UTC))
            for bad in (b"no folder named", b"gitdir: \xff\n"):
                (tree / ".git").write_bytes(bad)
                self.assertIsNone(WL.idle_since(str(tree)))

    def gone(self, reason: str, ps: str | Exception) -> bool:
        said = ps if isinstance(ps, Exception) else [subprocess.CompletedProcess([], 0, stdout=ps, stderr="")]
        with (
            mock.patch.object(ship_locks, "pid_alive", return_value=True),
            mock.patch.object(ship_locks.subprocess, "run", side_effect=said) as run,
        ):
            answer = WL.lock_session_gone(reason)
        self.assertEqual(run.call_args.args[0], ["ps", "-o", "lstart=", "-p", "333"])
        return answer

    def test_a_reused_pid_counts_as_a_gone_session(self):
        reason = "claude agent agent-x (pid 333 start Sat Nov 21 14:25:32 2026)"
        self.assertTrue(self.gone(reason, "Sun Nov 22 09:00:00 2026\n"))
        self.assertFalse(self.gone(reason, "Sat Nov 21 14:25:33 2026\n"))
        for unsaid in ("", OSError("no ps"), subprocess.TimeoutExpired("ps", 10)):
            with self.subTest(unsaid=unsaid):
                self.assertFalse(self.gone(reason, unsaid))

    def test_a_lock_written_in_utc_matches_a_local_ps_time(self):
        """Claude Code records the session start in UTC; ps prints local time. The same moment is the same
        session, so a live session's lock must not count as gone (it did, hours off, before 2026-11-25)."""
        local = datetime(2026, 11, 24, 23, 8, 5)
        utc = local.astimezone(UTC).replace(tzinfo=None)
        reason = f"claude agent agent-x (pid 333 start {utc:%a %b %d %H:%M:%S %Y})"
        self.assertFalse(self.gone(reason, f"{local:%a %b %d %H:%M:%S %Y}\n"))
        self.assertTrue(self.gone(reason, f"{local + timedelta(minutes=7):%a %b %d %H:%M:%S %Y}\n"))

    def test_odd_pids_never_count_as_gone(self):
        self.assertFalse(WL.lock_session_gone("pid 99999999999999999999 start x"))  # too long for the pattern
        with mock.patch.object(ship_locks.os, "kill", side_effect=OverflowError):
            self.assertFalse(WL.lock_session_gone("pid 12345"))
        with mock.patch.object(ship_locks.os, "kill", side_effect=ProcessLookupError):
            self.assertTrue(WL.lock_session_gone("pid 12345"))
        self.assertFalse(WL.lock_session_gone(f"pid {os.getpid()}"))

    @unittest.skipUnless(shutil.which("ps"), "ps not installed")
    def test_the_real_ps_tells_this_process_from_an_earlier_one_with_its_pid(self):
        self.assertTrue(WL.lock_session_gone(f"pid {os.getpid()} start Mon Jan  1 00:00:00 2001"))
        ahead = datetime.now() + timedelta(days=2)
        self.assertTrue(WL.lock_session_gone(f"pid {os.getpid()} start {ahead:%a %b %d %H:%M:%S %Y}"))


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
