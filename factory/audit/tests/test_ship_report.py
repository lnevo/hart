# why: what the worktree sweep (factory/ship_tidy.py) tells its callers, its dry run, and repositories and people inside a tree

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

from test_ship_rescue import CRON, LOCKS, LSOF, PROCESS_IN, HoldBase, ago, snapshot
from test_ship_rows import SHIP, TIDY, git


class ReflogCase(HoldBase):
    def setUp(self) -> None:
        super().setUp()
        self.dirty()
        self.old = int(time.time()) - 48 * 3600

    def test_an_address_in_the_message_of_a_line_that_has_none_is_not_its_date(self) -> None:
        log = self.gitdir / "logs/HEAD"
        line = f"{'1' * 40} {'2' * 40} t {int(time.time())} +0000\tsaid by <t@example.com> {self.old} +0000\n"
        log.write_bytes(log.read_bytes() + line.encode())
        self.kept("changes: .. work.txt; it changed in the last 24 hours")

    def test_only_the_log_of_a_real_submodule_git_folder_counts_by_its_lines(self) -> None:
        text = (self.gitdir / "logs/HEAD").read_bytes()
        for rel in ("modules/x", "modules/x/modules/deep/inner"):
            home = self.gitdir / rel
            git(self.main, "init", "-q", "--bare", str(home))
            (home / "logs").mkdir()
            (home / "logs/HEAD").write_bytes(text)
            self.age()
            os.utime(home / "logs/HEAD")
            self.assertLess(LOCKS.changed_at(str(home / "logs/HEAD"), self.gitdir), time.time() - 24 * 3600)
        copy = self.gitdir / "modules/x/backup/logs/HEAD"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(text)
        backup = copy.parents[1]
        swap = lambda: (backup / "objects").rename(backup / "refs")  # noqa: E731
        parts = (backup / "HEAD").touch, (backup / "objects").mkdir, swap
        for part in (lambda: None, *parts):  # why: a git folder has HEAD, objects and refs; any two make none
            part()
            self.age()
            os.utime(copy)
            self.kept("changes: .. work.txt; it changed in the last 24 hours")


