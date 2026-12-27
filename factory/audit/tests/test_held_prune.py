# why: housekeeping deletes a worktree the sweep moved aside 30 days after the move, and what keeps one (held_prune.py)

from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import unittest
from collections.abc import Iterator
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest import mock

import test_ship_rescue as R
from test_ship_rows import TIDY, git
from test_ship_tidy import REL
import hartlib.root

hartlib.root.use("factory/agent")
import held_prune

NOW = datetime(2027, 1, 31, 12, 0, tzinfo=UTC)
SCRIPT = hartlib.root.REPO_ROOT / "factory/agent/held_prune.py"


@contextlib.contextmanager
def swapped(file: Path, text: str | None) -> Iterator[None]:
    old = file.read_bytes() if file.exists() else None
    file.unlink(missing_ok=True) if text is None else file.write_text(text)
    yield
    file.unlink(missing_ok=True) if old is None else file.write_bytes(old)


@contextlib.contextmanager
def linked(path: Path, away: Path) -> Iterator[None]:
    path.rename(away)
    path.symlink_to(away)
    yield
    path.unlink()
    away.rename(path)


class HeldPrune(R.HoldBase):
    def hold_one(self) -> Path:
        self.put("work.txt", "mine\n")
        self.spot = self.moved()
        self.at = held_prune.moved_at(self.spot.name)
        self.said = f"held worktree {self.spot.name}, moved {self.at:%Y-%m-%d %H:%M} UTC"
        self.dot, self.lock_file = self.spot / "tree/.git", self.gitdir / "locked"
        return self.spot

    def run_at(self, now: datetime, dry: bool = False) -> tuple[bool, list[str]]:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ok = held_prune.prune(self.main, now, dry)
        return ok, out.getvalue().splitlines()

    def prune(self, dry: bool = False, **age: float) -> tuple[bool, list[str]]:
        return self.run_at(self.at + timedelta(**(age or {"days": 30})), dry)

    def stays(self, words: str, ok: bool = True) -> None:
        before = R.snapshot(self.hold, self.gitdir)
        found, lines = self.prune()
        what = "kept" if ok else "a person must look at"
        self.assertRegex("\n".join(lines), f"^{what} held worktree {self.spot.name}: .*{words}.*$")
        self.assertEqual(found, ok)
        self.assertEqual(R.snapshot(self.hold, self.gitdir), before)

    def test_only_the_date_in_the_name_says_how_old_it_is(self) -> None:
        gone, kept, young = "deleted", "kept", ""
        for name, mtime, want in (
            ("a-20270101-120000", NOW, gone),
            ("a-20270101-120001", datetime(2020, 1, 1, tzinfo=UTC), young),
            ("a-20280101-120000", NOW, young),
            ("a-20260230-120000", NOW, kept),
            ("a-20260101-120060", NOW, kept),
            ("20260101-120000", NOW, kept),
            ("a-20260101-120000-b", NOW, kept),
        ):
            spot = self.hold / name
            spot.mkdir(parents=True)
            os.utime(spot, (mtime.timestamp(),) * 2)
            with self.subTest(name), mock.patch.multiple(held_prune, look=lambda *_: (), delete=mock.DEFAULT) as fakes:
                ok, lines = self.run_at(NOW)
                self.assertEqual((ok, [line.split()[0] for line in lines]), (True, [want] if want else []))
                self.assertEqual(fakes["delete"].call_count, want == gone)
            spot.rmdir()

    def test_at_30_days_the_tree_goes_with_its_submodule_and_nothing_else_does(self) -> None:
        self.side_commit(self.module())
        spot, head = self.hold_one(), git(self.main, "rev-parse", "agent/claude/topic")
        sibling = self.tree.with_name("sibling")
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/sibling", str(sibling), "origin/main")
        note = " ".join((spot / TIDY.NOTE).read_text().split())
        for words in (f"{held_prune.KEEP_DAYS} days after the move it is deleted", "submodules' own commits"):
            self.assertIn(words, note)
        before = R.snapshot(self.main, spot)
        done = subprocess.run([sys.executable, SCRIPT], cwd=self.main, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertEqual(self.prune(days=29, hours=23), (True, []))
        self.assertEqual(self.prune(dry=True), (True, [f"would delete {self.said}"]))
        self.assertEqual(R.snapshot(self.main, spot), before)
        self.assertEqual(self.prune(), (True, [f"deleted {self.said}"]))
        self.assertEqual(self.held(), [])
        mine = str(self.gitdir.relative_to(self.main))
        rest = {k: v for k, v in before.items() if k[0] == 0 and not f"{k[1]}/".startswith(f"{mine}/")}
        self.assertEqual(R.snapshot(self.main), rest)
        self.assertEqual(git(self.main, "worktree", "list", "--porcelain").count("worktree /"), 2)
        self.assertEqual(git(self.main, "rev-parse", "agent/claude/topic"), head)

    def test_a_tree_that_is_not_as_the_sweep_left_it_waits_for_a_person(self) -> None:
        spot, away = self.hold_one(), self.main.parent / "away"
        near = f"gitdir: {os.path.relpath(self.gitdir, spot / 'tree')}\n"
        for file, text, words in (
            (self.lock_file, None, "No such file"),
            (self.gitdir / "gitdir", f"{away}/.git\n", "git has 0 records"),
            (self.dot, near, "do not name each other"),
            (self.dot, None, "not a git repository"),
            (spot / "more.txt", "x\n", "does not hold just"),
            (spot / TIDY.NOTE, None, "does not hold just"),
        ):
            with self.subTest(file=file.name, text=text), swapped(file, text):
                self.stays(words, ok=False)
        for path in (spot / "tree", spot, self.hold, self.dot, self.lock_file, spot / TIDY.NOTE):
            words = "is not a plain file" if path in (self.dot, self.lock_file, spot / TIDY.NOTE) else "symbolic link"
            with self.subTest(link=path.name), linked(path, away):
                self.stays(words, ok=False)
        twin, clone = self.gitdir.with_name("twin"), self.main.parent / "clone"
        shutil.copytree(self.gitdir, twin)
        self.stays("git has 2 records", ok=False)
        with swapped(self.gitdir / "gitdir", f"{away}/.git\n"):
            self.stays("do not name each other", ok=False)
        shutil.rmtree(twin)
        git(self.main, "clone", "-q", str(self.main), str(clone))
        shutil.copytree(self.gitdir, clone / ".git/worktrees/topic")
        with swapped(self.dot, f"gitdir: {clone}/.git/worktrees/topic\n"):
            self.stays("do not name each other", ok=False)
        outer = self.hold.parents[1] / ".git"
        outer.mkdir()
        self.stays("is inside the checkout", ok=False)

    def test_what_keeps_a_whole_tree_that_is_old_enough(self) -> None:
        self.module()
        spot, other = self.hold_one(), self.main.parent / "other"
        repo, stop = self.gitdir / "modules" / REL, self.gitdir / "MERGE_HEAD"
        for file in (stop, repo / "MERGE_HEAD", repo / "worktrees"):
            with self.subTest(file), swapped(file, "x\n"):
                self.stays("stopped part way" if file == stop else f"submodule's repository .* has {file.name}")
        for text in ("claude agent x (pid 999999)", "held by the sweep: someone else", ""):
            with self.subTest(text), swapped(self.lock_file, text):
                self.stays(re.escape(f"locked ({text})"))
        git(self.main, "clone", "-q", str(self.main.parent / "origin.git"), str(other))
        pin = spot / "tree" / REL / ".git"
        with swapped(pin, f"gitdir: {other}/.git/worktrees/x\n"):
            self.stays("is a checkout of another repository")
        late = spot / "tree/late"
        add = ("worktree", "add", "-q", "--detach", str(late))
        scan = lambda *_, **__: "" if late.exists() else git(other, *add)  # noqa: E731
        with mock.patch.object(TIDY, "process_in", scan):
            self.assertRegex(self.prune()[1][0], "^kept .*late holds a repository of its own")
        git(other, "worktree", "remove", "--force", str(late))
        for scanned in (spot / "tree", self.gitdir):
            busy = lambda path, *_, at=scanned, **__: "process 9 uses it" if path == at else ""  # noqa: E731
            with self.subTest(scanned), mock.patch.object(TIDY, "process_in", busy):
                self.stays("process 9 uses it")
        for file, words in ((self.lock_file, "it changed after the check"), (stop, "stopped part way")):
            with swapped(file, file.read_text() if file.exists() else None):
                scan = lambda *_, at=file, **__: at.write_text("late") and ""  # noqa: E731
                with self.subTest(late=file.name), mock.patch.object(TIDY, "process_in", scan):
                    self.assertRegex(self.prune()[1][0], f"^kept .*{words}")
        with R.LOCKS.gate(self.main):
            self.stays("another sweep runs")
        self.assertEqual(self.prune(), (True, [f"deleted {self.said}"]))

    def test_a_deletion_that_stopped_waits_for_a_person_and_no_new_worktree_meets_the_old_one(self) -> None:
        spot, saved, cut = self.hold_one(), self.main.parent / "saved", OSError("cut")
        for top in (spot, self.gitdir):
            shutil.copytree(top, saved / top.name, symlinks=True)
        for n, (stop, words, name) in enumerate(
            (
                (mock.patch.object(shutil, "rmtree", side_effect=cut), "cut", "topic1"),
                (mock.patch.object(TIDY, "worktree_git", side_effect=cut), "cut", "topic1"),
                (mock.patch.object(TIDY, "worktree_git"), "git left its record", "topic1"),
                (mock.patch.object(Path, "unlink", side_effect=cut), "cut", "topic"),
            )
        ):
            with self.subTest(n):
                with stop:
                    ok, (line,) = self.prune()
                self.assertFalse(ok)
                self.assertRegex(line, f"^a person must look at .*: its deletion stopped: {words}")
                new = self.main.parent / f"new{n}/topic"
                git(self.main, "worktree", "prune", "--expire=now")
                git(self.main, "worktree", "add", "-q", "-b", f"new{n}", str(new), "origin/main")
                self.assertEqual(Path(git(new, "rev-parse", "--absolute-git-dir")).name, name)
                self.assertEqual((spot / "tree").exists(), n == 0)
                if n == 0:
                    self.assertRaises(subprocess.CalledProcessError, git, spot / "tree", "rev-parse", "HEAD")
                before = R.snapshot(self.hold, self.main / ".git/worktrees")
                TIDY.sweep(self.main)  # why: its mend() must leave the folder alone
                self.assertEqual(R.snapshot(self.hold, self.main / ".git/worktrees"), before)
                self.stays("does not hold just", ok=False)
                git(self.main, "worktree", "remove", str(new))
            for top in (spot, self.gitdir):
                shutil.rmtree(top, ignore_errors=True)
                shutil.copytree(saved / top.name, top, symlinks=True)
        self.assertEqual(self.prune(), (True, [f"deleted {self.said}"]))

    def test_a_git_file_that_cannot_be_moved_leaves_the_tree_whole(self) -> None:
        tree = self.hold_one() / "tree"
        tree.chmod(0o555)
        self.stays("its deletion stopped", ok=False)
        tree.chmod(0o755)
        self.assertEqual(self.prune(), (True, [f"deleted {self.said}"]))


if __name__ == "__main__":
    unittest.main()
