# why: a merged worktree left dirty is saved and removed after 24 hours, and the checks that keep one (factory/ship_tidy.py)

from __future__ import annotations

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

from test_ship_rows import SHIP, TIDY, TidyBase, git
from test_ship_tidy import SubmoduleBase

LOCKS = TIDY.ship_locks
PROCESS_IN = TIDY.process_in  # why: TidyBase replaces it
CRON = "/usr/bin:/bin"
LSOF = shutil.which("lsof", path=f"{CRON}:/usr/sbin")


def ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


class RescueBase(TidyBase):
    def setUp(self) -> None:
        super().setUp()
        self.archive = self.main / ".claude/progress/archive"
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

    def age(self, hours: float = 2) -> None:
        then = time.time() - hours * 3600
        for folder, dirs, files in os.walk(self.tree):
            for name in [*files, *dirs, "."]:
                os.utime(Path(folder, name), (then, then), follow_symlinks=False)

    def dirty(self) -> None:
        self.put("work.txt", "mine\n")
        self.age()

    def refs(self) -> list[str]:
        return git(self.main, "for-each-ref", "--format=%(refname)", "refs/rescue/").split()

    def patches(self) -> list[Path]:
        return sorted(self.archive.glob("*")) if self.archive.is_dir() else []

    def sweep(self) -> str:
        (line,) = TIDY.sweep(self.main)
        return line

    def kept(self, words: str) -> None:
        self.assertRegex(self.sweep(), f"^kept topic: .*{words}")
        self.assertTrue((self.tree / ".git").exists())

    def kept_unsaved(self, words: str) -> None:
        self.kept(words)
        self.assertEqual((self.refs(), self.patches()), ([], []))


class SaveCase(RescueBase):
    def test_a_tree_merged_a_day_ago_is_saved_as_a_ref_and_a_patch_and_then_removed(self) -> None:
        self.put("a.txt", "two\r\nno newline at the end")
        self.put("new dir/file one.txt", "new  \n")
        self.put("raw.bin", bytes(range(256)) * 9)
        self.put("run.sh", "#!/bin/sh\n").chmod(0o755)
        (self.tree / "link").symlink_to("a.txt")
        self.put("pr-body.md", "draft\n")
        self.age()
        line = self.sweep()
        self.assertFalse(self.tree.exists())
        (ref,), (patch,) = self.refs(), self.patches()
        self.assertRegex(line, "^removed topic; ")
        self.assertIn(f"changes saved as {ref} and {patch}", line)
        fresh = self.main.parent / "fresh"
        git(self.main, "worktree", "add", "-q", "--detach", str(fresh), "origin/main")
        git(fresh, "apply", "--whitespace=nowarn", str(patch))
        self.assertEqual((fresh / "a.txt").read_bytes(), b"two\r\nno newline at the end")
        self.assertEqual((fresh / "new dir/file one.txt").read_text(), "new  \n")
        self.assertEqual((fresh / "raw.bin").read_bytes(), bytes(range(256)) * 9)
        self.assertTrue(os.access(fresh / "run.sh", os.X_OK))
        self.assertEqual(os.readlink(fresh / "link"), "a.txt")
        self.assertEqual((fresh / "pr-body.md").read_text(), "draft\n")
        git(fresh, "add", "-A")
        self.assertEqual(git(fresh, "write-tree"), git(self.main, "rev-parse", f"{ref}^{{tree}}"))

    def test_a_staged_version_and_a_force_added_ignored_file_are_saved_too(self) -> None:
        self.exclude("*.out")
        self.put("a.txt", "staged\n")
        self.put("forced.out", "forced\n")
        git(self.tree, "add", "-f", "a.txt", "forced.out")
        self.put("a.txt", "later\n")
        self.age()
        self.assertRegex(self.sweep(), "^removed topic; ")
        (ref,), patches = self.refs(), self.patches()
        self.assertEqual(git(self.main, "show", f"{ref}:a.txt"), "later")
        self.assertEqual(git(self.main, "show", f"{ref}:forced.out"), "forced")
        self.assertEqual(git(self.main, "show", f"{ref}^2:a.txt"), "staged")
        self.assertEqual(len(patches), 2)
        self.assertIn("+staged", "".join(p.read_text() for p in patches if "-staged" in p.name))

    def test_work_that_is_only_staged_is_saved(self) -> None:
        self.put("a.txt", "staged\n")
        git(self.tree, "add", "a.txt")
        self.put("a.txt", "one\n")
        self.age()
        self.assertRegex(self.sweep(), "^removed topic; ")
        self.assertEqual(git(self.main, "show", f"{self.refs()[0]}^2:a.txt"), "staged")
        self.assertIn("+staged", self.patches()[0].read_text())

    def test_unpushed_commits_are_saved_with_the_changes(self) -> None:
        head = self.commit()
        self.merge(25)
        self.dirty()
        self.assertRegex(self.sweep(), "^removed topic; ")
        self.assertIn(head, [git(self.main, "rev-parse", ref) for ref in self.refs()])

    def test_a_tree_waits_for_a_day_after_the_merge_and_an_hour_after_the_last_change(self) -> None:
        self.dirty()
        self.merge(23)
        self.kept_unsaved("changes: .. work.txt")
        self.gh({"merged": [{"number": 4}]})
        self.kept_unsaved("changes: .. work.txt")
        self.merge(25)
        os.utime(self.tree / "work.txt")
        self.kept_unsaved("changed in the last hour")
        self.age()
        self.assertRegex(self.sweep(), "^removed topic; ")

    def test_only_a_merged_pr_starts_a_save_and_wt_rm_never_does(self) -> None:
        self.dirty()
        with self.assertRaisesRegex(SHIP.ShipError, "changes: .. work.txt"):
            self.rm()
        self.gh({})
        gitdir = Path(git(self.tree, "rev-parse", "--absolute-git-dir"))
        for name in ("HEAD", "index"):
            os.utime(gitdir / name, (time.time() - 90 * 3600,) * 2)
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


