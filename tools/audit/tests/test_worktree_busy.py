"""The sweep's busy rules (tools/agent/worktree_busy.py) and the land job's start-up read (tools/agent/land.py).

Temporary repos stand in for hart; GitHub is a dict of merged PR heads and the land queue is a temporary folder, so
nothing here touches the network, the real worktrees or the real queue.
"""
from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


WT = load(ROOT / "tools/agent/worktrees.py", "hart_worktrees_busy_test")
WB = load(ROOT / "tools/agent/worktree_busy.py", "hart_worktree_busy_test")
LQ = load(ROOT / "tools/agent/land_queue.py", "hart_land_queue_busy_test")
LAND = load(ROOT / "tools/agent/land.py", "hart_land_busy_test")
MERGED_AT = "2026-01-01T00:00:00Z"


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Parse(unittest.TestCase):
    def test_lsof_fields_give_pid_and_folder(self) -> None:
        self.assertEqual(WB.parse_lsof("p12\nfcwd\nn/a b\np13\nfcwd\nn/c\n"), [(12, "/a b"), (13, "/c")])

    def test_no_scan_counts_every_worktree_busy(self) -> None:
        self.assertIn("no process scan", WB.Busy(None, []).why("/any"))

    def test_the_sweeps_own_process_does_not_count(self) -> None:
        self.assertIsNone(WB.Busy([(5, "/w/x")], [], me=5).why("/w/x"))
        self.assertIn("process 6", WB.Busy([(6, "/w/x/sub")], [], me=5).why("/w/x"))
        self.assertIsNone(WB.Busy([(6, "/w/xy")], [], me=5).why("/w/x"), "a sibling folder is not inside")


class Sweep(unittest.TestCase):
    """A main checkout with origin/main, and a worktree whose branch has a merged PR and whose commit is on
    origin/main."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = os.path.realpath(tmp.name)
        self.main = self.base + "/repo"
        self.queue = Path(self.base) / "queue"
        os.makedirs(self.main)
        sh("git", "init", "-q", "-b", "main", self.main, cwd=self.base)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, "a.txt").write_text("a\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)

    def tree(self, name: str, lock_pid: int | None = os.getpid(), merged_ago: timedelta | None = None) -> str:
        """A worktree at .claude/worktrees/<name> on agent/claude/<name>, merged into origin/main by a PR, locked
        by `lock_pid` (this live process by default) as Claude Code locks an agent's worktree."""
        path = f"{self.main}/.claude/worktrees/{name}"
        branch = f"agent/claude/{name}"
        sh("git", "worktree", "add", "-q", "-b", branch, path, cwd=self.main)
        Path(path, f"{name}.txt").write_text("work\n")
        sh("git", "add", ".", cwd=path)
        sh("git", "commit", "-q", "-m", "work", cwd=path)
        head = sh("git", "rev-parse", "HEAD", cwd=path)
        sh("git", "merge", "-q", "--no-ff", "-m", "merge", branch, cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=self.main)
        if lock_pid is not None:
            sh("git", "worktree", "lock", "--reason", f"claude agent {name} (pid {lock_pid})", path, cwd=self.main)
        self.prs = getattr(self, "prs", {})
        merged = MERGED_AT if merged_ago is None else (datetime.now(timezone.utc) - merged_ago).isoformat()
        self.prs[branch] = [{"headRefOid": head, "mergedAt": merged}]
        return path

    def sweep(self, busy) -> list[str]:
        with mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: self.prs):
            return WT.sweep_repo(self.main, WT.worktrees(self.main), False, [], None, WT.Clock(), "main", None,
                                 None, busy)

    def test_a_merged_clean_agent_worktree_goes_despite_its_live_session_lock(self) -> None:
        path = self.tree("agent-a1")
        lines = self.sweep(WB.Busy([], []))
        self.assertFalse(os.path.exists(path), lines)
        self.assertIn("agent lock released", lines[0])

    def test_one_with_changes_stays(self) -> None:
        path = self.tree("agent-a2")
        Path(path, "new.txt").write_text("not committed\n")
        lines = self.sweep(WB.Busy([], []))
        self.assertTrue(os.path.exists(path), lines)

    def test_a_non_agent_worktree_keeps_its_live_lock(self) -> None:
        path = self.tree("topic-x")
        lines = self.sweep(WB.Busy([], []))
        self.assertTrue(os.path.exists(path), lines)
        self.assertTrue(any("locked" in line for line in lines), lines)

    def test_a_live_session_keeps_its_agent_worktree_within_the_lock_age(self) -> None:
        path = self.tree("agent-a6", merged_ago=WB.AGENT_LOCK_AGE - timedelta(minutes=30))
        lines = self.sweep(WB.Busy([], []))
        self.assertTrue(os.path.exists(path), lines)
        self.assertTrue(any("locked" in line for line in lines), lines)

    def test_a_live_session_loses_its_agent_worktree_past_the_lock_age(self) -> None:
        path = self.tree("agent-a7", merged_ago=WB.AGENT_LOCK_AGE + timedelta(minutes=5))
        lines = self.sweep(WB.Busy([], []))
        self.assertFalse(os.path.exists(path), lines)

    def test_a_dead_sessions_agent_worktree_goes_after_the_grace_as_before(self) -> None:
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        fresh = self.tree("agent-a8", lock_pid=dead.pid, merged_ago=WT.GRACE - timedelta(minutes=5))
        old = self.tree("agent-a9", lock_pid=dead.pid, merged_ago=WT.GRACE + timedelta(minutes=10))
        with mock.patch.object(WT, "idle_since", return_value=datetime(2026, 1, 1, tzinfo=timezone.utc)):
            lines = self.sweep(WB.Busy([], []))
        self.assertTrue(os.path.exists(fresh), lines)
        self.assertFalse(os.path.exists(old), lines)

    def test_no_process_scan_runs_when_nothing_is_due_for_removal(self) -> None:
        path = self.tree("agent-b1", merged_ago=WB.AGENT_LOCK_AGE - timedelta(minutes=30))  # kept by its live lock
        busy = WB.Busy.scan(self.queue)
        with mock.patch.object(WB, "process_cwds", side_effect=AssertionError("no scan expected")):
            lines = self.sweep(busy)
        self.assertTrue(os.path.exists(path), lines)
        self.assertEqual(busy.scans, 0)

    def test_one_scan_serves_every_removal(self) -> None:
        self.tree("agent-b2")
        self.tree("agent-b3")
        busy = WB.Busy.scan(self.queue)
        with mock.patch.object(WB, "process_cwds", return_value=[]) as scanned:
            self.sweep(busy)
        self.assertEqual((busy.scans, scanned.call_count), (1, 1))

    def test_a_live_process_in_it_keeps_it_even_unlocked(self) -> None:
        path = self.tree("agent-a3", lock_pid=None)
        os.makedirs(path + "/sub")
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], cwd=path + "/sub")
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        lines = self.sweep(WB.Busy.scan(self.queue))
        self.assertTrue(os.path.exists(path), lines)
        self.assertTrue(any(f"process {proc.pid}" in line for line in lines), lines)

    def test_a_live_land_ticket_keeps_its_checkout(self) -> None:
        path = self.tree("agent-a4", lock_pid=None)
        ticket = LQ.LandQueue(self.queue, lambda line: None).take(7, "hart-t", pid=os.getpid(), checkout=Path(path))
        lines = self.sweep(WB.Busy([], WB.ticket_checkouts(self.queue)))
        self.assertTrue(os.path.exists(path), lines)
        self.assertTrue(any(f"land ticket {ticket.number}" in line for line in lines), lines)

    def test_a_dead_tickets_checkout_is_free(self) -> None:
        path = self.tree("agent-a5", lock_pid=None)
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        LQ.LandQueue(self.queue, lambda line: None).take(8, "hart-t", pid=dead.pid, checkout=Path(path))
        self.assertEqual(WB.ticket_checkouts(self.queue), [])
        self.sweep(WB.Busy([], WB.ticket_checkouts(self.queue)))
        self.assertFalse(os.path.exists(path))


