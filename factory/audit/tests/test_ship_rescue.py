# why: a merged worktree left dirty is moved aside whole after 24 hours, and the checks that keep one (factory/ship_tidy.py)

from __future__ import annotations

import errno
import fcntl
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from test_ship_rows import SHIP, TIDY, git
from test_ship_tidy import SubmoduleBase
from worktrees_case import WT  # why: it puts factory/agent on the path

import age_prune
import housekeeping
import progress_prune

LOCKS = TIDY.ship_locks
PROCESS_IN = TIDY.process_in  # why: TidyBase replaces it
CRON = "/usr/bin:/bin"
LSOF = shutil.which("lsof", path=f"{CRON}:/usr/sbin")
MOVED = {(1, "locked"), (1, "gitdir")}  # why: what a lock and a repair write in the git folder
LOOK = ("git", "--no-optional-locks", "status", "--porcelain", "--ignored")


def ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def snapshot(*tops: Path) -> dict[tuple[int, str], tuple[int, bytes]]:
    found = {}
    for n, top in enumerate(tops):
        for folder, dirs, files in os.walk(top):
            for path in (Path(folder, name) for name in [*dirs, *files]):
                link = os.fsencode(os.readlink(path)) if path.is_symlink() else None
                data = link if link is not None else b"" if path.is_dir() else path.read_bytes()
                found[n, str(path.relative_to(top))] = (path.lstat().st_mode, data)
    return {key: found[key] for key in found.keys() - MOVED}


class HoldBase(SubmoduleBase):
    def setUp(self) -> None:
        super().setUp()
        home = self.main.parent / "home"
        patch = unittest.mock.patch.dict(os.environ, {"HOME": str(home)})
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(Path.home(), home)
        self.hold = home / ".cache/hart/held-worktrees"
        self.gitdir = Path(git(self.tree, "rev-parse", "--absolute-git-dir"))
        self.exclude(".claude/progress/")
        self.merge(25)

    def exclude(self, *rules: str) -> None:
        with (self.main / ".git/info/exclude").open("a") as f:
            f.write("".join(f"{rule}\n" for rule in rules))

    def merge(self, hours: float) -> None:
        self.gh({"merged": [{"number": 4, "mergedAt": ago(hours)}]})

    def put(self, rel: str, text: str) -> Path:
        file = self.tree / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, newline="")
        return file

    def age(self, hours: float = 25, *tops: Path) -> None:
        then = time.time() - hours * 3600
        for folder, dirs, files in (row for top in tops or (self.tree, self.gitdir) for row in os.walk(top)):
            for name in [*files, *dirs, "."]:
                os.utime(Path(folder, name), (then, then), follow_symlinks=False)

    def dirty(self) -> None:
        self.put("work.txt", "mine\n")
        self.age()

    def held(self) -> list[Path]:
        return sorted(self.hold.glob("*-*"))

    def sweep(self) -> str:
        (line,) = TIDY.sweep(self.main)
        return line

    def kept(self, words: str) -> None:
        super().kept(words)
        self.assertEqual(self.held(), [])

    def prune_and_gc(self) -> None:
        git(self.main, "worktree", "prune", "--expire=now")
        git(self.main, "gc", "-q", "--prune=now")

    def moved(self) -> Path:
        self.merge(25)
        self.age()
        self.status = subprocess.check_output(LOOK, cwd=self.tree)
        self.before = snapshot(self.tree, self.gitdir)
        line = self.sweep()
        (spot,) = self.held()
        self.assertRegex(line, f"^moved topic whole to {spot}; ")
        self.assertEqual(snapshot(spot / "tree", self.gitdir), self.before)
        self.assertFalse(self.tree.exists())
        listed = git(self.main, "worktree", "list", "--porcelain")
        self.assertRegex(listed, f"worktree {spot}/tree\nHEAD .*\nbranch refs/heads/agent/claude/topic\nlocked held by")
        return spot

    def put_back(self, spot: Path, place: Path) -> None:
        note = (spot / "how-to-put-it-back.txt").read_text().replace(str(self.tree), str(place))
        steps = [row for row in note.splitlines() if row.startswith(("git ", "mv "))]
        self.assertEqual(len(steps), 3)
        subprocess.run(["sh", "-ec", "\n".join(steps)], cwd="/", check=True)
        self.assertIn(f"HEAD: {git(place, 'rev-parse', 'HEAD')}\n", note)
        self.assertEqual(git(place, "symbolic-ref", "HEAD"), "refs/heads/agent/claude/topic")
        self.assertNotIn("\nlocked", git(self.main, "worktree", "list", "--porcelain"))

    def there_and_back(self) -> None:
        self.put_back(self.moved(), self.tree)
        self.assertEqual(snapshot(self.tree, self.gitdir), self.before)
        self.assertEqual(subprocess.check_output(LOOK, cwd=self.tree), self.status)


