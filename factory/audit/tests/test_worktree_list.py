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
hartlib.root.use("factory/agent", "factory/audit/tests", "factory")
import capacity  # noqa: E402
import ship_locks  # noqa: E402
import worktree_list as WL  # noqa: E402

GONE = ("worktree_mirrors", "land_main_red", "land_wait", "ready", "land")
KEPT = (
    "worktree_list",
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
    def test_a_tree_in_the_sweeps_hold_folder_is_neither_listed_nor_counted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HOME": f"{tmp}/home"}):
            held = f"{tmp}/home/.cache/hart/held-worktrees/x-1/tree"
            said = "".join(f"worktree {p}\nHEAD 1\ndetached\n\n" for p in ("/r", "/r/.claude/worktrees/a", held))
            with mock.patch.object(WL, "git", return_value=said):
                self.assertEqual([t.path for t in WL.worktrees("/r")], ["/r", "/r/.claude/worktrees/a"])
                self.assertEqual(len(WL.worktrees("/r", held=True)), 3)
            self.assertEqual(capacity.worktrees_live(lambda *a: (0, said)), 1)


class Locks(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
