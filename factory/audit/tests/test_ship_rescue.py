# why: a merged worktree left dirty is moved aside whole after 24 hours, and the checks that keep one (factory/ship_tidy.py)

from __future__ import annotations

import contextlib
import errno
import os
import re
import shutil
import subprocess
import time
import unittest
import unittest.mock
from datetime import datetime, timedelta, UTC
from pathlib import Path
from typing import NoReturn

from test_ship_rows import SHIP, TIDY, git
from test_ship_tidy import SubmoduleBase
from test_worktree_sweep_hook import HOOK
import hartlib.root

hartlib.root.use("factory/agent")
import age_prune
import housekeeping
import worktree_list

LOCKS, QUIET = TIDY.ship_locks, TIDY.QUIET
PROCESS_IN = TIDY.process_in  # why: TidyBase replaces it
CRON = "/usr/bin:/bin"
LSOF = shutil.which("lsof", path=f"{CRON}:/usr/sbin")
MOVED = {(1, "locked"), (1, "gitdir")}  # why: what a lock and a move write in the git folder
LOOK = ("git", "--no-optional-locks", "status", "--porcelain", "--ignored")


def ago(hours: float) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours)).isoformat()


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
        # why: the reflog lines of the commits a test makes are then as old as age() makes the files
        dated = unittest.mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": ago(48)})
        dated.start()
        self.addCleanup(dated.stop)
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

    def unsettled(self) -> str:
        return TIDY.unsettled(TIDY.Tree(self.tree, "agent/claude/topic", ""), self.gitdir)

    def refuse(self) -> NoReturn:
        raise PermissionError(errno.EACCES, "no")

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
        self.assertRegex(self.sweep(), "^waiting topic: changes: .*it changed in the last 24 hours")

    def test_a_sweep_that_stops_before_git_has_the_new_place_loses_nothing(self) -> None:
        lost = self.loose_work()
        self.age()
        with unittest.mock.patch.object(os, "replace", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, self.sweep)
        self.prune_and_gc()
        self.put(".claude/logs/late.log", "a hook wrote at the old path\n")
        (spot,) = self.held()
        foreign = self.hold / "a-foreign/tree/.git"  # why: another repository's held tree with the same worktree id
        foreign.parent.mkdir(parents=True)
        foreign.write_text("gitdir: /elsewhere/.git/worktrees/topic\n")
        self.assertEqual(self.sweep(), f"held worktree {self.tree}: git knows its new place again")
        self.assertEqual(foreign.read_text(), "gitdir: /elsewhere/.git/worktrees/topic\n")
        self.assertIn(f"worktree {spot}/tree\n", git(self.main, "worktree", "list", "--porcelain"))
        self.prune_and_gc()
        self.intact(spot / "tree", lost)
        shutil.rmtree(self.tree)
        self.put_back(spot, self.tree)
        self.intact(self.tree, lost)

    def test_no_other_sweep_gets_the_gate_while_git_is_told_the_new_place(self) -> None:
        self.dirty()
        real, told = TIDY.point, []

        def point(*args) -> None:
            with self.assertRaises(LOCKS.GateShut), LOCKS.gate(self.main):
                pass
            told.append(args)
            if len(told) == 1:
                raise OSError("the disk is full")  # why: the tree then waits for the next sweep's mend()
            real(*args)

        with unittest.mock.patch.object(TIDY, "point", point):
            self.assertRegex(self.sweep(), "^moved topic whole to .*the next sweep tells it")
            self.assertEqual(self.sweep(), f"held worktree {self.tree}: git knows its new place again")
        self.assertEqual(told, [(self.gitdir, self.held()[0] / "tree")] * 2)

    def test_a_sweep_that_ends_just_before_another_gets_the_gate_loses_nothing_to_it(self) -> None:
        lost, real = self.loose_work(), LOCKS.gate
        self.lock("claude agent x (pid 999999)")
        self.age()

        @contextlib.contextmanager
        def late(main: Path, dry: bool = False):
            later = unittest.mock.Mock(wraps=datetime)
            later.now = lambda tz: datetime.now(tz) + timedelta(seconds=2)
            with unittest.mock.patch.object(LOCKS, "gate", real), unittest.mock.patch.object(TIDY, "datetime", later):
                self.moved()  # why: the hold folder has the second in its name, and both sweeps would take one
                with real(main):
                    yield

        with unittest.mock.patch.object(LOCKS, "gate", late):
            self.assertRegex(
                self.sweep(), "^kept topic: git rev-parse --absolute-git-dir did not finish: .Errno 2. No such file"
            )
        self.prune_and_gc()
        self.intact(self.held()[0] / "tree", lost)
        self.assertIn("agent/claude/topic", git(self.main, "branch", "--list", "agent/claude/topic"))

    def test_a_new_worktree_may_take_the_old_path_and_another_path_will_do(self) -> None:
        self.put("work.txt", "mine\n")
        spot = self.moved()
        self.assertIn("use another free path in all three", (spot / TIDY.NOTE).read_text())
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/next", str(self.tree), "origin/main")
        self.put_back(spot, self.tree.with_name("second"))
        self.assertEqual((self.tree.with_name("second") / "work.txt").read_text(), "mine\n")
        self.assertFalse((self.tree / "work.txt").exists())

    def test_a_line_that_a_clean_filter_hides_comes_back(self) -> None:
        git(self.main, "config", "filter.hide.clean", "sed /private/d")
        (self.main / ".git/info/attributes").write_text("*.txt filter=hide\n")
        self.put("a.txt", "one\nprivate\n")
        self.there_and_back()

    def test_a_repository_inside_a_tracked_folder_keeps_a_clean_tree_and_goes_along_with_a_dirty_one(self) -> None:
        self.put("sub/x.txt", "outer\n")
        git(self.tree, "add", "sub")
        self.publish("a tracked folder")
        sub = self.tree / "sub"
        git(sub, "init", "-q")
        git(sub, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "inner", "--allow-empty")
        self.assertEqual(git(self.tree, "status", "--porcelain"), "")
        with self.assertRaisesRegex(SHIP.ShipError, "sub holds a repository of its own"):
            self.rm()
        self.merge(25)
        self.age()
        self.kept("changes: sub holds a repository of its own")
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
        before, later = snapshot(self.hold, self.gitdir), datetime.now(UTC) + timedelta(days=90)
        report: list[dict] = []
        self.assertEqual(TIDY.sweep(self.main, report=report), ["worktree sweep: nothing merged to remove"])
        listed = [t.path for t in worktree_list.worktrees(self.main)]  # why: orient and make inflight read this list
        self.assertEqual(listed, [str(self.main)])
        self.assertEqual(report, [])  # why: owner_notify raises an alarm for a kept tree that is in it
        age_prune.prune(self.main, self.hold.parent, later.timestamp(), False)
        ok, said = housekeeping.prune_branches(self.main, False)
        self.assertTrue(ok)
        self.assertRegex(said[-1], "deleted 0, refused 0")  # why: the held tree has its branch checked out
        self.assertEqual(self.sweep(), "worktree sweep: nothing merged to remove")
        self.assertEqual(snapshot(self.hold, self.gitdir), before)
        self.assertIn("agent/claude/topic", git(self.main, "branch", "--list", "agent/claude/topic"))


