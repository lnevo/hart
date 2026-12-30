# why: the worktree sweep (factory/ship_tidy.py) keeps a tree that is in use or holds a repository of its own

from __future__ import annotations

import os
import subprocess
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

from test_ship_rescue import CRON, LSOF, PROCESS_IN, HoldBase
from test_ship_rows import TIDY, git


class InnerRepositoryCase(HoldBase):
    def inner(self, folder: Path) -> None:
        git(folder, "init", "-q")
        git(folder, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "mine", "--allow-empty")

    def found(self, words: str) -> None:
        self.assertEqual(git(self.tree, "status", "--porcelain"), "")
        self.assertRegex(TIDY.inner_repository(TIDY.registered(self.main)[1]), words)

    def test_below_an_ignored_folder_that_removal_may_drop_an_ordinary_and_a_bare_one(self) -> None:
        self.exclude(".cache/", ".claude/logs/", "__pycache__/")
        for rel in (".cache/deep/x", ".claude/logs/x", "lib/__pycache__/x"):
            folder = self.tree / rel
            for bare in (False, True):
                folder.mkdir(parents=True)
                self.inner(folder)
                if bare:
                    git(self.main, "clone", "-q", "--bare", str(folder), f"{folder}.git")
                    subprocess.run(["rm", "-rf", str(folder)], check=True)
                    folder = folder.with_name("x.git")
                with self.subTest(rel, bare=bare):
                    self.found(f"^changes: {folder.relative_to(self.tree)} holds a repository of its own$")
                subprocess.run(["rm", "-rf", str(folder)], check=True)


class InUseCase(HoldBase):
    """What the old sweep's callers named with --keep, for a clean merged tree and for one with changes."""

    def each(self, words: str) -> None:
        for dirty in (False, True):
            with self.subTest(dirty=dirty):
                self.dirty() if dirty else self.age()
                self.kept(words)

    def test_a_live_sessions_lock(self) -> None:
        self.lock(f"claude agent x (pid {os.getpid()})")
        self.each("locked .claude agent x .pid ")

    def test_a_live_session_behind_the_lane_lock(self) -> None:
        self.lock(f"hart: lane branch agent/claude/topic; was: claude agent x (pid {os.getpid()})")
        self.each("locked .hart: lane branch")

    def test_a_lane_lock_whose_was_part_names_no_process(self) -> None:
        self.lock("hart: lane branch agent/claude/topic; was: the owner still reads it")
        self.each("locked .hart: lane branch")

    @unittest.skipUnless(LSOF, "this host has no lsof")
    def test_with_crons_path_a_process_in_the_tree_or_a_folder_of_it_keeps_it_until_it_ends(self) -> None:
        if subprocess.run([LSOF, "-t", str(self.out)], capture_output=True).stderr:
            self.skipTest("lsof warns about a file system of this host, which keeps every tree")
        folder = self.put("a/b/x.txt", "x\n").parent
        git(self.tree, "add", "a/b/x.txt")
        self.publish("a folder")
        self.merge(25)
        cron = unittest.mock.patch.dict(os.environ, {"PATH": f"{self.main.parent / 'bin'}:{CRON}"})
        with cron, unittest.mock.patch.object(TIDY, "process_in", PROCESS_IN):
            for place, stays in ((folder, self.each), (self.tree, self.kept)):
                busy = subprocess.Popen([sys.executable, "-c", "input()"], cwd=place, stdin=subprocess.PIPE)
                try:
                    stays(f"process {busy.pid} uses it")
                finally:
                    busy.communicate(b"\n")
            self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_the_caller_stands_in_it(self) -> None:
        (self.tree / "inner").mkdir()
        for place in (self.tree, self.tree / "inner"):
            os.chdir(place)
            self.each("it is the current folder")


@unittest.skipUnless(LSOF and sys.platform == "darwin", "git's file watcher and lsof as on the Mac")
class WatcherCase(HoldBase):
    """git's own file watcher, as a Claude Code session starts one for each worktree, holds a finished tree open."""

    def setUp(self) -> None:
        super().setUp()
        Path.home().mkdir()  # why: the watcher goes there when it starts
        patch = unittest.mock.patch.object(TIDY, "process_in", PROCESS_IN)
        patch.start()
        self.addCleanup(patch.stop)

    def watch(self) -> subprocess.Popen:
        argv = ["git", "-C", str(self.tree), "-c", "core.fsmonitor=", "fsmonitor--daemon", "run"]
        quiet, said = subprocess.DEVNULL, self.main.parent / "watcher.txt"
        with said.open("w") as err:
            watcher = subprocess.Popen(argv, cwd=self.main.parent, stdin=quiet, stdout=quiet, stderr=err)
        self.addCleanup(watcher.wait)
        self.addCleanup(watcher.kill)
        for _ in range(100):
            held = subprocess.run([LSOF, "-t", "+D", str(self.tree)], capture_output=True, text=True).stdout.split()
            if str(watcher.pid) in held:
                return watcher
            time.sleep(0.1)
        self.fail(f"the watcher never opened the tree: {said.read_text()}")

    def ends_by_itself(self, watcher: subprocess.Popen) -> None:
        self.assertEqual(watcher.wait(20), 0)
        self.assertFalse(self.tree.exists())

    def test_a_clean_tree_goes_and_its_watcher_ends_and_brings_nothing_back(self) -> None:
        watcher = self.watch()
        self.removed()
        self.ends_by_itself(watcher)
        self.assertFalse(self.gitdir.exists())

    def test_a_dirty_tree_moves_and_its_watcher_ends_and_brings_nothing_back(self) -> None:
        self.put("work.txt", "mine\n")
        watcher = self.watch()
        self.age()
        self.assertRegex(self.sweep(), "^moved topic whole to ")
        self.ends_by_itself(watcher)
        self.assertEqual((self.held()[0] / "tree/work.txt").read_text(), "mine\n")

    def test_a_shell_in_the_tree_keeps_it_whatever_its_command_ends_in(self) -> None:
        argv = ["/bin/sh", "-c", "read answer; echo fsmonitor--daemon run"]
        shell = subprocess.Popen(argv, cwd=self.tree, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        try:
            self.kept(f"process {shell.pid} uses it")
        finally:
            shell.communicate(b"\n")
        self.removed()

    def test_a_second_process_still_keeps_the_tree_and_the_watcher_is_never_stopped(self) -> None:
        watcher = self.watch()
        busy = subprocess.Popen([sys.executable, "-c", "input()"], cwd=self.tree, stdin=subprocess.PIPE)
        try:
            self.kept(f"process {busy.pid} uses it")
            self.assertIsNone(watcher.poll())
        finally:
            busy.communicate(b"\n")
        self.removed()


if __name__ == "__main__":
    unittest.main()