class MoveCase(HoldBase):
    def loose_work(self) -> str:
        """A staged version that differs from the file, and a commit that only the HEAD reflog knows; its hash."""
        lost = self.commit("lost")
        git(self.tree, "reset", "-q", "--soft", "HEAD^")
        self.put("a.txt", "staged\n")
        git(self.tree, "add", "a.txt")
        self.put("a.txt", "later\r\nno newline at the end")
        return lost

    def intact(self, place: Path, lost: str) -> None:
        self.assertEqual(git(place, "show", ":a.txt"), "staged")
        self.assertEqual((place / "a.txt").read_bytes(), b"later\r\nno newline at the end")
        self.assertEqual(git(place, "log", "-1", "--format=%s", lost), "lost")

    def test_prune_and_gc_after_the_move_lose_nothing_and_a_tree_put_back_is_not_moved_again(self) -> None:
        lost = self.loose_work()
        spot = self.moved()
        self.prune_and_gc()
        self.put_back(spot, self.tree)
        self.intact(self.tree, lost)
        self.assertRegex(self.sweep(), "^kept topic: changes: .*it changed in the last 24 hours")

    def test_a_sweep_that_stops_between_the_rename_and_the_repair_loses_nothing(self) -> None:
        lost = self.loose_work()
        self.age()
        real = TIDY.worktree_git

        def stop(main: Path, tree: TIDY.Tree, *args: str) -> None:
            if args[0] == "repair":
                raise KeyboardInterrupt
            real(main, tree, *args)

        with unittest.mock.patch.object(TIDY, "worktree_git", stop), self.assertRaises(KeyboardInterrupt):
            self.sweep()
        self.prune_and_gc()
        self.put(".claude/logs/late.log", "a hook wrote at the old path\n")
        self.assertEqual(self.sweep(), f"held worktree {self.tree}: git knows its new place again")
        (spot,) = self.held()
        self.intact(spot / "tree", lost)

    def test_a_new_worktree_may_take_the_old_path_and_another_path_will_do(self) -> None:
        self.put("work.txt", "mine\n")
        spot = self.moved()
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/next", str(self.tree), "origin/main")
        self.put_back(spot, self.tree.with_name("second"))
        self.assertEqual((self.tree.with_name("second") / "work.txt").read_text(), "mine\n")
        self.assertFalse((self.tree / "work.txt").exists())

    def test_a_line_that_a_clean_filter_hides_comes_back(self) -> None:
        git(self.main, "config", "filter.hide.clean", "sed /private/d")
        (self.main / ".git/info/attributes").write_text("*.txt filter=hide\n")
        self.put("a.txt", "one\nprivate\n")
        self.there_and_back()

    def test_a_repository_inside_a_tracked_folder_makes_a_clean_tree_dirty_and_comes_back(self) -> None:
        self.put("sub/x.txt", "outer\n")
        git(self.tree, "add", "sub")
        self.publish("a tracked folder")
        sub = self.tree / "sub"
        git(sub, "init", "-q")
        git(sub, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "inner", "--allow-empty")
        self.assertEqual(git(self.tree, "status", "--porcelain"), "")
        with self.assertRaisesRegex(SHIP.ShipError, "sub holds a repository of its own"):
            self.rm()
        self.there_and_back()

    def test_ignored_files_and_a_draft_come_back(self) -> None:
        self.exclude("*.secret")
        self.put("keep.secret", "s\n")
        self.put("pr-body.md", "draft\n")
        self.put("work.txt", "mine\n")
        self.there_and_back()

    def test_a_submodule_with_its_own_commit_and_staged_work_comes_back(self) -> None:
        sub = self.module()
        self.side_commit(sub)
        (sub / "late.txt").write_text("mine\n")
        git(sub, "add", "late.txt")
        self.there_and_back()

    def test_no_clean_up_job_touches_the_hold_folder_even_when_the_lock_reads_as_dead(self) -> None:
        self.put("work.txt", "mine\n")
        tree = self.moved() / "tree"
        git(self.main, "worktree", "unlock", str(tree))
        git(self.main, "worktree", "lock", "--reason", "claude agent x (pid 999999)", str(tree))
        self.age(24 * 90, self.hold, self.gitdir)
        before, later = snapshot(self.hold, self.gitdir), datetime.now(timezone.utc) + timedelta(days=90)
        pr = {"number": 4, "headRefOid": git(tree, "rev-parse", "HEAD"), "mergedAt": ago(24 * 90)}
        report: list[dict] = []
        with (
            unittest.mock.patch.object(WT, "ROOT", self.main),
            unittest.mock.patch.object(WT, "merged_by_branch", lambda *a, **kw: {"agent/claude/topic": [pr]}),
        ):
            self.assertEqual(WT.worktrees()[0].path, str(self.main))
            self.assertEqual(WT.sweep(report=report), [])
            listed = [t.path for t in WT.worktrees()]  # why: orient and make inflight read this list
        self.assertNotIn(str(tree), listed)
        self.assertEqual(report, [])  # why: owner_notify raises an alarm for a kept tree that is in it
        age_prune.prune(self.main, self.hold.parent, later.timestamp(), False)
        progress_prune.prune(now=later, repo=self.main)
        self.assertTrue(housekeeping.prune_branches(self.main, False)[0])
        self.assertEqual(self.sweep(), "worktree sweep: nothing merged to remove")
        self.assertEqual(snapshot(self.hold, self.gitdir), before)
        self.assertIn("agent/claude/topic", git(self.main, "branch", "--list", "agent/claude/topic"))