class LastWalkCase(HoldBase):
    def test_the_walk_before_a_move_ends_before_head_and_the_lock_are_read(self) -> None:
        self.dirty()
        calls: list[str] = []

        def noted(name: str):
            real = getattr(TIDY, name)
            return unittest.mock.patch.object(TIDY, name, lambda *a, **kw: (calls.append(name), real(*a, **kw))[1])

        with noted("unsettled"), noted("head_of"), noted("lock_in"):
            self.assertIn("moved topic whole", TIDY.sweep(self.main)[0])
        last = len(calls) - 1 - calls[::-1].index("unsettled")
        self.assertEqual(calls[last + 1 : last + 3], ["head_of", "lock_in"])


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

    def test_a_rewritten_reflog_and_a_dropped_lock_file_are_no_change_but_a_new_reflog_line_is(self) -> None:
        self.module()
        self.merge(25)
        self.dirty()
        logs = [file for file in self.gitdir.rglob("logs/**/*") if file.is_file()]
        self.assertIn(self.gitdir / "logs/HEAD", logs)
        for log in logs:
            log.write_bytes(log.read_bytes())  # why: what git gc does to every worktree's log
        for folder in (self.gitdir, *(f for f in self.gitdir.rglob("*") if f.is_dir())):
            os.utime(folder)
        log, before = self.gitdir / "logs/HEAD", (self.gitdir / "logs/HEAD").read_bytes()
        newer = f"{'1' * 40} {'2' * 40} t <t@example.com> {int(time.time()) - 60} +0000\treset: moving to HEAD\n"
        log.write_bytes(before + newer.encode())
        self.age(25, self.tree)
        self.kept("changes: .. work.txt; it changed in the last 24 hours")
        log.write_bytes(before)
        self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_an_empty_or_oddly_shaped_or_unreadable_reflog_counts_by_its_file_time(self) -> None:
        self.dirty()
        log, real = self.gitdir / "logs/HEAD", Path.read_bytes
        good = log.read_bytes()
        for name, text in (("empty", b""), ("odd", good + b"x\n"), ("cut", good[:-1]), ("unreadable", good)):
            log.write_bytes(text)
            shut = lambda f, bad=name == "unreadable": self.refuse() if bad and f == log else real(f)  # noqa: E731
            with self.subTest(name), unittest.mock.patch.object(Path, "read_bytes", shut):
                self.assertEqual(self.unsettled(), QUIET)
                self.age(25, self.gitdir)
                self.assertLess(LOCKS.newest(self.tree, self.gitdir, time.monotonic() + 60), time.time() - 24 * 3600)

    def test_the_date_of_a_reflog_line_is_its_own_and_only_gits_own_reflogs_are_read(self) -> None:
        self.module()
        self.merge(25)
        self.dirty()
        now, old, a, b = int(time.time()) - 60, int(time.time()) - 48 * 3600, "1" * 40, "2" * 40
        said = f"{a} {b} t <t@example.com> {now} +0000\treset: > 1000000000 +0000\n"
        for name, text in (
            ("a date in the message", said),
            ("a date in the name", f"{a} {b} t <t@example.com> {old} +0000 <u@example.com> {old} +0000\n"),
            ("a name of 41 digits", f"{a}1 {b} t <t@example.com> {old} +0000\n"),
        ):
            log = self.gitdir / "logs/HEAD"
            before = log.read_bytes()
            log.write_bytes(before + text.encode())
            with self.subTest(name):
                self.assertEqual(self.unsettled(), QUIET)
            log.write_bytes(before)
            self.age()
        (sub,) = {f.parents[1] for f in self.gitdir.glob("modules/**/logs/HEAD")}
        for file in (self.gitdir / "logs/HEAD.bak", self.gitdir / "logs/more/HEAD", sub / "logs/HEAD.bak"):
            file.parent.mkdir(exist_ok=True)
            file.write_bytes((self.gitdir / "logs/HEAD").read_bytes())
            with self.subTest(file):
                self.assertEqual(self.unsettled(), QUIET)
            file.unlink()
        for index in (self.gitdir / "index", sub / "index"):
            os.utime(index)
            with self.subTest(index):
                self.assertEqual(self.unsettled(), QUIET)
            self.age()
        self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_a_file_deleted_in_the_tree_is_a_change(self) -> None:
        self.put("notes/gone.txt", "mine\n")
        self.dirty()
        (self.tree / "notes/gone.txt").unlink()
        self.kept("it changed in the last 24 hours")

    def test_only_a_merged_pr_starts_a_move_and_wt_rm_never_does(self) -> None:
        self.dirty()
        with self.assertRaisesRegex(SHIP.ShipError, "changes: .. work.txt"):
            self.rm()
        self.gh({"open": [{"number": 5}], "merged": [{"number": 4, "mergedAt": ago(25)}]})
        self.kept_at_first_look("open PR #5")

    def kept_at_first_look(self, words: str) -> None:
        with unittest.mock.patch.object(TIDY, "hold", side_effect=AssertionError("the first look let it go")):
            self.kept(words)

    def test_a_live_session_lock_or_process_keeps_a_dirty_tree(self) -> None:
        self.dirty()
        self.lock(f"claude agent x (pid {os.getpid()})")
        self.kept_at_first_look("locked")
        git(self.main, "worktree", "unlock", str(self.tree))
        with unittest.mock.patch.object(TIDY, "process_in", return_value="process 9 uses it"):
            self.kept_at_first_look("process 9 uses it")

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

    def test_a_linked_checkout_of_another_repository_inside_the_tree_keeps_it(self) -> None:
        self.exclude("inner/")
        other = self.main.parent / "other"
        git(self.main, "clone", "-q", str(self.main.parent / "origin.git"), str(other))
        git(other, "worktree", "add", "-q", "--detach", str(self.tree / "inner"))
        self.dirty()
        self.kept("inner is a checkout of another repository")

    def test_a_gate_that_is_a_link_keeps_the_tree_and_the_file_it_names(self) -> None:
        self.dirty()
        (self.main / ".git/worktree-sweep.lock").symlink_to(self.tree / "work.txt")
        self.kept("the sweep's gate cannot be opened")
        self.assertEqual((self.tree / "work.txt").read_text(), "mine\n")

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
        (self.tree / "work.txt").unlink()  # why: a clean tree is removed, not moved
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
        now = datetime.now(UTC)
        spots = [self.hold / f"topic-{now + timedelta(seconds=n):%Y%m%d-%H%M%S}" for n in range(300)]
        for spot in spots:
            spot.mkdir(parents=True)
        self.assertRegex(self.sweep(), "^kept topic: .*could not be moved .*File exists")
        self.assertTrue((self.tree / "work.txt").exists())

    def test_the_checks_run_again_once_the_tree_is_locked(self) -> None:
        other = "no longer the worktree that was checked"
        near = f"gitdir: {os.path.relpath(self.gitdir, self.tree)}\n"  # why: git follows it, but it breaks in a move
        acts = (
            ("changed in the last 24 hours", lambda: git(self.tree, "add", "work.txt")),
            (other, lambda: git(self.tree, "switch", "-qc", "agent/claude/late")),
            ("open PR #5", lambda: self.gh({"open": [{"number": 5}]})),
            (other, self.commit),
            (other, lambda: (self.tree / ".git").write_text(near)),
        )
        for n, (words, act) in enumerate(acts):
            self.merge(25)
            self.put("work.txt", f"{n}\n")
            self.age()
            with self.subTest(n), self.after_the_lock(act):
                self.kept(words)
                self.assertFalse((self.gitdir / "locked").exists())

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
        with LOCKS.gate(self.main):
            self.kept("could not be moved .*another sweep runs")
        self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_the_session_start_hook_shows_a_moved_and_a_partly_removed_tree(self) -> None:
        script = self.main / "factory/ship.py"
        script.parent.mkdir()
        script.write_text("print('moved topic whole to /x; a note\\npartly removed late: /y is no worktree')\n")
        swept = HOOK.sweep_lines(str(self.main), str(self.main))
        (line,) = HOOK.report(swept, self.main.parent / "sweep.log")
        self.assertIn("removed 0, kept 0; moved: topic; partly removed: late; details: ", line)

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
        wanted = {"status --porcelain", "fetch -q", "rev-parse --absolute-git-dir", "worktree lock"}
        self.assertLessEqual(wanted, limits.keys())