class InnerRepositoryCase(HoldBase):
    def inner(self, folder: Path) -> None:
        git(folder, "init", "-q")
        git(folder, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "mine", "--allow-empty")

    def stays(self, folder: Path, words: str) -> None:
        self.assertEqual(git(self.tree, "status", "--porcelain"), "")
        for hours in (2, 25):  # why: from a day after the merge on, a change moves the tree and never deletes it
            self.merge(hours)
            with self.subTest(hours):
                self.kept(words)
                with self.assertRaisesRegex(SHIP.ShipError, words):
                    self.rm()
                self.assertEqual(git(folder, "log", "-1", "--format=%s"), "mine")

    def test_in_a_tracked_folder_of_a_submodule(self) -> None:
        sub = self.module()
        (sub / "lib/deep").mkdir(parents=True)
        (sub / "lib/deep/x.txt").write_text("x\n")
        git(sub, "add", "lib/deep/x.txt")
        git(sub, "commit", "-qm", "a folder")
        self.send(sub, "HEAD", "main")
        self.publish("bump")
        self.inner(sub / "lib")
        self.stays(sub / "lib", "external/other/lib holds a repository of its own")

    def test_a_file_a_submodule_was_told_not_to_look_at(self) -> None:
        sub = self.module()
        git(sub, "update-index", "--skip-worktree", "a.txt")
        (sub / "a.txt").write_text("mine\n")
        self.kept("external/other/a.txt is marked")

    def test_in_tracked_folders_of_the_tree_one_with_a_carriage_return_in_its_name(self) -> None:
        for name in ("plain", "odd\rname", "odd\r\nname"):
            self.put(f"{name}/x.txt", "outer\n")
            git(self.tree, "add", f"{name}/x.txt")
            self.publish("a tracked folder")
            self.inner(self.tree / name)
            with self.subTest(name):
                self.stays(self.tree / name, f"changes: {name} holds a repository of its own")
            subprocess.run(["rm", "-rf", str(self.tree / name / ".git")], check=True)

    def test_beside_a_tracked_folder_whose_name_differs_only_in_the_line_end(self) -> None:
        self.exclude("__pycache__/")
        self.put("lib/__pycache__/a\rname/t", "outer\n")
        git(self.tree, "add", "-f", "lib/__pycache__/a\rname/t")
        self.publish("a tracked folder")
        folder = self.tree / "lib/__pycache__/a\nname"
        folder.mkdir()
        self.inner(folder)
        self.stays(folder, "changes: lib/__pycache__/a\nname holds a repository of its own")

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
                    self.stays(folder, f"changes: {folder.relative_to(self.tree)} holds a repository of its own")
                subprocess.run(["rm", "-rf", str(folder)], check=True)

    def test_one_that_comes_after_the_check_keeps_the_tree(self) -> None:
        self.exclude(".cache/")
        late = self.tree / ".cache/x"
        with self.after_the_check(lambda: (late.mkdir(parents=True), self.inner(late))):
            self.kept("changes: .cache/x holds a repository of its own")

    def test_a_folder_that_cannot_be_read_keeps_the_tree_and_a_link_is_not_followed(self) -> None:
        self.exclude(".cache/")
        other = self.main.parent / "other"
        other.mkdir()
        self.inner(other)
        shut = self.put(".cache/shut/x", "x\n").parent
        (self.tree / ".cache/link").symlink_to(other)
        real = os.scandir
        refuse = lambda top: real(top) if str(top) != str(shut) else (_ for _ in ()).throw(PermissionError("shut"))  # noqa: E731
        with unittest.mock.patch.object(os, "scandir", refuse):
            self.kept("cannot tell if it holds a repository .shut")
        self.removed()
        self.assertEqual(git(other, "log", "-1", "--format=%s"), "mine")

    def test_a_submodule_that_has_its_git_folder_in_it_goes_with_the_tree(self) -> None:
        sub = self.module()
        home = self.repo(sub)
        git(sub, "config", "--unset", "core.worktree")
        (sub / ".git").unlink()
        home.rename(sub / ".git")
        self.assertEqual(self.repo(sub), sub / ".git")
        self.merge(2)
        self.removed()

    def test_a_git_folder_in_capitals_counts_and_a_folder_with_a_part_of_one_does_not(self) -> None:
        top = self.main.parent / "top"
        (top / "x/objects").mkdir(parents=True)
        (top / "x/HEAD").touch()
        self.assertEqual(LOCKS.inner_repository(top, set(), time.monotonic() + 60), "")
        (top / "x/objects").rename(top / "x/refs")
        self.assertEqual(LOCKS.inner_repository(top, set(), time.monotonic() + 60), "")
        (top / "y/.GIT").mkdir(parents=True)
        self.assertEqual(LOCKS.inner_repository(top, set(), time.monotonic() + 60), "y")

    def test_a_search_that_runs_out_of_time_starts_no_removal(self) -> None:
        tree = TIDY.registered(self.main)[1]._replace(deadline=0)
        with self.assertRaises(TIDY.OutOfTime):
            TIDY.inner_repository(tree)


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


