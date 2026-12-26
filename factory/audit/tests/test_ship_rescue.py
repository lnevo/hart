# why: a merged worktree left dirty is moved aside whole after 24 hours, and the checks that keep one (factory/ship_tidy.py)

from __future__ import annotations

import errno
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
    return found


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

    def put(self, rel: str, text: str | bytes) -> Path:
        file = self.tree / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode() if isinstance(text, str) else text)
        return file

    def age(self, hours: float = 25, *tops: Path) -> None:
        then = time.time() - hours * 3600
        for folder, dirs, files in (row for top in tops or (self.tree, self.gitdir) for row in os.walk(top)):
            for name in [*files, *dirs, "."]:
                os.utime(Path(folder, name), (then, then), follow_symlinks=False)

    def dirty(self) -> None:
        self.put("work.txt", "mine\n")
        self.age()

    def refs(self) -> list[str]:
        return git(self.main, "for-each-ref", "--format=%(refname)", "refs/rescue/").split()

    def held(self) -> list[Path]:
        return sorted(self.hold.glob("*"))

    def sweep(self) -> str:
        (line,) = TIDY.sweep(self.main)
        return line

    def kept(self, words: str) -> None:
        super().kept(words)
        self.assertTrue(self.gitdir.exists())
        self.assertEqual(self.held(), [])

    def kept_unsaved(self, words: str) -> None:
        self.kept(words)
        self.assertEqual(self.refs(), [])

    def move_and_put_back(self) -> None:
        """The sweep moves the worktree with every byte of it, and the note's own commands give it back working."""
        self.merge(25)
        self.age()
        look = ("git", "--no-optional-locks", "status", "--porcelain", "--ignored")
        status = subprocess.check_output(look, cwd=self.tree)
        before = snapshot(self.tree, self.gitdir)
        line = self.sweep()
        (spot,) = self.held()
        self.assertRegex(line, f"^moved topic whole to {spot}; ")
        self.assertEqual(os.listdir(self.main / ".claude/worktrees"), [])
        self.assertFalse(self.gitdir.exists())
        self.assertEqual(snapshot(spot / "tree", spot / "gitdir"), before)
        self.assertEqual(git(self.main, "branch", "--list", "agent/claude/topic"), "")
        git(self.main, "worktree", "prune", "--expire=now")
        git(self.main, "reflog", "expire", "--expire=now", "--all")
        git(self.main, "gc", "-q", "--prune=now")
        note = (spot / "how-to-put-it-back.txt").read_text()
        self.assertIn("Branch: agent/claude/topic\n", note)
        self.assertIn(f"Old path: {self.tree}\n", note)
        steps = [row for row in note.splitlines() if row.startswith(("git ", "mkdir ", "mv "))]
        subprocess.run(["sh", "-ec", "\n".join(steps)], cwd="/", check=True)
        self.assertEqual(snapshot(self.tree, self.gitdir), before)
        self.assertEqual(subprocess.check_output(look, cwd=self.tree), status)
        self.assertIn(f"HEAD: {git(self.tree, 'rev-parse', 'HEAD')}\n", note)
        git(self.tree, "diff", "--cached")
        git(self.tree, "fsck", "--connectivity-only")


class MoveCase(HoldBase):
    def test_staged_and_later_unstaged_work_that_differ_and_an_unpushed_commit_come_back(self) -> None:
        head = self.commit()
        self.put("a.txt", "staged\n")
        self.put("run.sh", "#!/bin/sh\n").chmod(0o755)
        git(self.tree, "add", "a.txt", "run.sh")
        self.put("a.txt", "later\r\nno newline at the end")
        (self.tree / "link").symlink_to("a.txt")
        (self.tree / "empty").mkdir()
        self.move_and_put_back()
        self.assertEqual(git(self.tree, "show", ":a.txt"), "staged")
        self.assertEqual(git(self.main, "show", f"{self.refs()[0]}:a.txt"), "staged")
        self.assertEqual(git(self.main, "rev-parse", f"{self.refs()[0]}^"), head)

    def test_a_line_that_a_clean_filter_hides_comes_back(self) -> None:
        git(self.main, "config", "filter.hide.clean", "sed /private/d")
        (self.main / ".git/info/attributes").write_text("*.txt filter=hide\n")
        self.put("a.txt", "one\nprivate\n")
        self.move_and_put_back()
        self.assertEqual((self.tree / "a.txt").read_text(), "one\nprivate\n")

    def test_a_repository_inside_a_tracked_folder_comes_back(self) -> None:
        self.put("sub/x.txt", "outer\n")
        git(self.tree, "add", "sub")
        self.publish("a tracked folder")
        sub = self.tree / "sub"
        git(sub, "init", "-q")
        self.put("sub/x.txt", "inner\n")
        git(sub, "add", "x.txt")
        git(sub, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "inner")
        self.put("sub/x.txt", "outer\n")
        self.put("work.txt", "mine\n")
        self.move_and_put_back()
        self.assertEqual(git(sub, "show", "HEAD:x.txt"), "inner")

    def test_ignored_files_a_large_file_and_a_draft_come_back(self) -> None:
        self.exclude("*.secret")
        self.put("keep.secret", "s\n")
        self.put("big.bin", b"x" * (6 * 1024 * 1024))
        self.put("pr-body.md", "draft\n")
        self.move_and_put_back()
        self.assertEqual((self.tree / "keep.secret").read_text(), "s\n")

    def test_a_submodule_with_its_own_commit_comes_back(self) -> None:
        sub = self.module()
        new = self.side_commit(sub)
        (sub / "late.txt").write_text("mine\n")
        self.move_and_put_back()
        self.assertEqual(git(sub, "rev-parse", "side"), new)
        self.assertEqual((sub / "late.txt").read_text(), "mine\n")

    def test_no_clean_up_job_enters_the_hold_folder(self) -> None:
        self.dirty()
        self.assertRegex(self.sweep(), "^moved topic whole to ")
        self.age(24 * 90, self.hold)
        before, later = snapshot(self.hold), datetime.now(timezone.utc) + timedelta(days=90)
        ok, lines = age_prune.prune(self.main, self.hold.parent, later.timestamp(), False)
        self.assertTrue(lines)
        progress_prune.prune(now=later, repo=self.main)
        self.assertTrue(housekeeping.prune_branches(self.main, False)[0])
        with unittest.mock.patch.object(WT, "ROOT", self.main):
            self.assertEqual([tree.path for tree in WT.worktrees()], [str(self.main)])
            WT.sweep()
        self.sweep()
        self.assertEqual(snapshot(self.hold), before)


