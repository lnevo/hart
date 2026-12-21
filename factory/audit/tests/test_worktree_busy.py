"""The sweep's busy rules (factory/agent/worktree_busy.py).

Temporary repos stand in for hart and GitHub is a dict of merged PR heads, so nothing here touches the network or
the real worktrees.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


WT = load(ROOT / "factory/agent/worktrees.py", "hart_worktrees_busy_test")
mock.patch.object(WT, "PrSearch", return_value=mock.Mock(result=lambda: None)).start()  # why: GitHub is mocked
WB = load(ROOT / "factory/agent/worktree_busy.py", "hart_worktree_busy_test")
hartlib.root.use("factory/audit/tests")
from host_case import no_host  # noqa: E402

MERGED_AT = "2026-01-01T00:00:00Z"


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Parse(unittest.TestCase):
    def test_lsof_fields_give_pid_and_folder(self) -> None:
        self.assertEqual(WB.parse_lsof("p12\nfcwd\nn/a b\np13\nfcwd\nn/c\n"), [(12, "/a b"), (13, "/c")])

    def test_the_scan_reads_lsof_and_keeps_its_output_when_it_exits_1(self) -> None:
        asked: list[list[str]] = []

        def lsof(argv: list[str]) -> subprocess.CompletedProcess[str]:
            asked.append(argv)
            return subprocess.CompletedProcess(argv, 1, stdout="p12\nfcwd\nn/w/x\n", stderr="")

        with mock.patch.object(WB.shutil, "which", return_value="/usr/sbin/lsof"), no_host():
            self.assertEqual(WB.process_cwds(run=lsof, proc=Path("/nowhere")), [(12, "/w/x")])
        self.assertEqual(asked, [["lsof", "-nP", "-w", "-a", "-d", "cwd", "-Fpn"]])

    def test_with_no_lsof_output_the_scan_reads_proc_and_with_neither_there_is_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            (proc / "12").mkdir()
            (proc / "12" / "cwd").symlink_to("/w/x")
            (proc / "13").mkdir()  # why: a process whose cwd cannot be read is left out
            (proc / "self").mkdir()
            failed = subprocess.CompletedProcess([], 1, stdout="", stderr="")
            with mock.patch.object(WB.shutil, "which", return_value="/usr/sbin/lsof"), no_host():
                self.assertEqual(WB.process_cwds(run=lambda argv: failed, proc=proc), [(12, "/w/x")])
            with mock.patch.object(WB.shutil, "which", return_value=None), no_host():
                self.assertEqual(WB.process_cwds(proc=proc), [(12, "/w/x")])
                self.assertIsNone(WB.process_cwds(proc=proc / "gone"))

    def test_the_callers_own_shell_in_it_says_to_cd_out(self) -> None:
        table = {5: (6, "python worktrees.py"), 6: (1, "-zsh")}
        why = WB.Busy([(6, "/w/x")], me=5, procs=lambda: table).why("/w/x")
        self.assertIn("your shell is in it: cd out, then run again", why)
        self.assertNotIn("runs in it", why)
        other = WB.Busy([(7, "/w/x")], me=5, procs=lambda: table).why("/w/x")
        self.assertEqual(other, "in use: process 7 runs in it")

    def test_no_scan_counts_every_worktree_busy(self) -> None:
        self.assertIn("no process scan", WB.Busy(None).why("/any"))

    def test_the_sweeps_own_process_does_not_count(self) -> None:
        self.assertIsNone(WB.Busy([(5, "/w/x")], me=5).why("/w/x"))
        self.assertIn("process 6", WB.Busy([(6, "/w/x/sub")], me=5, procs=dict).why("/w/x"))
        self.assertIsNone(WB.Busy([(6, "/w/xy")], me=5).why("/w/x"), "a sibling folder is not inside")

    def test_an_agent_lock_make_ready_kept_after_was_is_still_an_agent_lock(self) -> None:
        kept = "hart: lane branch agent/claude/x; was: claude agent agent-a1 (pid 5)"
        self.assertTrue(WB.is_agent_lock("/w/agent-a1", kept))
        self.assertFalse(WB.is_agent_lock("/w/agent-a1", "hart: lane branch agent/claude/x"))
        self.assertEqual("", WB.claude_text("hart: lane branch agent/claude/x"))


SERVER = "/opt/homebrew/bin/python3 -m http.server 8793"
DAY = WB.HOLDER_AGE


class Kinds(unittest.TestCase):
    def test_each_kind(self) -> None:
        cases = {
            SERVER: "http.server",
            "/usr/bin/python3.13 -m http.server 0 --bind 127.0.0.1": "http.server",
            "-zsh": "idle shell",
            "/bin/bash": "idle shell",
            "fswatch /Users/x/hart/.claude/worktrees/t/www": "watcher",
            "tail -f /tmp/log": "watcher",
            "tail /tmp/log": "other",
            "/usr/local/bin/claude --resume": "protected",
            "node /Users/x/.local/share/claude/versions/2.1/cli.js": "protected",
            "/Applications/JMRI/PanelPro.app/Contents/MacOS/JavaApplicationStub": "protected",
            "python3 lcos_bridge.py": "protected",
            "ssh pi": "protected",
            "python3 -m http.server --directory /x jmri": "protected",
            "python3 serve.py": "other",
        }
        for command, kind in cases.items():
            self.assertEqual(WB.kind_of(command, False), kind, command)

    def test_a_shell_with_a_child_is_not_idle(self) -> None:
        self.assertEqual(WB.kind_of("/bin/zsh", True), "other")

    def test_a_shell_running_a_script_or_command_is_not_idle(self) -> None:
        for command in (
            "bash tools/ops/job.sh",
            "/bin/bash /Users/x/hart/.claude/worktrees/t/tools/job.sh",
            'bash -c "while true; do sleep 1; done"',
            "zsh -lc 'make check'",
            "sh -s",
        ):
            self.assertEqual(WB.kind_of(command, False), "other", command)
        for command in ("/bin/zsh -l", "bash -i", "bash --login", "zsh -il"):
            self.assertEqual(WB.kind_of(command, False), "idle shell", command)

    def test_an_orphaned_script_is_never_planned_for_ending(self) -> None:
        busy = WB.Busy([(77, "/w/t")], me=5, procs=lambda: {77: (1, "bash tools/ops/job.sh")}, kill=lambda p, s: None)
        self.assertIsNotNone(busy.judge("/w/t", DAY * 5))
        self.assertEqual(busy.to_end, {})

    def test_ps_lines_give_parent_and_command(self) -> None:
        self.assertEqual(
            WB.parse_ps("  7     1 python3 -m http.server 1\n 8 7 -zsh\nbad\n"),
            {
                7: (1, "python3 -m http.server 1"),
                8: (7, "-zsh"),
            },
        )


class Holders(unittest.TestCase):
    def busy(self, table: dict, me: int = 5, inside: tuple[int, ...] = ()) -> Any:
        self.table = table
        self.killed: list[tuple[int, int]] = []

        def kill(pid: int, sig: int) -> None:
            self.killed.append((pid, sig))
            self.table.pop(pid, None)

        held = inside or tuple(pid for pid in table if pid != me)
        return WB.Busy([(pid, "/w/t/www") for pid in held], me=me, procs=lambda: dict(self.table), kill=kill)

    def test_a_stale_server_is_named_with_its_kill_command_within_a_day(self) -> None:
        busy = self.busy({62032: (1, SERVER)})
        why = busy.judge("/w/t", DAY - timedelta(hours=1))
        self.assertIsInstance(why, WB.Waiting)
        self.assertIn("process 62032 (http.server, parent gone", why)
        self.assertIn("`kill 62032`", why)
        self.assertEqual(busy.to_end, {})

    def test_past_a_day_it_is_planned_for_ending_and_end_signals_it(self) -> None:
        busy = self.busy({62032: (1, SERVER)})
        self.assertIsNone(busy.judge("/w/t", DAY + timedelta(hours=1)))
        self.assertIsNone(busy.end("/w/t", wait=0.5))
        self.assertEqual(self.killed, [(62032, WB.signal.SIGTERM)])
        self.assertIn("ended process 62032 (http.server", busy.ended["/w/t"][0])

    def test_a_claude_session_is_never_ended(self) -> None:
        busy = self.busy({700: (1, "/usr/local/bin/claude"), 62032: (1, SERVER)})
        why = busy.judge("/w/t", DAY * 5)
        self.assertIsInstance(why, WB.Waiting)
        self.assertIn("process 700 (protected", why)
        self.assertNotIn("kill", why)
        self.assertEqual((busy.to_end, busy.end("/w/t"), self.killed), ({}, None, []))

    def test_a_shell_whose_parent_runs_needs_a_look_and_is_not_ended(self) -> None:
        busy = self.busy(
            {800: (300, "-zsh"), 300: (1, "/Applications/Terminal.app/Contents/MacOS/Terminal")}, inside=(800,)
        )
        why = busy.judge("/w/t", DAY * 5)
        self.assertNotIsInstance(why, WB.Waiting)
        self.assertIn("`kill 800` ends it when nobody uses it", why)
        self.assertEqual(busy.to_end, {})

    def test_an_ancestor_of_the_sweep_is_never_ended(self) -> None:
        busy = self.busy({900: (1, "/bin/sh"), 5: (900, "python3 worktrees.py sweep")})
        self.assertIsNotNone(busy.judge("/w/t", DAY * 5))
        self.assertEqual(busy.to_end, {})

    def test_a_process_that_changed_since_the_scan_is_not_signalled(self) -> None:
        busy = self.busy({62032: (1, SERVER)})
        busy.judge("/w/t", DAY * 2)
        self.table[62032] = (1, "python3 something-else")
        self.assertIn("changed since the scan", busy.end("/w/t"))
        self.assertEqual(self.killed, [])

    def test_one_that_does_not_exit_keeps_the_worktree(self) -> None:
        busy = self.busy({62032: (1, SERVER)})
        busy.kill = lambda pid, sig: None
        busy.judge("/w/t", DAY * 2)
        self.assertIn("did not exit", busy.end("/w/t", wait=0.2))

    def test_one_that_ignores_sigterm_gets_sigkill(self) -> None:
        busy = self.busy({62032: (1, "-bash")})
        busy.judge("/w/t", DAY * 2)

        def ignores_term(pid: int, sig: int) -> None:
            self.killed.append((pid, sig))
            if sig == WB.signal.SIGKILL:
                self.table.pop(pid)

        busy.kill = ignores_term
        self.assertIsNone(busy.end("/w/t", wait=0.2))
        self.assertEqual(self.killed, [(62032, WB.signal.SIGTERM), (62032, WB.signal.SIGKILL)])
        self.assertIn("ended process 62032 (idle shell", busy.ended["/w/t"][0])

    def test_ps_failing_at_the_end_refuses_and_sends_nothing(self) -> None:
        busy = self.busy({62032: (1, SERVER)})
        busy.judge("/w/t", DAY * 2)
        busy.procs = lambda: None
        self.assertIn("ps failed; process 62032 not ended", busy.end("/w/t"))
        self.assertEqual(self.killed, [])

    def test_ps_failing_after_sigterm_refuses_without_claiming_an_end(self) -> None:
        busy = self.busy({62032: (1, SERVER)})
        busy.judge("/w/t", DAY * 2)
        tables = iter([dict(self.table)])
        busy.procs = lambda: next(tables, None)
        busy.kill = lambda pid, sig: self.killed.append((pid, sig))
        self.assertIn("ps failed after SIGTERM", busy.end("/w/t", wait=0.2))
        self.assertEqual((self.killed, busy.ended["/w/t"]), ([(62032, WB.signal.SIGTERM)], []))

    def test_no_ps_table_ends_nothing(self) -> None:
        busy = WB.Busy([(62032, "/w/t")], me=5, procs=lambda: None, kill=lambda p, s: self.fail("no kill expected"))
        self.assertIn("unknown, ps failed", busy.judge("/w/t", DAY * 5))
        self.assertEqual(busy.to_end, {})


class Sweep(unittest.TestCase):
    """A main checkout with origin/main, and a worktree whose branch has a merged PR and whose commit is on
    origin/main."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = os.path.realpath(tmp.name)
        self.main = self.base + "/repo"
        os.makedirs(self.main)
        sh("git", "init", "-q", "-b", "main", self.main, cwd=self.base)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, "a.txt").write_text("a\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        Path(self.main, ".git/info/exclude").write_text("/.claude/progress/\n")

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
        merged = MERGED_AT if merged_ago is None else (datetime.now(UTC) - merged_ago).isoformat()
        self.prs[branch] = [{"headRefOid": head, "mergedAt": merged}]
        return path

    def sweep(self, busy) -> list[str]:
        with mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: self.prs):
            return WT.sweep_repo(
                self.main, WT.worktrees(self.main), WT.SweepRun(False, [], None, WT.Clock(), busy), WT.Scope("main")
            )

    def test_a_merged_clean_agent_worktree_goes_despite_its_live_session_lock(self) -> None:
        path = self.tree("agent-a1")
        lines = self.sweep(WB.Busy([]))
        self.assertFalse(os.path.exists(path), lines)
        self.assertIn("agent lock released", lines[0])

    def test_one_with_changes_stays(self) -> None:
        path = self.tree("agent-a2")
        Path(path, "new.txt").write_text("not committed\n")
        lines = self.sweep(WB.Busy([]))
        self.assertTrue(os.path.exists(path), lines)

    def test_a_non_agent_worktree_keeps_its_live_lock(self) -> None:
        path = self.tree("topic-x")
        lines = self.sweep(WB.Busy([]))
        self.assertTrue(os.path.exists(path), lines)
        self.assertTrue(any("locked" in line for line in lines), lines)

    def test_a_live_session_keeps_its_agent_worktree_within_the_lock_age(self) -> None:
        path = self.tree("agent-a6", merged_ago=WB.AGENT_LOCK_AGE - timedelta(minutes=30))
        lines = self.sweep(WB.Busy([]))
        self.assertTrue(os.path.exists(path), lines)
        self.assertTrue(any("locked" in line for line in lines), lines)

    def test_a_live_session_loses_its_agent_worktree_past_the_lock_age(self) -> None:
        path = self.tree("agent-a7", merged_ago=WB.AGENT_LOCK_AGE + timedelta(minutes=5))
        lines = self.sweep(WB.Busy([]))
        self.assertFalse(os.path.exists(path), lines)

    def test_a_dead_sessions_agent_worktree_goes_after_the_grace_as_before(self) -> None:
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        fresh = self.tree("agent-a8", lock_pid=dead.pid, merged_ago=WT.GRACE - timedelta(minutes=5))
        old = self.tree("agent-a9", lock_pid=dead.pid, merged_ago=WT.GRACE + timedelta(minutes=10))
        with mock.patch.object(WT, "idle_since", return_value=datetime(2026, 1, 1, tzinfo=UTC)):
            lines = self.sweep(WB.Busy([]))
        self.assertTrue(os.path.exists(fresh), lines)
        self.assertFalse(os.path.exists(old), lines)

    def test_no_process_scan_runs_when_nothing_is_due_for_removal(self) -> None:
        path = self.tree("agent-b1", merged_ago=WB.AGENT_LOCK_AGE - timedelta(minutes=30))  # kept by its live lock
        busy = WB.Busy.scan()
        with mock.patch.object(WB, "process_cwds", side_effect=AssertionError("no scan expected")):
            lines = self.sweep(busy)
        self.assertTrue(os.path.exists(path), lines)
        self.assertEqual(busy.scans, 0)

    def test_one_scan_serves_every_removal(self) -> None:
        self.tree("agent-b2")
        self.tree("agent-b3")
        busy = WB.Busy.scan()
        with mock.patch.object(WB, "process_cwds", return_value=[]) as scanned:
            self.sweep(busy)
        self.assertEqual((busy.scans, scanned.call_count), (1, 1))

    def test_a_live_process_in_it_keeps_it_even_unlocked(self) -> None:
        path = self.tree("agent-a3", lock_pid=None)
        os.makedirs(path + "/sub")
        lsof = subprocess.CompletedProcess([], 0, stdout=f"p{os.getpid()}\nn/elsewhere\np4242\nfcwd\nn{path}/sub\n")
        with mock.patch.object(WB.shutil, "which", return_value="/usr/sbin/lsof"):
            busy = WB.Busy(
                None,
                load=lambda: WB.process_cwds(run=lambda argv: lsof),
                procs=lambda: {4242: (999, "python3 -c import time; time.sleep(60)")},
                kill=lambda pid, sig: self.fail("a live process is never ended"),
            )
            with no_host(worktree_list=True):
                lines = self.sweep(busy)
        self.assertTrue(os.path.exists(path), lines)
        self.assertTrue(any("process 4242" in line for line in lines), lines)
        self.assertEqual(busy.scans, 1)

    def held(self, path: str, table: dict) -> Any:
        self.killed: list[int] = []

        def kill(pid: int, sig: int) -> None:
            self.killed.append(pid)
            table.pop(pid, None)

        return WT.Busy([(pid, path + "/www") for pid in table], me=1, procs=lambda: dict(table), kill=kill)

    def test_a_stale_server_a_day_after_the_merge_is_ended_and_the_worktree_removed(self) -> None:
        path = self.tree("agent-c1", lock_pid=None, merged_ago=DAY + timedelta(hours=1))
        Path(path, ".claude/progress").mkdir(parents=True)
        Path(path, ".claude/progress/note.md").write_text("kept\n")
        lines = self.sweep(self.held(path, {62032: (1, SERVER)}))
        self.assertFalse(os.path.exists(path), lines)
        self.assertEqual(self.killed, [62032])
        self.assertIn("ended process 62032 (http.server", lines[0])
        self.assertTrue(Path(self.main, ".claude/progress/note.md").is_file(), "progress files are copied first")

    def test_a_refusal_after_one_holder_ended_names_the_one_ended(self) -> None:
        path = self.tree("agent-c6", lock_pid=None, merged_ago=DAY * 3)
        table = {62032: (1, SERVER), 62033: (1, "-zsh")}
        busy = self.held(path, table)

        def kill(pid: int, sig: int) -> None:
            self.killed.append(pid)
            table.pop(pid, None)
            table[62033] = (1, "zsh -c 'make check'")

        busy.kill = kill
        lines = self.sweep(busy)
        self.assertTrue(os.path.exists(path), lines)
        self.assertEqual(self.killed, [62032])
        kept = [line for line in lines if line.startswith(f"kept {path}")]
        self.assertEqual(len(kept), 1, lines)
        self.assertIn("process 62033 changed since the scan", kept[0])
        self.assertIn("; ended process 62032 (http.server", kept[0])

    def test_within_the_day_it_waits_with_the_pid_and_kill_command(self) -> None:
        path = self.tree("agent-c2", lock_pid=None, merged_ago=DAY - timedelta(hours=1))
        lines = self.sweep(self.held(path, {62032: (1, SERVER)}))
        self.assertTrue(os.path.exists(path), lines)
        self.assertEqual(self.killed, [])
        self.assertTrue(any(line.startswith("waiting") and "`kill 62032`" in line for line in lines), lines)

    def test_uncommitted_work_keeps_it_and_nothing_is_ended(self) -> None:
        path = self.tree("agent-c3", lock_pid=None, merged_ago=DAY * 3)
        Path(path, "draft.txt").write_text("not committed\n")
        lines = self.sweep(self.held(path, {62032: (1, SERVER)}))
        self.assertTrue(Path(path, "draft.txt").is_file(), lines)
        self.assertEqual(self.killed, [])

    def test_a_dry_run_ends_nothing(self) -> None:
        path = self.tree("agent-c4", lock_pid=None, merged_ago=DAY * 3)
        busy = self.held(path, {62032: (1, SERVER)})
        with mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: self.prs):
            lines = WT.sweep_repo(
                self.main, WT.worktrees(self.main), WT.SweepRun(True, [], None, WT.Clock(), busy), WT.Scope("main")
            )
        self.assertTrue(os.path.exists(path), lines)
        self.assertEqual(self.killed, [])
        self.assertIn("; would end process 62032 (http.server", lines[0])

    def test_a_real_orphaned_http_server_is_ended(self) -> None:
        path = self.tree("agent-c5", lock_pid=None, merged_ago=DAY * 3)
        os.makedirs(path + "/www")
        started = subprocess.run(
            ["sh", "-c", f"{sys.executable} -m http.server 0 --bind 127.0.0.1 >/dev/null 2>&1 & echo $!"],
            cwd=path + "/www",
            capture_output=True,
            text=True,
            check=True,
        )
        pid = int(started.stdout.strip())
        self.addCleanup(lambda: subprocess.run(["kill", str(pid)], capture_output=True))
        deadline = time.monotonic() + 5
        while (WB.list_processes() or {}).get(pid, (0, ""))[0] != 1 and time.monotonic() < deadline:
            time.sleep(0.1)
        if (WB.list_processes() or {}).get(pid, (0, ""))[0] != 1:
            self.skipTest("the orphan went to a subreaper, not pid 1")
        # why: the scan is given; ps and the kill are real, on this test's own server only
        lines = self.sweep(WB.Busy([(pid, path + "/www")]))
        self.assertFalse(os.path.exists(path), lines)
        # why: pid 1 reaps the killed orphan a moment later (a cloud box's init takes 1-2 s); ps lists it until then
        deadline = time.monotonic() + 5
        while pid in (WB.list_processes() or {}) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertNotIn(pid, WB.list_processes() or {})


if __name__ == "__main__":
    unittest.main()