class GateCase(HoldBase):
    def test_the_last_check_and_the_removal_of_a_clean_tree_run_inside_the_gate(self) -> None:
        shut = []

        def look() -> None:
            with self.assertRaises(LOCKS.GateShut), LOCKS.gate(self.main):
                pass
            shut.append(1)

        real = TIDY.why_kept
        check = lambda *a, **kw: (look(), real(*a, **kw))[1]  # noqa: E731
        with unittest.mock.patch.object(TIDY, "why_kept", check):
            with self.before_git("worktree", "remove", act=look):
                self.removed()
        self.assertEqual(len(shut), 2)

    def test_wt_rm_checks_and_removes_inside_the_gate_and_takes_it_once(self) -> None:
        shut = []

        def look() -> None:
            with self.assertRaises(LOCKS.GateShut), LOCKS.gate(self.main):
                pass
            shut.append(1)

        real = TIDY.why_kept
        check = lambda *a, **kw: (look(), real(*a, **kw))[1]  # noqa: E731
        with unittest.mock.patch.object(TIDY, "why_kept", check):
            with self.before_git("worktree", "remove", act=look):
                self.assertRegex(self.rm(), "^removed topic")
        self.assertEqual(len(shut), 2)
        self.assertFalse(self.tree.exists())

    def test_wt_rm_stops_with_one_line_while_a_sweep_holds_the_gate_and_removes_nothing(self) -> None:
        with LOCKS.gate(self.main):
            with self.assertRaisesRegex(SHIP.ShipError, "^topic is kept: .*another sweep runs"):
                self.rm()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(SHIP.main(["rm", "topic"]), 1)
        self.assertRegex(err.getvalue(), r"\Amake rm: topic is kept: [^\n]*another sweep runs[^\n]*\n\Z")
        self.assertTrue(self.tree.exists())
        self.assertRegex(self.rm(), "^removed topic")
        self.assertFalse(self.tree.exists())

    def test_a_shut_gate_keeps_every_tree_and_the_dry_run_says_the_same(self) -> None:
        for dirty in (False, True):
            self.dirty() if dirty else None
            for dry in (True, False):
                report: list[dict] = []
                with self.subTest(dirty=dirty, dry=dry), LOCKS.gate(self.main):
                    lines = TIDY.sweep(self.main, report=report, dry=dry)
                    self.assertRegex(lines[0], "^waiting topic: .*another sweep runs")
                    self.assertEqual([(e["action"], e["reason"]) for e in report], [("waiting", "busy")])
                    self.assertIs(SHIP.ship_report.complete(report), False)
                    self.assertTrue(self.tree.exists())

    def test_a_dry_run_with_a_shut_gate_does_not_look_for_a_half_moved_tree(self) -> None:
        self.dirty()
        with unittest.mock.patch.object(TIDY, "point", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, self.sweep)
        with LOCKS.gate(self.main):
            (line,) = TIDY.sweep(self.main, dry=True)
        self.assertRegex(line, "^held worktrees: not looked at .another sweep runs")