class KeepCase(HoldBase):
    def test_the_merge_the_git_activity_and_the_newest_file_must_all_be_a_day_old(self) -> None:
        self.dirty()
        self.merge(23)
        self.kept_unsaved("changes: .. work.txt")
        self.gh({"merged": [{"number": 4}]})
        self.kept_unsaved("changes: .. work.txt")
        self.merge(25)
        for top in (self.gitdir, self.tree):
            with self.subTest(top.name):
                self.age(23, top)
                self.kept_unsaved("changes: .. work.txt; it changed in the last 24 hours")
                self.age()
        self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_only_a_merged_pr_starts_a_move_and_wt_rm_never_does(self) -> None:
        self.dirty()
        with self.assertRaisesRegex(SHIP.ShipError, "changes: .. work.txt"):
            self.rm()
        self.gh({})
        self.kept_unsaved("changes: .. work.txt")
        self.gh({"open": [{"number": 5}], "merged": [{"number": 4, "mergedAt": ago(25)}]})
        self.kept_unsaved("open PR #5")

    def test_a_live_session_lock_or_process_keeps_a_dirty_tree(self) -> None:
        self.dirty()
        self.lock(f"claude agent x (pid {os.getpid()})")
        self.kept_unsaved("locked")
        git(self.main, "worktree", "unlock", str(self.tree))
        with unittest.mock.patch.object(TIDY, "process_in", return_value="process 9 uses it"):
            self.kept_unsaved("process 9 uses it")

    def test_a_file_git_was_told_not_to_look_at_makes_the_tree_dirty(self) -> None:
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag):
                git(self.tree, "update-index", flag, "a.txt")
                self.put("a.txt", "hidden\n")
                self.assertEqual(git(self.tree, "status", "--porcelain"), "")
                self.merge(2)
                self.kept_unsaved("a.txt is marked")
                with self.assertRaisesRegex(SHIP.ShipError, "a.txt is marked"):
                    self.rm()
                git(self.tree, "update-index", flag.replace("--", "--no-", 1), "a.txt")
        git(self.tree, "update-index", "--skip-worktree", "a.txt")
        self.move_and_put_back()

    def test_a_failed_merged_pr_lookup_keeps_an_idle_clean_tree(self) -> None:
        self.age()
        (self.main.parent / "bin/gh").write_text('#!/bin/sh\ncase "$*" in *merged*) exit 1;; esac\necho "[]"\n')
        self.kept_unsaved("cannot tell if its PR merged")

    def test_a_worktree_path_that_is_a_link_keeps_the_tree(self) -> None:
        real = self.main.parent / "elsewhere"
        self.tree.rename(real)
        self.tree.symlink_to(real)
        for work in ("", "work.txt"):
            with self.subTest(work):
                if work:
                    (real / work).write_text("mine\n")
                self.age(25, real, self.gitdir)
                self.kept_unsaved("its path is a symbolic link")
        with self.assertRaisesRegex(SHIP.ShipError, "symbolic link|not a worktree"):
            self.rm()
        self.assertTrue((real / "work.txt").exists())

    def test_an_unreadable_folder_keeps_a_dirty_tree(self) -> None:
        self.exclude("shut/")
        shut = self.put("shut/x.txt", "x\n").parent
        self.dirty()
        shut.chmod(0)
        self.addCleanup(lambda: shut.exists() and shut.chmod(0o755))
        self.kept_unsaved("cannot tell when it last changed|could not open directory")