class KeepCase(HoldBase):
    def test_the_merge_the_git_activity_and_the_newest_file_must_all_be_a_day_old(self) -> None:
        self.dirty()
        self.merge(23)
        self.kept("changes: .. work.txt")
        self.gh({"merged": [{"number": 4}]})
        self.kept("changes: .. work.txt")
        self.merge(25)
        for top in (self.gitdir, self.tree):
            with self.subTest(top):
                self.age(23, top)
                self.kept("changes: .. work.txt; it changed in the last 24 hours")
                self.age()

    def test_only_a_merged_pr_starts_a_move_and_wt_rm_never_does(self) -> None:
        self.dirty()
        with self.assertRaisesRegex(SHIP.ShipError, "changes: .. work.txt"):
            self.rm()
        self.gh({"open": [{"number": 5}], "merged": [{"number": 4, "mergedAt": ago(25)}]})
        self.kept("open PR #5")

    def test_a_live_session_lock_or_process_keeps_a_dirty_tree(self) -> None:
        self.dirty()
        self.lock(f"claude agent x (pid {os.getpid()})")
        self.kept("locked")
        git(self.main, "worktree", "unlock", str(self.tree))
        with unittest.mock.patch.object(TIDY, "process_in", return_value="process 9 uses it"):
            self.kept("process 9 uses it")

    def test_a_file_git_was_told_not_to_look_at_makes_the_tree_dirty(self) -> None:
        self.merge(2)
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag):
                git(self.tree, "update-index", flag, "a.txt")
                self.put("a.txt", "hidden\n")
                self.assertEqual(git(self.tree, "status", "--porcelain"), "")
                self.kept("a.txt is marked")
                with self.assertRaisesRegex(SHIP.ShipError, "a.txt is marked"):
                    self.rm()
                git(self.tree, "update-index", flag.replace("--", "--no-", 1), "a.txt")

    def test_a_failed_merged_pr_lookup_keeps_an_idle_clean_tree(self) -> None:
        self.age()
        (self.main.parent / "bin/gh").write_text('#!/bin/sh\ncase "$*" in *merged*) exit 1;; esac\necho "[]"\n')
        self.kept("cannot tell if its PR merged")

    def test_a_worktree_path_that_is_a_link_keeps_the_tree(self) -> None:
        real = self.main.parent / "elsewhere"
        self.tree.rename(real)
        self.tree.symlink_to(real)
        self.kept("its path is a symbolic link")

    def test_an_unreadable_folder_keeps_a_dirty_tree(self) -> None:
        self.dirty()
        with unittest.mock.patch.object(os, "scandir", side_effect=PermissionError("shut")):
            self.kept("cannot tell when it last changed .shut")

    def test_another_worktree_inside_the_tree_keeps_it(self) -> None:
        self.exclude("inner/")
        git(self.main, "worktree", "add", "-q", "--detach", str(self.tree / "inner"))
        self.dirty()
        self.kept(f"another worktree is inside it .{self.tree}/inner")

    def test_a_hold_folder_that_is_a_link_or_in_a_checkout_and_a_linked_worktrees_folder_keep_the_tree(self) -> None:
        self.dirty()
        other, trees = self.main.parent / "other", self.tree.parent
        other.mkdir()
        self.hold.parent.mkdir(parents=True)
        self.hold.symlink_to(other)
        self.kept("held-worktrees has a symbolic link in it")
        self.hold.unlink()
        (self.hold.parents[1] / ".git").mkdir()
        self.kept("the hold folder .* is inside the checkout")
        (self.hold.parents[1] / ".git").rmdir()
        trees.rename(other / "trees")
        trees.symlink_to(other / "trees")
        self.kept("worktrees has a symbolic link in it")