class ReportCase(HoldBase):
    def report(self, *more: str, code: int = 0) -> dict:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(SHIP.main(["sweep", "--json", *more]), code)
        return json.loads(out.getvalue())

    def entry(self, *more: str, complete: bool = True) -> tuple[str, str]:
        data = self.report(*more)
        self.assertIs(data["complete"], complete)
        (entry,) = data["entries"]
        self.assertEqual(set(entry), {"action", "path", "branch", "reason", "since"})
        self.assertEqual((entry["path"], entry["branch"]), (str(self.tree), "agent/claude/topic"))
        self.since = entry["since"]
        return entry["action"], entry["reason"]

    def test_a_merged_tree_has_the_merge_time_and_the_old_sweeps_codes(self) -> None:
        def ignored() -> None:
            self.exclude("*.out")
            self.put("late.out", "x\n")

        stamp = ago(2)
        self.gh({"merged": [{"number": 4, "mergedAt": stamp}]})
        steps = (
            (("kept", "ignored"), ignored, (self.tree / "late.out").unlink),
            (("kept", "dirty"), lambda: self.put("w.txt", "x\n"), (self.tree / "w.txt").unlink),
            (
                ("waiting", "locked"),
                lambda: self.lock("no pid"),
                lambda: git(self.main, "worktree", "unlock", str(self.tree)),
            ),
            (("waiting", "in-use"), lambda: os.chdir(self.tree), lambda: os.chdir(self.main)),
            (
                ("kept", "stopped"),
                lambda: (self.gitdir / "MERGE_HEAD").write_text("x\n"),
                (self.gitdir / "MERGE_HEAD").unlink,
            ),
        )
        for wanted, act, undo in steps:
            act()
            with self.subTest(wanted):
                self.assertEqual(self.entry(), wanted)
                self.assertEqual(self.since, stamp)
            undo()
        with unittest.mock.patch.object(TIDY, "process_in", return_value="process 9 uses it"):
            self.assertEqual(self.entry(), ("waiting", "busy"))
        self.gh({"merged": [{"number": 4, "mergedAt": stamp}], "open": [{"number": 5}]})
        self.assertEqual(self.entry(), ("waiting", "open-pr"))
        self.merge(0)
        self.assertEqual(self.entry(), ("waiting", "grace"))
        self.gh({"merged": [{"number": 4, "mergedAt": stamp}]})
        with self.before_git("worktree", "remove", act=lambda: (_ for _ in ()).throw(SHIP.ShipError("x\nno"))):
            self.assertEqual(self.entry(), ("kept", "refused"))
        self.assertEqual(self.entry(), ("removed", "merged"))

    def test_a_dirty_tree_waits_for_its_quiet_day_fails_to_move_and_goes(self) -> None:
        self.put("work.txt", "mine\n")
        self.assertEqual(self.entry(), ("waiting", "dirty"))  # why: the sweep moves it later, so no owner alarm
        self.age()
        with LOCKS.gate(self.main):
            self.assertEqual(self.entry(complete=False), ("waiting", "busy"))
        with unittest.mock.patch.object(os, "rename", side_effect=OSError("no")):
            self.assertEqual(self.entry(), ("kept", "rescue-failed"))
        self.assertEqual(self.entry(), ("removed", "rescue"))

    def test_a_tree_with_no_line_has_an_entry_too(self) -> None:
        said = ["worktree sweep: nothing merged to remove"]
        self.gh({})
        self.assertEqual(self.entry(), ("waiting", "fresh"))
        self.put("work.txt", "mine\n")
        self.assertEqual(self.entry(), ("kept", "no-pr-dirty"))
        self.commit()
        self.assertEqual(self.entry(), ("kept", "no-pr-ahead"))
        self.gh({"all": [{"state": "OPEN"}, {"state": "MERGED"}]})
        self.assertEqual(self.entry(), ("waiting", "open-pr"))
        self.gh({"all": [{"state": "MERGED"}]})
        self.assertEqual(self.entry(), ("kept", "reused"))
        self.assertEqual(self.report()["lines"], said)
        self.assertEqual(TIDY.sweep(self.main), said)

    def test_an_idle_tree_goes_with_its_own_code_and_a_short_name_is_read_right(self) -> None:
        self.gh({})
        self.age()
        self.assertEqual(self.entry("--dry-run"), ("would remove", "no-pr"))
        self.assertEqual(self.entry(), ("removed", "no-pr"))
        tree = TIDY.Tree(self.tree.with_name("re"), "b", "")
        found = TIDY.entry(self.main, tree, "would remove re", ago(2))
        self.assertEqual((found["action"], found["reason"]), ("would remove", "merged"))

    def test_an_idle_tree_with_changes_and_no_merged_pr_is_live_work_and_no_leftover(self) -> None:
        self.gh({})
        self.dirty()
        self.assertEqual(self.entry(), ("kept", "no-pr-dirty"))
        self.assertRegex(self.report()["lines"][0], "^kept topic: changes: .. work.txt")
        self.gh({"all": [{"state": "CLOSED"}]})
        self.assertEqual(self.entry(), ("kept", "reused"))

    def test_a_lock_that_comes_after_the_check_is_a_wait(self) -> None:
        late = lambda *a: (self.gitdir / "locked").write_text("late\n") and ()  # noqa: E731
        with unittest.mock.patch.object(LOCKS, "save_progress", late):
            self.assertEqual(self.entry(), ("waiting", "busy"))

    def test_a_dry_run_that_lacks_one_pr_head_still_judges_the_rest(self) -> None:
        self.gh({"merged": [{"number": 4, "headRefOid": "1" * 40}]})
        self.assertEqual(self.entry("--dry-run"), ("waiting", "not-fetched"))
        self.assertIsNotNone(self.since)
        git(self.main, "worktree", "add", "-q", "--detach", str(self.tree.with_name("zz-next")), "origin/main")
        data = self.report("--dry-run")
        self.assertEqual([e["reason"] for e in data["entries"]], ["not-fetched", "idle"])
        self.assertIs(data["complete"], True)
        git(self.main, "worktree", "remove", str(self.tree.with_name("zz-next")))
        (self.main.parent / "bin/gh").write_text("#!/bin/sh\nexit 1\n")
        self.assertEqual(self.entry("--dry-run", complete=False), ("waiting", "unknown"))

    def test_an_ancestry_check_that_runs_out_of_time_is_unknown_and_not_a_missing_pr_head(self) -> None:
        self.gh({"merged": [{"number": 4, "headRefOid": "1" * 40}]})
        real = subprocess.run

        def run(argv, *a, **kw):
            if argv[:2] == ["git", "merge-base"] and argv[-1] == "1" * 40:
                raise subprocess.TimeoutExpired(argv, 10)
            return real(argv, *a, **kw)

        with unittest.mock.patch.object(subprocess, "run", run):
            self.assertEqual(self.entry(complete=False), ("waiting", "unknown"))

    def test_a_failed_check_behind_a_file_name_or_in_a_folder_with_an_odd_name_is_not_complete(self) -> None:
        self.dirty()
        with unittest.mock.patch.object(LOCKS, "newest", side_effect=OSError("shut")):
            self.assertEqual(self.entry(complete=False), ("kept", "dirty"))
        odd = self.tree.with_name("blocked (old)")
        git(self.main, "worktree", "move", str(self.tree), str(odd))
        self.tree = odd
        self.age()
        with LOCKS.gate(self.main):
            self.assertEqual(self.entry(complete=False), ("waiting", "busy"))

    def test_a_status_that_times_out_is_unknown_and_one_that_fails_on_a_name_like_that_is_not(self) -> None:
        cut = subprocess.TimeoutExpired(["git", "status"], 1)
        with unittest.mock.patch.object(LOCKS, "changes", side_effect=cut):
            self.assertEqual(self.entry(complete=False), ("waiting", "unknown"))
        named = OSError("git status: warning: could not open directory 'timed out/'")
        with unittest.mock.patch.object(LOCKS, "changes", side_effect=named):
            self.assertEqual(self.entry(), ("kept", "refused"))

    def test_a_git_call_that_times_out_in_any_check_is_not_complete(self) -> None:
        self.merge(2)
        real = subprocess.run
        for word in ("--ignored=matching", "-v"):

            def run(argv, *a, word=word, **kw):
                if word in argv:
                    raise subprocess.TimeoutExpired(argv, 10)
                return real(argv, *a, **kw)

            with self.subTest(word), unittest.mock.patch.object(subprocess, "run", run):
                self.assertIs(self.report()["complete"], False)

    def test_other_peoples_words_in_a_line_do_not_make_the_sweep_incomplete(self) -> None:
        words = "git worktree list timed out, cannot tell"
        self.lock(words)
        self.assertEqual(self.entry(), ("waiting", "locked"))
        self.assertRegex(self.report()["lines"][0], f"^waiting topic: locked .{words}")
        git(self.main, "worktree", "unlock", str(self.tree))
        self.merge(2)
        self.put("cannot tell another sweep runs", "x\n")
        self.assertEqual(self.entry(), ("kept", "dirty"))
        self.exclude("*runs")
        self.assertEqual(self.entry(), ("kept", "ignored"))

    def test_what_git_does_not_list_in_a_worktrees_folder_has_a_line_and_stays(self) -> None:
        trees, other = self.tree.parent, self.main.parent / "other"
        plugin = self.main / TIDY.SUBMODULES[0] / ".claude/worktrees/agent-b"
        (trees / "left-over").mkdir()
        (trees / "notes.log").write_text("x\n")
        (trees / ".hidden").mkdir()
        git(self.main, "clone", "-q", str(self.main.parent / "origin.git"), str(other))
        for path in (trees / "agent-a", plugin):
            git(other, "worktree", "add", "-q", "--detach", str(path))
        for name in ("left-over", ".hidden"):
            os.utime(trees / name, (time.time() - 3600,) * 2)
        self.assertEqual(len(TIDY.strays(self.main, TIDY.registered(self.main), None)), 1)  # why: the rest are new
        for path in (trees / "agent-a", trees / "notes.log", plugin):
            os.utime(path, (time.time() - 3600,) * 2)
        self.assertEqual(len(TIDY.sweep(self.main, "agent/claude/topic", dry=True)), 1)  # why: a land's own sweep
        data = self.report()
        found = {e["path"]: (e["action"], e["reason"]) for e in data["entries"]}
        mine, stray = ("waiting", "submodule"), ("kept", "stray")
        wanted = {trees / "agent-a": mine, plugin: mine, trees / "left-over": stray, trees / "notes.log": stray}
        self.assertEqual(found, {str(self.tree): ("removed", "merged")} | {str(p): e for p, e in wanted.items()})
        said = [line.split(":")[0] for line in data["lines"][1:]]
        self.assertEqual(said, ["waiting agent-a", "kept left-over", "kept notes.log", "waiting agent-b"])
        self.assertIs(data["complete"], True)
        self.assertTrue(all(path.exists() for path in wanted))

    def looked(self) -> dict[str, tuple[str, str]]:
        """Name to (the sweep's words, reason) of each stray, an hour after it came."""
        report: list[dict] = []
        lines = TIDY.strays(self.main, TIDY.registered(self.main), report)
        return {Path(e["path"]).name: (line, e["reason"]) for line, e in zip(lines, report, strict=True)}

    def old_link(self, link: Path, target: Path) -> None:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
        os.utime(link, (time.time() - 3600,) * 2, follow_symlinks=False)

    def test_a_link_in_a_worktrees_folder_is_named_and_neither_followed_nor_asked(self) -> None:
        trees, other = self.tree.parent, self.main.parent / "other"
        git(self.main, "clone", "-q", str(self.main.parent / "origin.git"), str(other))
        self.old_link(trees / "to-other", other)
        self.old_link(trees / "to-topic", self.tree)
        self.old_link(self.main / TIDY.SUBMODULES[0] / ".claude/worktrees", other)
        self.old_link(trees / "half/.git", other / ".git")
        os.utime(trees / "half", (time.time() - 3600,) * 2)
        with unittest.mock.patch.object(LOCKS, "git_in", side_effect=AssertionError("git ran")):
            found = self.looked()
        self.assertEqual(found.pop("half"), ("kept half: git cannot read it; look at it", "stray"))
        self.assertEqual(set(found), {"to-other", "to-topic", "worktrees"})
        for line, reason in found.values():
            self.assertRegex(line, "^kept .* has a symbolic link in it; look at it$")
            self.assertEqual(reason, "stray")

    def test_a_program_in_a_stray_folder_is_not_run_and_a_checkout_git_cannot_read_is_not_for_deletion(self) -> None:
        folder, marker = self.tree.with_name("broken"), self.main.parent / "ran"
        folder.mkdir()
        (folder / ".git").write_text("gitdir: /nowhere/.git/worktrees/broken\n")
        (folder / "git").write_text(f"#!/bin/sh\ntouch {marker}\n")
        (folder / "git").chmod(0o755)
        os.utime(folder, (time.time() - 3600,) * 2)
        with unittest.mock.patch.dict(os.environ, {"PATH": f".{os.pathsep}{os.environ['PATH']}"}):
            found = self.looked()
        self.assertFalse(marker.exists())
        self.assertEqual(found, {"broken": ("kept broken: git cannot read it; look at it", "stray")})

    def test_a_stray_that_cannot_be_read_hides_no_other_and_is_not_for_deletion(self) -> None:
        trees, real, listdir = self.tree.parent, Path.lstat, os.listdir
        for name in ("a-gone", "b-shut", "c-plain"):
            (trees / name).mkdir()
            os.utime(trees / name, (time.time() - 3600,) * 2)

        def lstat(path: Path) -> os.stat_result:
            return self.refuse() if path.name == "a-gone" else real(path)

        def names(path: Path) -> list[str]:
            return self.refuse() if Path(path).name == "b-shut" else listdir(path)

        with (
            unittest.mock.patch.object(Path, "lstat", lstat),
            unittest.mock.patch.object(os, "listdir", names),
        ):
            found = self.looked()
        self.assertEqual(list(found), ["a-gone", "b-shut", "c-plain"])
        for name in ("a-gone", "b-shut"):
            self.assertRegex(found[name][0], f"^kept {name}: it cannot be read .*; look at it$")
        self.assertEqual(
            found["c-plain"][0], "kept c-plain: not a worktree git knows; look at it, then delete it by hand"
        )

    def test_a_worktrees_folder_that_cannot_be_read_has_a_line(self) -> None:
        home, real = self.tree.parent, Path.iterdir
        os.utime(home, (time.time() - 3600,) * 2)
        shut = lambda path: self.refuse() if path == home else real(path)  # noqa: E731
        with unittest.mock.patch.object(Path, "iterdir", shut):
            self.assertIn("worktrees", self.looked())

    def test_detached_and_outside_trees_have_entries_and_a_held_one_has_none(self) -> None:
        self.dirty()
        self.assertEqual(self.entry(), ("removed", "rescue"))
        self.gh({})
        outside, inside = self.main.parent / "outside", self.tree.with_name("loose")
        for path in (outside, inside):
            git(self.main, "worktree", "add", "-q", "--detach", str(path), "origin/main")
        git(inside, "commit", "-q", "--allow-empty", "-m", "loose")
        data = self.report()
        found = {e["path"]: (e["action"], e["reason"], e["branch"]) for e in data["entries"]}
        head = git(inside, "rev-parse", "HEAD")[:8]
        base = git(outside, "rev-parse", "HEAD")[:8]
        self.assertEqual(found, {str(outside): ("waiting", "idle", base), str(inside): ("kept", "unpushed", head)})
        self.assertIs(data["complete"], True)

    def test_a_failed_lookup_is_unknown_and_never_live_work(self) -> None:
        (self.main.parent / "bin/gh").write_text("#!/bin/sh\nexit 1\n")
        self.assertEqual(self.entry(complete=False), ("waiting", "unknown"))

    def test_a_sweep_out_of_time_or_shut_out_is_not_complete(self) -> None:
        self.assertIs(SHIP.ship_report.complete(self.report("--budget", "-1")["entries"]), False)
        self.dirty()
        with unittest.mock.patch.object(TIDY, "point", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, self.sweep)
        with LOCKS.gate(self.main):
            data = self.report()
        self.assertRegex(data["lines"][0], "^held worktrees: not looked at")
        self.assertIs(data["complete"], False)
        self.assertIs(self.report()["complete"], True)

    def test_a_worktree_list_that_fails_or_is_empty_is_valid_json_and_not_complete(self) -> None:
        real = TIDY.run
        for answer in (SHIP.ShipError("git worktree list failed"), ""):

            def run(repo: Path, *argv: str, answer=answer, **kw) -> str:
                if argv[:3] != ("git", "worktree", "list"):
                    return real(repo, *argv, **kw)
                if answer:
                    raise answer
                return ""

            with self.subTest(str(answer)), unittest.mock.patch.object(TIDY, "run", run):
                self.assertEqual(self.report(code=1), {"lines": [], "entries": [], "complete": False})

    def test_a_later_worktree_list_that_fails_or_is_empty_keeps_the_tree_and_is_not_complete(self) -> None:
        real = TIDY.run
        for answer in (SHIP.ShipError("git worktree list failed (128):\nno"), ""):
            lists: list[int] = []

            def run(repo: Path, *argv: str, answer=answer, lists=lists, **kw) -> str:
                lists += [1] if argv[:3] == ("git", "worktree", "list") else []
                if argv[:3] != ("git", "worktree", "list") or len(lists) == 1:
                    return real(repo, *argv, **kw)
                if answer:
                    raise answer
                return ""

            with self.subTest(str(answer)), unittest.mock.patch.object(TIDY, "run", run):
                data = self.report()
                self.assertRegex(data["lines"][0], "^waiting topic: git worktree list ")
                self.assertEqual(data["entries"][0]["reason"], "unknown")
                self.assertIs(data["complete"], False)

    def test_a_last_head_check_that_runs_out_of_time_keeps_the_tree_and_is_not_complete(self) -> None:
        real = subprocess.run

        def run(argv, *a, **kw):
            if "--symbolic-full-name" in argv:
                raise subprocess.TimeoutExpired(argv, 10)
            return real(argv, *a, **kw)

        with unittest.mock.patch.object(subprocess, "run", run):
            data = self.report()
        self.assertRegex(data["lines"][0], "^waiting topic: .*cannot tell if its HEAD moved")
        self.assertIs(data["complete"], False)

    def test_a_check_that_runs_out_of_time_is_not_complete(self) -> None:
        with unittest.mock.patch.object(TIDY, "process_in", return_value="process 9 uses it"):
            self.assertIs(self.report()["complete"], True)
        cut = SHIP.ShipError(f"git rev-parse did not finish: {subprocess.TimeoutExpired(['git'], 1)}")
        unsure = "cannot tell if a process uses it (TimeoutExpired)"
        for name, how in (("process_in", {"return_value": unsure}), ("git_dir", {"side_effect": cut})):
            with self.subTest(name), unittest.mock.patch.object(TIDY, name, **how):
                self.assertIs(self.report()["complete"], False)

    def test_a_sweep_that_ends_past_its_budget_is_not_complete(self) -> None:
        clock = [0.0]
        slow = lambda *a: clock.__setitem__(0, 5.0) or "process 9 uses it"  # noqa: E731
        with (
            unittest.mock.patch.object(TIDY.time, "monotonic", lambda: clock[0]),
            unittest.mock.patch.object(TIDY, "process_in", slow),
        ):
            data = self.report("--budget", "4")
        self.assertEqual((len(data["entries"]), data["complete"]), (1, False))