class CannotHoldCase(RescueBase):
    def test_a_gitignored_file_keeps_the_tree(self) -> None:
        self.exclude("*.secret")
        self.put("keep.secret", "s")
        self.dirty()
        self.kept_unsaved("gitignored files that removal would delete: keep.secret")

    def test_a_file_over_the_cap_keeps_the_tree_staged_or_not(self) -> None:
        self.put("big.bin", b"x" * (LOCKS.SAVE_CAP + 1))
        self.dirty()
        self.kept_unsaved("big.bin is over 5 MB")
        git(self.tree, "add", "big.bin")
        self.kept_unsaved("big.bin is over 5 MB")
        (self.tree / "big.bin").unlink()
        self.age()
        self.kept_unsaved("big.bin is over 5 MB")

    def test_a_repository_inside_the_tree_keeps_it(self) -> None:
        self.dirty()
        git(self.main, "clone", "-q", str(self.main), str(self.tree / "deep/own"))
        self.age()
        self.kept_unsaved("deep/.* holds a repository")
        shutil.rmtree(self.tree / "deep")
        self.put("odd/.git/notes.txt", "mine\n")
        self.put("odd/x.txt", "x\n")
        self.age()
        self.kept_unsaved("odd/.* holds a repository")

    def test_a_file_git_was_told_not_to_look_at_keeps_the_tree(self) -> None:
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag):
                git(self.tree, "update-index", flag, "a.txt")
                self.dirty()
                self.kept_unsaved("a.txt is marked")
                git(self.tree, "update-index", flag.replace("--", "--no-", 1), "a.txt")

    def test_a_file_a_filter_changes_keeps_the_tree(self) -> None:
        self.put(".gitattributes", "*.crlf text eol=crlf\n")
        self.put("x.crlf", "one\r\n")
        self.age()
        self.kept_unsaved("x.crlf")

    def test_an_unmerged_path_keeps_the_tree(self) -> None:
        self.put("a.txt", "stashed\n")
        saved = git(self.tree, "stash", "create")
        self.put("a.txt", "other\n")
        git(self.tree, "commit", "-qam", "other")
        subprocess.run(["git", "stash", "apply", saved], cwd=self.tree, capture_output=True)
        self.merge(25)
        self.age()
        self.kept_unsaved("a.txt is unmerged")


class SubmoduleRescueCase(SubmoduleBase):
    def test_a_submodule_with_work_of_its_own_keeps_a_dirty_tree(self) -> None:
        sub = self.module()
        self.gh({"merged": [{"number": 4, "mergedAt": ago(25)}]})
        (sub / "late.txt").write_text("mine\n")
        for file in (self.tree, sub, sub / "late.txt"):
            os.utime(file, (time.time() - 7200,) * 2)
        self.kept("external/other has changes")
        self.assertEqual((sub / "late.txt").read_text(), "mine\n")