class FailedMoveCase(HoldBase):
    def setUp(self) -> None:
        super().setUp()
        self.dirty()

    def after_the_lock(self, act):
        real, ran = TIDY.relock, []

        def relock(main: Path, tree: TIDY.Tree, old: str | None, new: str | None) -> None:
            real(main, tree, old, new)
            if not ran:
                ran.append(act())

        return unittest.mock.patch.object(TIDY, "relock", relock)

    def test_a_rename_that_fails_leaves_the_tree_and_its_lock_as_they_were(self) -> None:
        dead = "claude agent x (pid 999999)"
        self.lock(dead)
        self.age()
        before = snapshot(self.tree, self.gitdir)
        with unittest.mock.patch.object(os, "rename", side_effect=OSError(errno.EXDEV, "Cross-device link")):
            self.kept("could not be moved .*Cross-device")
        self.assertEqual(self.lock_text(), dead)
        self.assertEqual(snapshot(self.tree, self.gitdir), before)
        self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_a_hold_folder_of_that_name_keeps_the_tree(self) -> None:
        now = datetime.now(timezone.utc)
        spots = [self.hold / f"topic-{now + timedelta(seconds=n):%Y%m%d-%H%M%S}" for n in range(300)]
        for spot in spots:
            spot.mkdir(parents=True)
        self.assertRegex(self.sweep(), "^kept topic: .*could not be moved .*File exists")
        self.assertTrue((self.tree / "work.txt").exists())

    def test_the_checks_run_again_once_the_tree_is_locked(self) -> None:
        acts = {
            "changed in the last 24 hours": lambda: git(self.tree, "add", "work.txt"),
            "no longer the worktree that was checked": lambda: git(self.tree, "switch", "-qc", "agent/claude/late"),
            "open PR #5": lambda: self.gh({"open": [{"number": 5}]}),
        }
        for words, act in acts.items():
            with self.subTest(words), self.after_the_lock(act):
                self.kept(words)
                self.assertFalse((self.gitdir / "locked").exists())
                self.age()

    def test_a_lock_that_comes_in_between_keeps_the_tree_and_stays(self) -> None:
        real = TIDY.bad_place
        with unittest.mock.patch.object(TIDY, "bad_place", lambda *a: self.lock("before") or real(*a)):
            self.kept("its lock changed after the check")
        self.assertEqual(self.lock_text(), "before")
        git(self.main, "worktree", "unlock", str(self.tree))
        with self.after_the_lock(lambda: (self.gitdir / "locked").write_text("after\n")):
            self.kept("its lock changed|locked")
        self.assertEqual(self.lock_text(), "after")
        git(self.main, "worktree", "unlock", str(self.tree))
        late = lambda *a: (self.gitdir / "locked").write_text("late\n") and ()  # noqa: E731
        with unittest.mock.patch.object(LOCKS, "save_progress", late):
            self.kept("its lock changed after the check")
        self.assertEqual(self.lock_text(), "late")

    def test_one_sweep_moves_at_a_time_and_takes_over_the_lock_of_a_stopped_one(self) -> None:
        self.lock(f"held by the sweep: was {self.tree}")
        self.hold.mkdir(parents=True)
        with (self.hold / ".lock").open("w") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX)
            self.kept("could not be moved .*unavailable")
        self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_time_that_runs_out_moves_nothing(self) -> None:
        with self.assertRaises(TimeoutError):  # why: a large tree may take longer to walk than the whole budget
            LOCKS.newest(self.tree, self.gitdir, time.monotonic() - 1)
        for name in ("newest", "save_progress"):
            clock, real = [0.0], getattr(LOCKS, name)

            def slow(*args):
                clock[0] = TIDY.BUDGET + 1
                return real(*args)

            with (
                self.subTest(name),
                unittest.mock.patch.object(TIDY.time, "monotonic", lambda: clock[0]),
                unittest.mock.patch.object(LOCKS, name, slow),
            ):
                self.assertEqual(TIDY.sweep(self.main), ["left 1: out of time, the next sweep goes on"])
                self.assertEqual((self.held(), self.tree.exists()), ([], True))

    def test_each_git_call_gets_only_the_time_that_is_left(self) -> None:
        self.gh({"merged": [{"number": 4, "mergedAt": ago(25)}, {"number": 3, "headRefOid": "1" * 40}]})
        real, limits = subprocess.run, {}

        def record(argv, *args, **kw):
            words = [a for a in argv if not a.startswith("--no-opt")]
            limits.setdefault(" ".join(words[1:3]), []).append(kw.get("timeout") or 999)
            return real(argv, *args, **kw)

        with unittest.mock.patch.object(subprocess, "run", record):
            self.assertRegex(TIDY.sweep(self.main, budget=9)[0], "^moved topic whole to ")
        limits = {words: max(found) for words, found in limits.items() if not words.startswith("-C ")}
        late = {words: most for words, most in limits.items() if most > 9}  # why: git -C finds the main checkout first
        self.assertEqual(late, {})
        wanted = {"status --porcelain", "fetch -q", "rev-parse --absolute-git-dir", "worktree lock", "worktree repair"}
        self.assertLessEqual(wanted, limits.keys())