class DryRunCase(HoldBase):
    def look(self) -> tuple:
        git_files = snapshot(self.main / ".git")
        held = snapshot(self.hold) if self.hold.exists() else None
        tree = snapshot(self.tree) if self.tree.exists() else None
        return git_files, tree, held, git(self.main, "worktree", "list", "--porcelain"), self.hold.parent.exists()

    def says(self, words: str, reason: str = "") -> None:
        git(self.main, "commit", "-q", "--allow-empty", "-m", "a new commit on origin")
        git(self.main, "push", "-q", str(self.main.parent / "origin.git"), "HEAD:main")
        before, report = self.look(), []
        (line,) = TIDY.sweep(self.main, report=report, dry=True)
        self.assertRegex(line, words)
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("would remove", reason)] if reason else [])
        self.assertEqual(self.look(), before)

    def test_a_clean_merged_tree(self) -> None:
        self.commit()
        self.merge(25)
        self.lock("claude agent x (pid 999999)")
        self.put("pr-body.md", "mine\n")
        self.put(".claude/progress/note.md", "mine\n")
        self.age()
        self.says("^would remove topic .its session pid 999999 is gone.$", "merged")
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")

    def test_a_dirty_tree_due_to_move(self) -> None:
        self.dirty()
        self.says("^would move topic whole to ", "rescue")
        self.assertRegex(TIDY.sweep(self.main)[0], "^moved topic whole to ")

    def test_a_move_that_was_stopped_part_way(self) -> None:
        self.dirty()
        with unittest.mock.patch.object(TIDY, "point", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, self.sweep)
        self.says(f"^held worktree {self.tree}: git would know its new place again$")
        self.assertEqual(TIDY.sweep(self.main), [f"held worktree {self.tree}: git knows its new place again"])

    def test_a_tree_that_could_not_move_is_kept(self) -> None:
        self.dirty()
        (self.tree / ".git").write_text(f"gitdir: {os.path.relpath(self.gitdir, self.tree)}\n")
        self.age()
        before = self.look()
        self.assertRegex(TIDY.sweep(self.main, dry=True)[0], "^kept topic: .*its .git file does not name")
        self.assertEqual(self.look(), before)

    def test_no_pr_head_is_fetched(self) -> None:
        self.gh({"merged": [{"number": 4, "headRefOid": "1" * 40}]})
        real, calls = subprocess.run, []
        spy = lambda argv, *a, **kw: calls.append(argv) or real(argv, *a, **kw)  # noqa: E731
        with unittest.mock.patch.object(subprocess, "run", spy):
            self.assertIn("PR head not local", TIDY.sweep(self.main, dry=True)[0])
        self.assertFalse([c for c in calls if "fetch" in c])

    def test_the_command_line_passes_it_on(self) -> None:
        with unittest.mock.patch.object(TIDY, "sweep", return_value=[]) as sweep:
            self.assertEqual(SHIP.main(["sweep", "--dry-run", "--budget", "9"]), 0)
        self.assertEqual((sweep.call_args.kwargs["dry"], sweep.call_args.kwargs["budget"]), (True, 9))


if __name__ == "__main__":
    unittest.main()