class FailedSaveCase(RescueBase):
    def setUp(self) -> None:
        super().setUp()
        self.dirty()

    def unchanged(self) -> None:
        self.assertEqual((self.tree / "work.txt").read_text(), "mine\n")

    def test_a_ref_that_cannot_be_written_keeps_the_tree(self) -> None:
        git(self.main, "update-ref", "refs/rescue/agent", "main")
        self.kept("could not be saved")
        self.unchanged()

    def test_an_archive_that_cannot_be_written_keeps_the_tree(self) -> None:
        self.archive.parent.mkdir(parents=True)
        self.archive.write_text("a file\n")
        self.kept("could not be saved")
        self.unchanged()

    def test_a_patch_that_does_not_hold_the_work_keeps_the_tree_and_is_not_overwritten(self) -> None:
        late = self.after_the_check(lambda: self.lock("someone"))
        with late:
            self.kept("its lock changed")
        git(self.main, "worktree", "unlock", str(self.tree))
        (patch,) = self.patches()
        patch.write_text("an earlier rescue\n")
        self.kept("could not be saved")
        self.assertEqual(patch.read_text(), "an earlier rescue\n")
        self.unchanged()

    def test_a_ref_that_holds_something_else_keeps_the_tree_and_is_not_moved(self) -> None:
        with self.after_the_check(lambda: self.lock("someone")):
            self.kept("its lock changed")
        git(self.main, "worktree", "unlock", str(self.tree))
        (ref,), other = self.refs(), git(self.main, "rev-parse", "main")
        git(self.main, "update-ref", ref, other)
        self.kept("could not be saved")
        self.assertEqual(git(self.main, "rev-parse", ref), other)
        self.unchanged()

    def test_a_refused_removal_says_where_the_work_is_and_is_not_saved_twice(self) -> None:
        for _ in range(2):
            with self.after_the_check(lambda: self.lock("someone")):
                self.kept("its lock changed after the check; changes saved as refs/rescue/")
            git(self.main, "worktree", "unlock", str(self.tree))
        self.assertEqual((len(self.refs()), len(self.patches())), (1, 1))
        self.assertRegex(self.sweep(), "^removed topic; ")

    def test_a_change_after_the_save_keeps_the_tree(self) -> None:
        for name in ("work.txt", "later.txt"):
            with self.subTest(name), self.after_the_check(lambda: self.put(name, "later\n")):
                self.kept("changed after")
                self.assertEqual((self.tree / name).read_text(), "later\n")
                self.age()

    def test_a_save_that_runs_out_of_time_removes_nothing(self) -> None:
        clock, real = [0.0], LOCKS.save_work

        def slow(*args):
            clock[0] = TIDY.BUDGET + 1
            return real(*args)

        with (
            unittest.mock.patch.object(TIDY.time, "monotonic", lambda: clock[0]),
            unittest.mock.patch.object(LOCKS, "save_work", slow),
        ):
            self.assertRegex(TIDY.sweep(self.main)[0], "timed out|out of time")
        self.unchanged()


class StoppedCase(RescueBase):
    def test_a_stopped_git_operation_keeps_the_tree_in_the_sweep_and_in_wt_rm(self) -> None:
        # why: each of these can stop with no change that git status shows
        gitdir = Path(git(self.tree, "rev-parse", "--absolute-git-dir"))
        names = "CHERRY_PICK_HEAD MERGE_HEAD REVERT_HEAD BISECT_START rebase-merge rebase-apply sequencer".split()
        for name in names:
            with self.subTest(name):
                (gitdir / name).mkdir() if name.islower() else (gitdir / name).write_text("x\n")
                self.kept_unsaved(f"git operation is stopped part way in it .{name}")
                with self.assertRaisesRegex(SHIP.ShipError, "stopped part way"):
                    self.rm()
                (gitdir / name).rmdir() if name.islower() else (gitdir / name).unlink()

    def test_a_real_empty_cherry_pick_keeps_the_tree(self) -> None:
        same = git(self.main, "commit-tree", "-p", "HEAD", "-m", "same", "HEAD^{tree}")
        subprocess.run(["git", "cherry-pick", same], cwd=self.tree, capture_output=True)
        self.assertEqual(git(self.tree, "status", "--porcelain"), "")
        self.kept_unsaved("CHERRY_PICK_HEAD")

    def test_an_operation_that_stops_after_the_check_keeps_the_tree(self) -> None:
        gitdir = Path(git(self.tree, "rev-parse", "--absolute-git-dir"))
        with self.after_the_check(lambda: (gitdir / "MERGE_HEAD").write_text("x\n")):
            self.kept("stopped part way")


class CronCase(RescueBase):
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
        self.assertRegex(self.sweep(), "^removed topic; changes saved as")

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