class FailedMoveCase(HoldBase):
    def setUp(self) -> None:
        super().setUp()
        self.dirty()
        self.before = snapshot(self.tree, self.gitdir)

    def unchanged(self) -> None:
        self.assertEqual(snapshot(self.tree, self.gitdir), self.before)
        self.assertIn(str(self.tree), git(self.main, "worktree", "list"))
        self.assertEqual(git(self.tree, "symbolic-ref", "--short", "HEAD"), "agent/claude/topic")

    def rename_fails(self, *names: str):
        real = os.rename

        def rename(old: Path, new: Path) -> None:
            if new.name in names:
                raise OSError(errno.EXDEV, "Cross-device link")
            real(old, new)

        return unittest.mock.patch.object(os, "rename", rename)

    def test_a_rename_that_fails_leaves_the_tree_and_its_git_folder_in_place(self) -> None:
        for name in ("gitdir", "tree"):
            with self.subTest(name), self.rename_fails(name):
                self.kept("could not be moved .*Cross-device")
                self.unchanged()
        self.assertRegex(self.sweep(), "^moved topic whole to ")
        self.assertEqual(len(self.refs()), 1)

    def test_a_git_folder_that_cannot_go_back_is_named_with_its_note(self) -> None:
        with self.rename_fails("tree", self.gitdir.name):
            line = self.sweep()
        (spot,) = self.held()
        self.assertRegex(line, f"^partly removed topic: see {spot}/how-to-put-it-back.txt .*not put back")
        (spot / "gitdir").rename(self.gitdir)
        self.unchanged()

    def test_a_hold_folder_that_exists_keeps_the_tree(self) -> None:
        now = datetime.now(timezone.utc)
        spots = [self.hold / f"topic-{now + timedelta(seconds=n):%Y%m%d-%H%M%S}" for n in range(300)]
        for spot in spots:
            spot.mkdir(parents=True)
        self.assertRegex(self.sweep(), "^kept topic: .*no hold folder")
        self.assertFalse(any(os.listdir(spot) for spot in spots))
        self.unchanged()

    def test_staged_work_that_cannot_be_saved_keeps_the_tree(self) -> None:
        git(self.main, "update-ref", "refs/rescue/agent", "main")
        self.kept("could not be saved")
        self.unchanged()

    def test_a_lock_or_a_staged_file_after_the_check_keeps_the_tree(self) -> None:
        with self.after_the_check(lambda: self.lock("someone")):
            self.kept("its lock changed after the check")
        git(self.main, "worktree", "unlock", str(self.tree))
        self.age()
        with self.after_the_check(lambda: git(self.tree, "add", "work.txt")):
            self.kept("its git files changed after the check")

    def test_time_that_runs_out_moves_nothing(self) -> None:
        for name in ("newest", "staged_commit"):
            clock, real = [0.0], getattr(LOCKS, name)

            def slow(*args):
                clock[0] = TIDY.BUDGET + 1
                return real(*args)

            with (
                self.subTest(name),
                unittest.mock.patch.object(TIDY.time, "monotonic", lambda: clock[0]),
                unittest.mock.patch.object(LOCKS, name, slow),
            ):
                self.assertRegex(TIDY.sweep(self.main)[0], "^kept topic: .*(timed out|out of time)")
                self.assertEqual(self.held(), [])
            self.unchanged()


class StoppedCase(HoldBase):
    def test_a_git_operation_keeps_the_tree_in_the_sweep_and_in_wt_rm(self) -> None:
        # why: each of these can stop with no change that git status shows
        names = "CHERRY_PICK_HEAD MERGE_HEAD REVERT_HEAD BISECT_START rebase-merge rebase-apply sequencer index.lock"
        for name in names.split():
            with self.subTest(name):
                (self.gitdir / name).write_text("x\n")
                self.kept_unsaved(f"git operation is under way or stopped part way in it .{name}")
                with self.assertRaisesRegex(SHIP.ShipError, "stopped part way"):
                    self.rm()
                (self.gitdir / name).unlink()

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
            self.kept_unsaved(f"process {busy.pid} uses it")
        finally:
            busy.communicate(b"\n")
        self.assertRegex(self.sweep(), "^moved topic whole to ")

    def test_a_silent_or_missing_lsof_keeps_the_tree(self) -> None:
        for script in ("exit 1", "exit 0", "echo 4242; exit 1", f"echo {os.getpid()}; echo denied >&2; exit 1"):
            with self.subTest(script):
                self.fake_lsof(script)
                self.kept_unsaved("cannot tell if a process uses it")
        shutil.rmtree(self.main.parent / "sbin")
        self.kept_unsaved("cannot tell if a process uses it")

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