class StoppedCase(HoldBase):
    def test_a_git_operation_keeps_the_tree_in_the_sweep_and_in_wt_rm(self) -> None:
        # why: each of these can stop with no change that git status shows
        names = "CHERRY_PICK_HEAD MERGE_HEAD REVERT_HEAD BISECT_START rebase-merge rebase-apply sequencer index.lock"
        for name in names.split():
            with self.subTest(name):
                (self.gitdir / name).write_text("x\n")
                self.kept(f"git operation is under way or stopped part way in it .{name}")
                self.dirty()
                self.kept(f"git operation is under way or stopped part way in it .{name}")
                with self.assertRaisesRegex(SHIP.ShipError, "stopped part way"):
                    self.rm()
                (self.gitdir / name).unlink()
                (self.tree / "work.txt").unlink()

    def test_an_operation_that_stops_after_the_check_keeps_the_tree(self) -> None:
        with self.after_the_check(lambda: (self.gitdir / "MERGE_HEAD").write_text("x\n")):
            self.kept("stopped part way")


class CronCase(HoldBase):
    def setUp(self) -> None:
        super().setUp()
        env = {"PATH": f"{self.main.parent / 'bin'}:{CRON}"}
        for patch in (
            unittest.mock.patch.dict(os.environ, env),
            unittest.mock.patch.object(TIDY, "process_in", PROCESS_IN),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def fake_lsof(self, script: str) -> None:
        folder = self.main.parent / "sbin"
        folder.mkdir(exist_ok=True)
        (folder / "lsof").write_text(f"#!/bin/sh\n{script}\n")
        (folder / "lsof").chmod(0o755)
        patch = unittest.mock.patch.object(TIDY, "LSOF_PATH", str(folder))
        patch.start()
        self.addCleanup(patch.stop)

    @unittest.skipUnless(LSOF, "this host has no lsof")
    def test_with_crons_path_a_dirty_tree_goes_and_one_a_process_uses_stays(self) -> None:
        if subprocess.run([LSOF, "-t", str(self.out)], capture_output=True).stderr:
            self.skipTest("lsof warns about a file system of this host, which keeps every tree")
        self.dirty()
        busy = subprocess.Popen([sys.executable, "-c", "input()"], cwd=self.tree, stdin=subprocess.PIPE)
        try:
            self.kept(f"process {busy.pid} uses it")
        finally:
            busy.communicate(b"\n")
        self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_an_lsof_that_is_missing_silent_or_ends_badly_keeps_the_tree(self) -> None:
        me = f"echo {os.getpid()}"
        for script in (
            "exit 1",
            "echo 4242; exit 1",
            f"{me}; echo denied >&2; exit 1",
            f"{me}; exit 2",
            f"{me}; kill $$",
        ):
            with self.subTest(script):
                self.fake_lsof(script)
                self.kept("cannot tell if a process uses it")
        shutil.rmtree(self.main.parent / "sbin")
        self.kept("cannot tell if a process uses it")

    def test_an_lsof_that_lists_only_the_sweep_itself_finds_no_process(self) -> None:
        self.fake_lsof(f"echo {os.getpid()}; exit 1")
        self.assertEqual(self.sweep(), "removed topic")

    def test_a_gh_that_cron_cannot_find_is_a_kept_line_and_no_traceback(self) -> None:
        (self.main.parent / "bin/gh").unlink()
        if shutil.which("gh"):
            self.skipTest("gh is on cron's PATH here")
        self.assertTrue(re.match("kept topic: gh ", self.sweep()))


if __name__ == "__main__":
    unittest.main()
