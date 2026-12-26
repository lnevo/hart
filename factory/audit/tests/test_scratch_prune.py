# why: housekeeping deletes a worktree that a killed scratch_tree() left, and each thing that keeps one (held_prune.py)

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from datetime import datetime, UTC
from pathlib import Path
from unittest import mock

import test_ship_rescue as R
from test_ship_rows import TIDY, TidyBase, git
import hartlib.root

hartlib.root.use("factory/agent")
import held_prune
import scratch_tree

DAY = 24 * 3600


class ScratchPrune(TidyBase):
    def setUp(self) -> None:
        super().setUp()
        self.temp = self.main.parent / "T"
        self.temp.mkdir()
        patch = mock.patch.object(tempfile, "tempdir", str(self.temp))
        patch.start()
        self.addCleanup(patch.stop)
        with (self.main / ".git/info/exclude").open("a") as f:
            f.write(".claude/progress/\nkept.bin\n__pycache__/\n")
        self.left = self.make("hart-triage-ab_defg1")

    def make(self, name: str, *how: str) -> Path:
        tree = self.temp / name
        git(self.main, "worktree", "add", "-q", *(how or ("--detach",)), str(tree / "tree"), "origin/main")
        self.age(tree / "tree")
        return tree / "tree"

    def gitdir(self, tree: Path) -> Path:
        return Path(git(tree, "rev-parse", "--absolute-git-dir"))

    def age(self, tree: Path, seconds: float = DAY + 60) -> None:
        then = datetime.now(UTC).timestamp() - seconds
        for path in (tree.parent, self.gitdir(tree) / "HEAD"):
            os.utime(path, (then, then))

    def prune(self, dry: bool = False) -> list[str]:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            held_prune.prune_scratch(self.main, datetime.now(UTC), dry)
        return out.getvalue().splitlines()

    def stays(self, words: str) -> None:
        before = R.snapshot(self.temp, self.main / ".git/worktrees")
        lines = self.prune()
        self.assertEqual(len(lines), bool(words), lines)
        self.assertRegex("".join(lines), f"^kept leftover worktree {self.left}: .*{words}" if words else "^$")
        self.assertEqual(R.snapshot(self.temp, self.main / ".git/worktrees"), before)

    def test_a_clean_leftover_of_each_maker_goes_and_a_dry_run_only_names_it(self) -> None:
        trees = [self.left, *(self.make(f"{p}12345678") for p in scratch_tree.PREFIXES)]
        os.utime(self.gitdir(self.left) / "index")  # why: a git status rewrites the index, which must not make it young
        (self.left / "__pycache__").mkdir()
        (self.left / "__pycache__/x.pyc").write_text("x")
        before = R.snapshot(self.temp, self.main)
        self.assertEqual(sorted(self.prune(dry=True)), sorted(f"would delete leftover worktree {t}" for t in trees))
        self.assertEqual(R.snapshot(self.temp, self.main), before)
        self.assertEqual(sorted(self.prune()), sorted(f"deleted leftover worktree {t}" for t in trees))
        self.assertEqual(list(self.temp.iterdir()), [])
        self.assertEqual(git(self.main, "worktree", "list", "--porcelain").count("worktree /"), 2)

    def test_a_worktree_of_no_maker_is_not_looked_at(self) -> None:
        self.prune()
        for name in ("tmpab_defg1", "hart-triage-ab", "hart-triage-ab_defg1-x", "sub/hart-triage-ab_defg1"):
            self.make(name)
        self.stays("")
        self.temp.joinpath("hart-triage-notgit1/tree").mkdir(parents=True)
        self.stays("")
        with self.assertRaises(ValueError), scratch_tree.scratch_tree(self.main, "tmp", "HEAD"):
            pass

    def test_a_worktree_outside_the_temporary_folder_is_not_looked_at(self) -> None:
        with mock.patch.object(tempfile, "tempdir", str(self.main)):
            self.stays("")

    def test_a_young_one_stays_by_its_folder_or_by_its_head(self) -> None:
        self.age(self.left, DAY - 60)
        self.stays("")
        self.age(self.left)
        os.utime(self.gitdir(self.left) / "HEAD")
        self.stays("")

    def test_changes_untracked_files_ignored_files_and_notes_keep_it(self) -> None:
        for rel, words in (
            ("a.txt", "changes:  ?M a.txt"),
            ("new.txt", "changes: .. new.txt"),
            ("pr-body.md", "changes: .. pr-body.md"),
            ("kept.bin", "gitignored files"),
            (".claude/progress/n.md", "progress notes"),
        ):
            file = self.left / rel
            old = file.read_text() if file.exists() else None
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("mine\n")
            with self.subTest(rel):
                self.stays(words)
            file.unlink() if old is None else git(self.left, "checkout", "-q", "--", rel)

    def test_a_commit_that_is_not_on_origin_main_keeps_it_and_so_does_one_nobody_can_tell(self) -> None:
        git(self.left, "commit", "-q", "--allow-empty", "-m", "mine")
        self.age(self.left)
        self.stays(f"commit {git(self.left, 'rev-parse', 'HEAD')[:12]} is not on origin/main")
        git(self.main, "update-ref", "-d", "refs/remotes/origin/main")
        self.stays("cannot tell if commit")

    def test_a_branch_a_lock_a_stopped_operation_and_a_process_keep_it(self) -> None:
        git(self.main, "worktree", "lock", str(self.left))
        self.stays("it has a branch or a lock")
        git(self.main, "worktree", "unlock", str(self.left))
        stop = self.gitdir(self.left) / "MERGE_HEAD"
        stop.write_text("x\n")
        self.stays("stopped part way")
        stop.unlink()
        for scanned in (self.left, self.gitdir(self.left)):
            busy = lambda path, *_, at=scanned, **__: "process 9 uses it" if path == at else ""  # noqa: E731
            with self.subTest(scanned), mock.patch.object(TIDY, "process_in", busy):
                self.stays("process 9 uses it")
        git(self.left, "checkout", "-q", "-b", "mine")
        self.age(self.left)
        self.stays("a branch")

    def test_a_change_after_the_check_or_another_sweep_keeps_it(self) -> None:
        for late, words in (
            ((self.left, "commit", "-q", "--allow-empty", "-m", "late"), "it changed after the check"),
            ((self.main, "worktree", "lock", str(self.left)), "cannot remove a locked working tree"),
        ):
            scan = lambda path, *_, do=late, **__: git(*do) if path == self.left else ""  # noqa: E731
            with self.subTest(words), mock.patch.object(TIDY, "process_in", scan):
                self.assertRegex(self.prune()[0], f"^kept .*{words}")
            git(self.left, "reset", "-q", "--hard", "origin/main")
            self.age(self.left)
        git(self.main, "worktree", "unlock", str(self.left))
        with R.LOCKS.gate(self.main):
            self.stays("another sweep runs")

    @unittest.skipUnless(sys.platform == "darwin", "the Mac's own temporary folder")
    def test_cron_with_no_tmpdir_finds_the_macs_temporary_folder(self) -> None:
        with mock.patch.dict(os.environ), mock.patch.object(tempfile, "tempdir", None):
            os.environ.pop("TMPDIR", None)
            self.assertTrue(any("/var/folders/" in str(p) for p in held_prune.temp_folders()))


if __name__ == "__main__":
    unittest.main()