class StoppedCase(HoldBase):
    def test_a_git_operation_keeps_the_tree_in_the_sweep_and_in_wt_rm(self) -> None:
        # why: each of these can stop with no change that git status shows
        names = "CHERRY_PICK_HEAD REVERT_HEAD BISECT_START rebase-merge rebase-apply sequencer index.lock MERGE_HEAD"
        words = "a git operation is under way or stopped part way in it"
        for name in names.split():
            with self.subTest(name):
                self.assertEqual(TIDY.stopped_in(self.gitdir), "")
                (self.gitdir / name).write_text("x\n")
                self.assertEqual(TIDY.stopped_in(self.gitdir), f"{words} ({name})")
            if name != "MERGE_HEAD":
                (self.gitdir / name).unlink()
        self.kept(f"{words} .MERGE_HEAD")
        self.dirty()
        self.kept(f"{words} .MERGE_HEAD")
        with self.assertRaisesRegex(SHIP.ShipError, "stopped part way"):
            self.rm()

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
                self.assertRegex(TIDY.process_in(self.tree), "^cannot tell if a process uses it")
        shutil.rmtree(self.main.parent / "sbin")
        self.kept("cannot tell if a process uses it")

    def test_an_lsof_that_lists_only_the_sweep_itself_finds_no_process(self) -> None:
        self.fake_lsof(f"echo {os.getpid()}; exit 1")
        self.assertEqual(self.sweep(), "removed topic")

    def test_only_gits_own_file_watcher_does_not_count_as_a_process(self) -> None:
        self.fake_lsof(f"echo {os.getpid()}; echo 4242")
        ps, end = self.main.parent / "bin/ps", "fsmonitor--daemon run"
        for command, code, watcher in (
            (f"/usr/bin/git -C /x {end}", 0, True),
            (f'/bin/sh -c "$@" & wait sh /usr/bin/git -c a=b {end}', 0, False),
            (f"grep {end}", 0, False),
            ("grep fsmonitor--daemon", 0, False),
            (f"/usr/bin/git {end} --more", 0, False),
            ("/usr/bin/git fsmonitor--daemon start", 0, False),
            (f"/usr/bin/git x{end}", 0, False),
            (f"/usr/bin/python3 /x/git {end}", 0, False),
            (f"/usr/bin/git -C /x {end}", 1, False),
            ("", 0, False),
        ):
            ps.write_text(f"#!/bin/sh\ncat <<'END'\n{command}\nEND\nexit {code}\n")
            ps.chmod(0o755)
            with self.subTest(command, code=code):
                self.assertEqual(TIDY.process_in(self.tree), "" if watcher else "process 4242 uses it")

    def test_a_gh_that_cron_cannot_find_is_a_kept_line_and_no_traceback(self) -> None:
        (self.main.parent / "bin/gh").unlink()
        if shutil.which("gh"):
            self.skipTest("gh is on cron's PATH here")
        self.assertTrue(re.match("waiting topic: gh ", self.sweep()))


if __name__ == "__main__":
    unittest.main()