class LandStart(unittest.TestCase):
    """The land job reads ci_pass.py at its start; a checkout removed later cannot stop it."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.checkout = self.base / "checkout"
        sys.modules.pop("ci_pass", None)
        self.addCleanup(sys.modules.pop, "ci_pass", None)

    def lander(self):
        def gh(args):
            raise AssertionError(f"no gh call expected: {args}")
        return LAND.Lander(gh=gh, root=self.checkout, queue_dir=self.base / "queue", lock_path=self.base / "lock")

    def test_a_missing_ci_pass_stops_at_the_start_naming_the_checkout(self) -> None:
        self.checkout.mkdir()
        out = io.StringIO()
        with redirect_stdout(out):
            code = self.lander().land(12)
        self.assertEqual(code, 1)
        self.assertIn(f"ci_pass.py is missing in {self.checkout}", out.getvalue())
        self.assertIn("Nothing was merged", out.getvalue())

    def test_the_ticket_names_the_landers_own_checkout(self) -> None:
        self.checkout.mkdir()
        take = LAND.LandQueue.take
        with mock.patch.object(LAND.LandQueue, "take", autospec=True, side_effect=take) as taken, \
                redirect_stdout(io.StringIO()):
            self.lander().land(12)
        self.assertEqual(taken.call_args.kwargs["checkout"], self.checkout)

    def test_ci_pass_is_kept_after_the_checkout_goes(self) -> None:
        tool = self.checkout / "tools/hosts/deploy/ci_pass.py"
        tool.parent.mkdir(parents=True)
        tool.write_text("MARK = 'stub'\n")
        lander = self.lander()
        lander.preload()
        shutil.rmtree(self.checkout)
        self.assertEqual(lander.ci_pass().MARK, "stub")
        self.assertEqual(lander.shipped(), [])
        self.assertEqual(lander.repo(), LAND.MAIN_CHECKOUT or self.checkout)


if __name__ == "__main__":
    unittest.main()
