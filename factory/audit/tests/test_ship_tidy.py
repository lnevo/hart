# why: what the worktree sweep (factory/ship_tidy.py) keeps: a submodule's own work, drafts, locks, its time budget

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

from test_ship_rows import SHIP, TIDY, TidyBase, git

PRS = sys.modules[TIDY.by_branch.__module__]
REL = "external/other"
ORIGIN = "git@example.com:owner/other.git"


class SubmoduleBase(TidyBase):
    def module(self, rel: str = REL) -> Path:
        bare = self.main.parent / f"{Path(rel).name}.git"
        seed = git(self.main, "rev-parse", "HEAD")
        git(self.main, "init", "-q", "--bare", "-b", "main", str(bare))
        git(self.main, "push", "-q", str(bare), f"{seed}:refs/heads/main", f"{seed}:refs/heads/older")
        git(self.tree, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(bare), rel)
        self.publish(f"add {rel}")
        sub = self.tree / rel
        for k, v in (("user.email", "t@example.com"), ("user.name", "t"), ("remote.origin.url", ORIGIN)):
            git(sub, "config", k, v)
        return sub

    def send(self, sub: Path, source: str, branch: str) -> None:
        git(sub, "push", "-q", str(self.main.parent / f"{sub.name}.git"), f"{source}:refs/heads/{branch}")
        git(sub, "update-ref", f"refs/remotes/origin/{branch}", source)

    def publish(self, message: str, branch: str = "main") -> None:
        git(self.tree, "commit", "-qam", message)
        git(self.tree, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
        self.gh({"merged": [{"number": 4}]})

    def side_commit(self, sub: Path) -> str:
        new = git(sub, "commit-tree", "-p", "HEAD", "-m", "private", "HEAD^{tree}")
        git(sub, "update-ref", "refs/heads/side", new)
        return new

    def repo(self, sub: Path) -> Path:
        return Path(git(sub, "rev-parse", "--absolute-git-dir"))

    def kept(self, words: str) -> None:
        (line,) = TIDY.sweep(self.main)
        self.assertRegex(line, f"^(kept|waiting) topic: .*{words}")
        self.assertTrue(self.tree.exists())

    def risk(self, words: str = "") -> None:
        """What the submodules say of the tree, with no sweep; the sweep keeps a tree for any words of theirs."""
        found = TIDY.submodule_risk(TIDY.Tree(self.tree, "agent/claude/topic", ""))
        self.assertRegex(found, words or "^$")

    def removed(self) -> None:
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")
        self.assertFalse(self.tree.exists())


class SubmoduleCase(SubmoduleBase):
    def test_an_ordinary_clone_at_its_published_pin_goes_with_the_tree(self) -> None:
        sub = self.module()
        self.assertIn("refs/heads/main", git(sub, "for-each-ref"))
        self.assertIn("refs/remotes/origin/older", git(sub, "for-each-ref"))
        (self.repo(sub) / "info/exclude").write_text("__pycache__/\n")
        (sub / "lib/__pycache__").mkdir(parents=True)
        (sub / "lib/__pycache__/x.pyc").write_text("x")
        self.removed()

    def test_late_work_in_a_submodule_keeps_the_tree(self) -> None:
        work = self.module() / "late.txt"
        with self.after_the_check(lambda: work.write_text("mine\n")):
            self.kept("changes:  M external/other")
        self.assertEqual(work.read_text(), "mine\n")

    def test_a_side_branch_in_the_plugin_submodule_keeps_the_tree(self) -> None:
        sub = self.module(TIDY.SUBMODULES[0])
        new = self.side_commit(sub)
        self.kept(f"{TIDY.SUBMODULES[0]} has commit {new[:12]}")
        self.send(sub, "side", "side")
        self.removed()

    def test_tracked_files_at_the_plugins_path_without_a_gitlink_keep_the_tree(self) -> None:
        plugin = self.tree / TIDY.SUBMODULES[0]
        plugin.mkdir(parents=True)
        (plugin / "a.txt").write_text("a\n")
        git(self.tree, "add", "-A")
        self.publish("plain files")
        git(self.main, "clone", "-q", "--bare", str(self.main), str(plugin / ".git"))
        for k, v in (("core.bare", "false"), ("user.email", "t@example.com"), ("user.name", "t")):
            git(plugin, "config", k, v)
        self.side_commit(plugin)
        self.risk(f"{TIDY.SUBMODULES[0]} has files but is not a submodule")
        shutil.rmtree(plugin / ".git")
        self.risk(f"{TIDY.SUBMODULES[0]} has files but is not a submodule")

    def test_a_local_origin_in_a_submodule_keeps_the_tree(self) -> None:
        sub = self.module()
        for url in (".", "../other.git", str(self.main), f"file://{self.main}"):
            for key in ("remote.origin.url", "remote.origin.pushurl"):
                with self.subTest(url=url, key=key):
                    git(sub, "config", key, url)
                    self.risk("external/other has a local origin")
                    git(sub, "config", "remote.origin.url", ORIGIN)
                    git(sub, "config", "remote.origin.pushurl", ORIGIN)
        git(sub, "config", f"url.{self.main}/.insteadOf", "git@example.com:")
        self.risk("external/other has a local origin")
        git(sub, "config", "--unset", f"url.{self.main}/.insteadOf")
        for url in ("https://example.com/owner/other.git", "ssh://git@example.com/owner/other.git"):
            git(sub, "config", "remote.origin.url", url)
            tree = TIDY.Tree(self.tree, "agent/claude/topic", "")
            self.assertEqual(TIDY.submodule_risk(tree), "")

    def test_a_stash_changes_and_gitignored_files_in_a_submodule_keep_the_tree(self) -> None:
        sub = self.module()
        (sub / "a.txt").write_text("stashed\n")
        self.kept("changes: ")
        git(sub, "stash", "-q")
        self.risk("external/other has a stash")
        git(sub, "stash", "drop", "-q")
        (self.repo(sub) / "info/exclude").write_text("*.out\n")
        (sub / "late.out").write_text("mine\n")
        self.risk("external/other has gitignored files .*late.out")

    def test_a_file_in_an_uninitialized_submodule_folder_keeps_the_tree(self) -> None:
        sub = self.module()
        home = self.repo(sub)
        git(self.tree, "submodule", "deinit", "-q", REL)
        shutil.rmtree(home)
        (sub / "mine.txt").write_text("mine\n")
        self.risk("external/other has files but no repository")
        (sub / "mine.txt").unlink()
        self.risk()

    def test_a_deinitialized_or_broken_submodule_keeps_the_tree(self) -> None:
        sub = self.module()
        home, new = self.repo(sub), self.side_commit(sub)
        git(self.tree, "submodule", "deinit", "-q", REL)
        said = "submodule external/other is deinitialized or cannot be read"
        self.risk(said)
        self.assertEqual(git(self.main, f"--git-dir={home}", "rev-parse", "side"), new)
        (home / "HEAD").unlink()
        self.risk(said)

    def test_a_stored_repository_without_a_gitlink_keeps_the_tree(self) -> None:
        self.module()
        git(self.tree, "rm", "-q", REL)
        self.publish("drop it")
        self.risk("submodule external/other .*its git directory has no checkout")

    def test_a_ref_a_local_fetch_made_does_not_count_as_published(self) -> None:
        sub = self.module()
        self.side_commit(sub)
        git(sub, "fetch", "-q", ".", "side:refs/remotes/mine/side")
        git(sub, "branch", "-qD", "side")
        self.risk("external/other has the commit refs/remotes/mine/side of its own")

    def test_another_remote_or_fetch_rule_in_a_submodule_keeps_the_tree(self) -> None:
        sub = self.module()
        git(sub, "config", "remote.origin.fetch", "+refs/*:refs/remotes/origin/*")
        self.risk("not the standard origin")
        git(sub, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
        git(sub, "config", "remote.mine.fetch", "+refs/heads/*:refs/remotes/origin/*")
        self.risk("not the standard origin")

    def test_the_main_checkouts_copy_is_not_a_backup(self) -> None:
        sub, twin = self.module(), self.main / REL
        new = self.side_commit(sub)
        git(self.main, "clone", "-q", str(self.main.parent / "other.git"), str(twin))
        git(twin, "fetch", "-q", str(sub), "side:refs/heads/saved")
        self.risk(f"external/other has commit {new[:12]} that its remote does not hold")

    def test_a_commit_only_the_reflog_holds_keeps_the_tree(self) -> None:
        sub = self.module()
        new, pin = self.side_commit(sub), git(sub, "rev-parse", "HEAD")
        git(sub, "checkout", "-q", "side")
        git(sub, "checkout", "-q", "main")
        git(sub, "branch", "-qD", "side")
        self.assertEqual(git(sub, "rev-parse", "HEAD"), pin)
        self.risk(f"external/other has commit {new[:12]}")

    def test_a_pin_that_only_the_tree_holds_keeps_it_until_a_remote_branch_or_the_main_checkouts_clone_has_it(
        self,
    ) -> None:
        for where in ("remote", "clone"):
            rel = f"external/{where}"
            sub, twin = self.module(rel), self.main / rel
            git(sub, "commit", "-q", "--allow-empty", "-m", "only here")
            pin = git(sub, "rev-parse", "HEAD")
            self.publish("bump")
            with self.subTest(where):
                self.risk(f"{rel} is at its pin {pin[:12]}, which no remote branch of it holds and the main checkout")
                git(self.main, "clone", "-q", str(self.main.parent / f"{where}.git"), str(twin))
                self.risk(f"{rel} is at its pin {pin[:12]}")
                if where == "remote":
                    self.send(sub, "HEAD", "side")
                else:
                    git(twin, "fetch", "-q", str(sub), "HEAD")
                self.assertEqual(TIDY.submodule_risk(TIDY.Tree(self.tree, "agent/claude/topic", "")), "")
        self.removed()

    def test_an_annotated_tag_keeps_the_tree_and_a_plain_one_does_not(self) -> None:
        sub = self.module()
        git(sub, "tag", "plain")
        git(sub, "-c", "user.name=t", "-c", "user.email=t@example.com", "tag", "-a", "v1", "-m", "words")
        self.risk("external/other has the tag refs/tags/v1 of its own")
        git(sub, "tag", "-d", "v1")
        self.risk()

    def test_the_parents_ignored_file_exemptions_do_not_apply_in_a_submodule(self) -> None:
        sub = self.module()
        (self.repo(sub) / "info/exclude").write_text(".claude/\n.cache/\n")
        for rel in (".claude/progress/note.md", ".cache/x"):
            with self.subTest(rel):
                (sub / rel).parent.mkdir(parents=True)
                (sub / rel).write_text("mine\n")
                self.risk("external/other has gitignored files")
                shutil.rmtree(sub / rel.split("/")[0])

    def test_an_unpublished_pin_or_another_commit_keeps_the_tree(self) -> None:
        sub = self.module()
        self.side_commit(sub)
        self.send(sub, "side", "side")
        git(sub, "checkout", "-q", "side")
        git(self.tree, "config", f"submodule.{REL}.ignore", "all")
        self.risk("external/other is at .*, not at a pin that origin/main recorded")
        git(self.tree, "config", "--unset", f"submodule.{REL}.ignore")
        self.publish("bump", "side")
        self.risk("external/other is at .*, not at a pin that origin/main recorded")
        git(self.tree, "push", "-q", "origin", "HEAD:main")
        self.risk()

    def test_a_nested_submodule_in_use_keeps_the_tree_and_an_uninitialized_one_does_not(self) -> None:
        sub = self.module()
        bare = str(self.main.parent / "other.git")
        git(sub, "-c", "protocol.file.allow=always", "submodule", "add", "-q", bare, "deep/inner")
        git(sub, "commit", "-qm", "inner")
        self.send(sub, "HEAD", "main")
        self.publish("bump")
        self.risk("external/other has a submodule of its own in use")
        git(sub, "submodule", "deinit", "-q", "deep/inner")
        self.risk("external/other has a submodule of its own in use")
        shutil.rmtree(self.repo(sub) / "modules")
        (sub / "deep/inner/mine.txt").write_text("mine\n")
        self.risk("external/other has a submodule of its own in use")
        (sub / "deep/inner/mine.txt").unlink()
        self.risk()

    def test_a_submodule_with_a_worktree_of_its_own_keeps_the_tree(self) -> None:
        sub = self.module()
        git(sub, "worktree", "add", "-q", "--detach", str(self.main.parent / "own"))
        self.risk("external/other has worktrees of its own")

    def test_a_git_warning_keeps_the_tree_in_a_submodule_and_in_the_tree_itself(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        for where in ("tree", "submodule"):
            folder = (self.tree if where == "tree" else self.module()) / "shut"
            with self.subTest(where):
                folder.mkdir()
                (folder / "x.txt").write_text("mine\n")
                folder.chmod(0)
                self.addCleanup(lambda f=folder: f.exists() and f.chmod(0o755))
                self.kept("could not open directory")
                folder.chmod(0o755)
                self.assertEqual((folder / "x.txt").read_text(), "mine\n")
                shutil.rmtree(folder)


class LastLookCase(SubmoduleBase):
    LANE = "hart: lane branch agent/claude/topic"

    def in_the_second_backup_check(self, act):
        real, calls = TIDY.backed_up, []

        def fake(*args):
            calls.append(args)
            if len(calls) == 2:
                act()
            return real(*args)

        return unittest.mock.patch.object(TIDY, "backed_up", fake)

    def cut(self, words: tuple[str, ...], answer, begun=(True,)):
        real = subprocess.run

        def run(argv, *a, **kw):
            if begun and set(words) <= set(argv):
                return answer(argv)
            return real(argv, *a, **kw)

        return unittest.mock.patch.object(subprocess, "run", run)

    def hang(self, argv):
        raise subprocess.TimeoutExpired(argv, 10)

    def test_a_submodule_that_is_filled_during_the_last_look_is_never_removed_by_force(self) -> None:
        sub = self.module(TIDY.SUBMODULES[0])
        home, away = self.repo(sub), self.main.parent / "away"
        away.mkdir()
        home.rename(away / "repo")
        shutil.rmtree(home.parents[1])
        sub.rename(away / "work")
        sub.mkdir()
        real = TIDY.Look.every_change

        def fill(look):
            found = real(look)
            home.parent.mkdir(parents=True)
            (away / "repo").rename(home)
            sub.rmdir()
            (away / "work").rename(sub)
            (sub / "a.txt").write_text("mine\n")
            return found

        with unittest.mock.patch.object(TIDY.Look, "every_change", fill):
            self.kept("submodules cannot be moved or removed")
        self.assertEqual((sub / "a.txt").read_text(), "mine\n")

    def edit_after_the_last_status(self, name: str, words: str) -> None:
        sub, file = self.module(), self.tree / name
        git(self.tree, "config", f"submodule.{REL}.ignore", "dirty")
        git(sub, "config", "status.showUntrackedFiles", "no")
        self.lock(self.LANE)
        with self.in_the_second_backup_check(lambda: file.write_text("mine\n")):
            self.kept(f"changes: {words}$")
        self.assertEqual(file.read_text(), "mine\n")
        self.assertEqual(self.lock_text(), self.LANE)

    def test_a_late_edit_of_a_tracked_file_keeps_the_tree_and_its_lock(self) -> None:
        self.edit_after_the_last_status("a.txt", " M a.txt")

    def test_a_late_untracked_file_keeps_the_tree_and_its_lock(self) -> None:
        self.edit_after_the_last_status("new.txt", r"\?\? new.txt")

    def test_a_late_edit_in_a_submodule_keeps_the_tree_and_its_lock(self) -> None:
        self.edit_after_the_last_status(f"{REL}/a.txt", " M a.txt")

    def test_a_late_untracked_file_in_a_submodule_keeps_the_tree_and_its_lock(self) -> None:
        self.edit_after_the_last_status(f"{REL}/new.txt", r"\?\? new.txt")

    def test_a_last_look_that_fails_or_times_out_keeps_the_tree_and_its_lock(self) -> None:
        self.module()
        self.lock(self.LANE)
        failed = subprocess.CompletedProcess([], 128, b"", b"fatal: shut")
        cases = (
            (("status", "--untracked-files=normal"), self.hang, "git status did not finish", True),
            (("status", "--untracked-files=normal"), lambda _: failed, "git status failed .*fatal: shut", False),
            (("ls-files", "-s"), self.hang, "ls-files.* timed out", True),
            (("ls-files", "-s"), lambda _: failed, "git ls-files: fatal: shut", False),
        )
        for words, answer, said, doubts in cases:
            with self.subTest(said), self.last_look() as begun, self.cut(words, answer, begun):
                self.kept(said)
                self.assertIs(bool(TIDY.DOUBTS), doubts)
                self.assertEqual(self.lock_text(), self.LANE)
        self.removed()

    @contextlib.contextmanager
    def last_look(self):
        """A list that fills when the last look begins, with the lock never taken off inside the block."""
        begun, unlocked = [], []
        with (
            self.after_the_check(lambda: begun.append(True)),
            self.before_git("worktree", "unlock", act=lambda: unlocked.append(True)),
        ):
            yield begun
        self.assertEqual((begun, unlocked), ([True], []))

    def test_a_sweep_stopped_in_the_last_look_leaves_the_lock(self) -> None:
        self.module()
        self.lock(self.LANE)

        def stop(argv):
            raise KeyboardInterrupt

        for words in (("ls-files", "-s"), ("status", "--untracked-files=normal")):
            with self.subTest(words), self.last_look() as begun, self.cut(words, stop, begun):
                with self.assertRaises(KeyboardInterrupt):
                    TIDY.sweep(self.main)
                self.assertEqual(self.lock_text(), self.LANE)

    def lock_in_the_last_look(self, before: str | None, after: bytes, words: str) -> None:
        file = self.module() / "a.txt"
        if before is not None:
            self.lock(before)
        lock, real = Path(git(self.tree, "rev-parse", "--absolute-git-dir")) / "locked", subprocess.run

        def run(argv, *a, **kw):
            if begun and {"ls-files", "-s"} <= set(argv):
                lock.write_bytes(after)
            return real(argv, *a, **kw)

        with self.last_look() as begun, unittest.mock.patch.object(subprocess, "run", run):
            self.kept(words)
        self.assertEqual(lock.read_bytes(), after)
        self.assertEqual(file.read_text(), "one\n")

    def test_a_lock_taken_in_the_last_look_keeps_the_tree_that_had_none(self) -> None:
        self.lock_in_the_last_look(None, b"another session\n", "its lock changed after the check$")

    def test_a_lock_changed_in_the_last_look_keeps_the_tree_and_the_new_lock(self) -> None:
        self.lock_in_the_last_look(self.LANE, b"another session\n", "its lock changed after the check$")

    def test_a_lock_that_cannot_be_read_after_the_last_look_keeps_the_tree(self) -> None:
        self.lock_in_the_last_look(self.LANE, b"\xff\n", "lock unreadable")

    def out_of_time_in(self, *words: str) -> None:
        self.module()
        self.lock(self.LANE)
        clock, limits, real = [0.0], [], subprocess.run

        def run(argv, *a, **kw):
            if begun and set(words) <= set(argv) and "--ignored=matching" not in argv:
                clock[0] = TIDY.BUDGET + 1
                limits.append(kw["timeout"])
            return real(argv, *a, **kw)

        with (
            unittest.mock.patch.object(TIDY.time, "monotonic", lambda: clock[0]),
            unittest.mock.patch.object(subprocess, "run", run),
            self.last_look() as begun,
        ):
            self.assertEqual(TIDY.sweep(self.main), ["left 1: out of time, the next sweep goes on"])
        self.assertEqual(self.lock_text(), self.LANE)
        self.assertEqual(limits[0], TIDY.BUDGET)

    def test_time_that_runs_out_in_the_last_list_of_submodules_keeps_the_tree(self) -> None:
        self.out_of_time_in("ls-files", "-s")

    def test_time_that_runs_out_in_the_last_status_keeps_the_tree(self) -> None:
        self.out_of_time_in("status", "--untracked-files=normal")

    def test_a_submodule_folder_that_does_not_exist_is_passed_over(self) -> None:
        self.module()
        gone = self.module("external/gone")
        home = self.repo(gone)
        git(self.tree, "submodule", "deinit", "-q", "external/gone")
        shutil.rmtree(home)
        gone.rmdir()
        git(self.tree, "config", "submodule.external/gone.ignore", "all")
        self.removed()

    def test_a_clone_probe_that_times_out_is_a_doubt_and_not_a_missing_pin(self) -> None:
        sub, twin = self.module(), self.main / REL
        git(sub, "commit", "-q", "--allow-empty", "-m", "only here")
        self.publish("bump")
        git(self.main, "clone", "-q", str(self.main.parent / "other.git"), str(twin))
        self.kept("and the main checkout's clone lacks")
        self.assertEqual(TIDY.DOUBTS, [])
        git(twin, "fetch", "-q", str(sub), "HEAD")
        with self.cut(("cat-file",), self.hang):
            self.kept("cannot tell if the main checkout's clone holds")
        self.assertEqual(len(TIDY.DOUBTS), 1)
        self.removed()

    def test_a_first_fetch_that_times_out_leaves_the_sweep_incomplete(self) -> None:
        with self.cut(("fetch", "main"), self.hang):
            self.assertEqual(TIDY.sweep(self.main)[0], "fetch failed, using last-fetched refs")
        self.assertIs(SHIP.ship_report.complete([]), False)
        TIDY.sweep(self.main)
        self.assertIs(SHIP.ship_report.complete([]), True)


class DraftLockAndDeadlineCase(TidyBase):
    def setUp(self) -> None:
        super().setUp()
        self.gh({"merged": [{"number": 4}]})
        (self.main / ".git/info/exclude").write_text(".claude/progress/\n")
        self.draft, self.notes = self.tree / "pr-body.md", self.main / ".claude/progress"

    def test_a_draft_is_copied_with_the_notes_and_never_over_another(self) -> None:
        self.notes.mkdir(parents=True)
        for name in ("pr-body.md", "pr-body-topic.md"):
            (self.notes / name).write_text(f"older {name}\n")
        self.draft.write_text("mine\n")
        self.assertIn("progress notes copied: pr-body-topic-2.md", TIDY.sweep(self.main)[0])
        self.assertEqual((self.notes / "pr-body-topic-2.md").read_text(), "mine\n")
        for name in ("pr-body.md", "pr-body-topic.md"):
            self.assertEqual((self.notes / name).read_text(), f"older {name}\n")

    def test_a_draft_that_cannot_be_copied_stays(self) -> None:
        self.draft.write_text("mine\n")
        with unittest.mock.patch.object(TIDY.ship_locks.shutil, "copy2", side_effect=OSError("disk full")):
            self.assertIn("were not saved (disk full)", TIDY.sweep(self.main)[0])
        self.assertEqual(self.draft.read_text(), "mine\n")

    def test_a_draft_written_after_the_copy_keeps_the_tree(self) -> None:
        with self.after_the_check(lambda: self.draft.write_text("late\n")):
            self.assertIn("changes: ?? pr-body.md", TIDY.sweep(self.main)[0])
        self.assertEqual(self.draft.read_text(), "late\n")

    def test_a_draft_edited_after_its_copy_stays(self) -> None:
        self.draft.write_text("first\n")
        real = TIDY.ship_locks.save_progress

        def copy_then_edit(*args):
            done = real(*args)
            self.draft.write_text("later\n")
            return done

        with unittest.mock.patch.object(TIDY.ship_locks, "save_progress", copy_then_edit):
            self.assertIn("changes: ?? pr-body.md", TIDY.sweep(self.main)[0])
        self.assertEqual(self.draft.read_text(), "later\n")
        self.assertEqual((self.notes / "pr-body.md").read_text(), "first\n")

    def test_a_git_warning_about_a_remote_ref_keeps_a_tree_with_no_submodules(self) -> None:
        self.commit()
        self.gh({"merged": [{"number": 4}]})
        (self.main / ".git/refs/remotes/origin/bad").write_text("not a commit\n")
        fetched, kept = TIDY.sweep(self.main)
        self.assertEqual(fetched, "fetch failed, using last-fetched refs")
        self.assertRegex(kept, "^kept topic: .*ignoring broken ref")
        self.assertTrue(self.tree.exists())

    def test_the_lock_goes_back_when_the_worktree_list_hangs_after_a_failed_removal(self) -> None:
        lane = "hart: lane branch agent/claude/topic"
        self.lock(lane)
        real, limits = subprocess.run, []

        def hang(argv, *a, **kw):
            if argv[:3] == ["git", "worktree", "list"] and (self.tree / "late.txt").exists():
                limits.append(kw["timeout"])
                raise subprocess.TimeoutExpired(argv, kw["timeout"])
            return real(argv, *a, **kw)

        with (
            unittest.mock.patch.object(subprocess, "run", hang),
            self.before_git("worktree", "remove", act=lambda: (self.tree / "late.txt").write_text("mine\n")),
        ):
            self.assertRegex(TIDY.sweep(self.main)[0], "^kept topic: topic is kept: .*modified or untracked files")
        self.assertEqual(self.lock_text(), lane)
        self.assertLessEqual(max(limits), 10)

    def test_time_that_runs_out_in_the_last_scan_leaves_the_lock_and_the_tree(self) -> None:
        self.lock("hart: lane branch agent/claude/topic")
        clock, calls = [0.0], []
        with (
            unittest.mock.patch.object(TIDY.time, "monotonic", lambda: clock[0]),
            self.after_the_check(lambda: clock.__setitem__(0, TIDY.BUDGET + 1)),
            self.before_git("worktree", "unlock", act=lambda: calls.append("unlock")),
        ):
            self.assertEqual(TIDY.sweep(self.main), ["left 1: out of time, the next sweep goes on"])
        self.assertEqual(calls, [])
        self.assertEqual(self.lock_text(), "hart: lane branch agent/claude/topic")

    def test_rm_has_no_deadline(self) -> None:
        with unittest.mock.patch.object(TIDY.time, "monotonic", lambda: 1e12):
            self.assertRegex(self.rm(), "^removed topic")
        with self.assertRaisesRegex(SHIP.ShipError, "not a worktree under"):
            self.rm()


class OneListCallCase(TidyBase):
    """The sweep's one list call may only spare calls: it never makes a tree removable that GitHub, asked alone, keeps."""

    BRANCH = "agent/claude/topic"
    MERGED = "2026-01-01T00:00:00Z"

    def pr(self, state: str, **changed: object) -> dict:
        head = git(self.tree, "rev-parse", "HEAD")
        merged = self.MERGED if state == "MERGED" else None
        return {"number": 4, "state": state, "mergedAt": merged, "headRefOid": head, **changed}

    @contextlib.contextmanager
    def listing(self, *nodes: dict, more: bool = False, code: int = 0, text: str | None = None):
        """GitHub's answer to the list call; yields the states that the sweep asked for by themselves."""
        real, alone = PRS.gh, []

        def gh(repo: Path, *args: str, **kw):
            if args[:2] != ("api", "graphql"):
                alone.append(args[args.index("--state") + 1])
                return real(repo, *args, **kw)
            answer = {"b0": {"nodes": list(nodes), "pageInfo": {"hasNextPage": more}}}
            said = json.dumps({"data": {"repository": answer}}) if text is None else text
            return subprocess.CompletedProcess(args, code, said, "")

        with unittest.mock.patch.object(PRS, "gh", gh):
            yield alone

    def idle(self) -> None:
        gitdir = Path(git(self.tree, "rev-parse", "--absolute-git-dir"))
        for name in ("HEAD", "index"):
            os.utime(gitdir / name, (time.time() - 9 * 3600,) * 2)

    def test_a_tree_the_list_keeps_costs_no_call_of_its_own(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        with self.listing(self.pr("MERGED"), self.pr("OPEN", number=5)) as alone:
            self.assertEqual(TIDY.sweep(self.main), ["waiting topic: open PR #5"])
        with self.listing() as also:
            self.assertEqual(TIDY.sweep(self.main), ["worktree sweep: nothing merged to remove"])
        self.assertEqual(alone + also, [])
        report: list[dict] = []
        with self.listing(self.pr("OPEN")) as alone:
            TIDY.sweep(self.main, report=report)
        self.assertEqual(([e["reason"] for e in report], alone), (["open-pr"], []))

    def test_a_removal_asks_github_again_first(self) -> None:
        self.gh({"merged": [{"number": 4, "mergedAt": self.MERGED}]})
        with self.listing(self.pr("MERGED")) as alone:
            self.assertEqual(TIDY.sweep(self.main), ["removed topic"])
        self.assertEqual(alone, ["merged", "open"])

    def test_the_process_check_runs_once_and_still_keeps_a_tree_in_use(self) -> None:
        self.gh({"merged": [{"number": 4, "mergedAt": self.MERGED}]})
        for dry in (True, False):
            with (
                self.subTest(dry=dry),
                self.listing(self.pr("MERGED")),
                unittest.mock.patch.object(TIDY, "process_in", return_value="process 9 uses it") as look,
            ):
                self.assertEqual(TIDY.sweep(self.main, dry=dry), ["waiting topic: process 9 uses it"])
                look.assert_called_once()
        self.assertTrue(self.tree.exists())

    def test_a_process_that_comes_after_the_first_check_keeps_the_tree_and_its_draft(self) -> None:
        self.gh({"merged": [{"number": 4, "mergedAt": self.MERGED}]})
        (self.tree / "pr-body.md").write_text("mine\n")
        with (
            self.listing(self.pr("MERGED")),
            unittest.mock.patch.object(TIDY, "process_in", side_effect=["", "process 9 uses it"]),
        ):
            self.assertEqual(TIDY.sweep(self.main), ["waiting topic: topic is kept: process 9 uses it"])
        for folder in (self.tree, self.main / ".claude/progress"):
            self.assertEqual((folder / "pr-body.md").read_text(), "mine\n")

    def test_a_cheap_reason_starts_no_slow_walk_of_a_clean_or_a_dirty_tree(self) -> None:
        pr = {"number": 4, "mergedAt": self.MERGED}
        self.gh({"merged": [pr], "open": [{"number": 5}]})
        for dirty in (False, True):
            (self.tree / "work.txt").write_text("mine\n") if dirty else None
            for list_call in (self.listing(self.pr("MERGED"), self.pr("OPEN", number=5)), self.listing(code=1)):
                with (
                    self.subTest(dirty=dirty),
                    list_call,
                    unittest.mock.patch.object(TIDY, "submodule_risk", side_effect=AssertionError("walked")),
                    unittest.mock.patch.object(TIDY, "unsettled", side_effect=AssertionError("walked")),
                ):
                    self.assertEqual(TIDY.sweep(self.main), ["waiting topic: open PR #5"])

    def test_the_idle_rule_asks_again_if_the_tree_is_on_main_after_the_live_answer(self) -> None:
        self.idle()
        real, asked = subprocess.run, []

        def run(argv, *a, **kw):
            if tuple(argv[:3]) != ("git", "merge-base", "--is-ancestor"):
                return real(argv, *a, **kw)
            asked.append(argv)
            return subprocess.CompletedProcess(argv, len(asked) - 1, b"", b"")

        with self.listing(), unittest.mock.patch.object(subprocess, "run", run):
            self.assertEqual(TIDY.sweep(self.main), ["worktree sweep: nothing merged to remove"])
        self.assertEqual(len(asked), 2)
        self.assertTrue(self.tree.exists())

    def test_a_removal_reads_the_tree_twice_and_no_more(self) -> None:
        self.gh({"merged": [{"number": 4, "mergedAt": self.MERGED}]})
        real, calls = subprocess.run, []
        spy = lambda argv, *a, **kw: calls.append(argv) or real(argv, *a, **kw)  # noqa: E731
        with self.listing(self.pr("MERGED")), unittest.mock.patch.object(subprocess, "run", spy):
            self.assertEqual(TIDY.sweep(self.main), ["removed topic"])
        for words in (("status", "--untracked-files=normal"), ("status", "--ignored=matching"), ("ls-files", "-s")):
            self.assertEqual(sum(set(words) <= set(argv) for argv in calls), 2, words)

    def test_a_pr_opened_after_the_list_call_keeps_the_tree(self) -> None:
        self.gh({"merged": [{"number": 4, "mergedAt": self.MERGED}], "open": [{"number": 5}]})
        with self.listing(self.pr("MERGED")):
            self.assertEqual(TIDY.sweep(self.main), ["waiting topic: open PR #5"])
        self.assertTrue(self.tree.exists())

    def test_a_pr_merged_after_the_list_call_gets_its_grace_and_not_the_idle_rule(self) -> None:
        self.idle()
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.gh({"merged": [{"number": 4, "mergedAt": now}]})
        report: list[dict] = []
        with self.listing():
            (line,) = TIDY.sweep(self.main, report=report)
        self.assertRegex(line, "^waiting topic: merged 0 minutes ago")
        self.assertEqual([(e["reason"], e["since"]) for e in report], [("grace", now.replace("Z", "+00:00"))])
        self.assertTrue(self.tree.exists())

    def test_a_list_that_is_cut_short_or_failed_is_not_believed(self) -> None:
        self.idle()
        self.gh({"open": [{"number": 5}]})
        merged, other = self.pr("MERGED"), self.pr("CLOSED")
        bad = {
            "cut short": self.listing(other, more=True),
            "failed": self.listing(merged, code=1),
            "timed out": self.listing(code=124, text=""),
            "no JSON": self.listing(text="<html>"),
            "no data": self.listing(text='{"data": {"repository": null}}'),
            "a list": self.listing(text="[]"),
            "no such branch": self.listing(text='{"data": {"repository": {}}}'),
            "no page info": self.listing(text='{"data": {"repository": {"b0": {"nodes": []}}}}'),
            "a null PR": self.listing(None),
            "a merge with no time": self.listing(self.pr("MERGED", mergedAt=None)),
            "a PR with no head": self.listing(self.pr("OPEN", headRefOid=None)),
            "an unknown state": self.listing(self.pr("DRAFT")),
        }
        for name, answer in bad.items():
            with self.subTest(name), answer:
                self.assertEqual(PRS.by_branch(self.main, [self.BRANCH], 5), {})
        with self.listing(merged, code=1) as alone:
            self.assertEqual(TIDY.sweep(self.main), ["waiting topic: open PR #5"])
        self.assertEqual(alone, ["merged", "open"])
        shutil.rmtree(self.out)  # why: now GitHub answers no call at all
        with self.listing(text=""):
            self.assertEqual(TIDY.sweep(self.main), ["waiting topic: cannot tell if its PR merged (gh pr list failed)"])
        self.assertTrue(self.tree.exists())

    def test_one_branch_cut_short_leaves_the_others_read(self) -> None:
        full = {"nodes": [], "pageInfo": {"hasNextPage": False}}
        answer = {
            "b0": full,
            "b1": {**full, "pageInfo": {"hasNextPage": True}},
            "b2": {**full, "nodes": [self.pr("OPEN")]},
        }
        with self.listing(text=json.dumps({"data": {"repository": answer}})):
            read = PRS.by_branch(self.main, ["c", "a", "b", "a"], 5)
        self.assertEqual({name: len(prs) for name, prs in read.items()}, {"a": 0, "c": 1})

    def test_a_branch_name_is_quoted_and_one_the_gh_rule_refuses_falls_back(self) -> None:
        with unittest.mock.patch.object(PRS, "gh", side_effect=SHIP.ShipError("no")) as gh:
            self.assertEqual(PRS.by_branch(self.main, ['a"b'], 5), {})
        self.assertIn('headRefName: "a\\"b"', gh.call_args.args[-1])
        self.assertEqual(PRS.by_branch(self.main, ["agent/claude/mutation-test"], 5), {})
        self.assertEqual(PRS.by_branch(self.main, [], 5), {})


if __name__ == "__main__":
    unittest.main()
