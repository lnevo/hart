# why: housekeeping deletes a worktree the sweep moved aside 30 days after the move, and what keeps one (held_prune.py)

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest import mock

import test_ship_rescue as R
from test_ship_rows import TIDY, git
import hartlib.root

hartlib.root.use("factory/agent")
import held_prune

NOW = datetime(2027, 1, 31, 12, 0, tzinfo=UTC)
SCRIPT = hartlib.root.REPO_ROOT / "factory/agent/held_prune.py"


class HeldPrune(R.HoldBase):
    def hold_one(self) -> Path:
        self.put("work.txt", "mine\n")
        self.spot = self.moved()
        self.at = held_prune.moved_at(self.spot.name)
        self.said = f"held worktree {self.spot.name}, moved {self.at:%Y-%m-%d %H:%M} UTC"
        return self.spot

    def prune(self, dry: bool = False, **age: float) -> tuple[bool, list[str]]:
        return held_prune.prune(self.main, self.at + timedelta(**(age or {"days": 30})), dry)

    def test_only_the_date_in_the_name_says_how_old_it_is(self) -> None:
        gone, kept, young = "deleted", "kept", ""
        for name, mtime, want in (
            ("a-20270101-120000", NOW, gone),
            ("a-20270101-120001", datetime(2020, 1, 1, tzinfo=UTC), young),
            ("a-20270101-130000", NOW, young),
            ("a-20280101-120000", NOW, young),
            ("a-20260230-120000", NOW, kept),
            ("a-20260101-120060", NOW, kept),
            ("a-20260101", NOW, kept),
            ("20260101-120000", NOW, kept),
            ("a-20260101-120000-b", NOW, kept),
        ):
            spot = self.hold / name
            spot.mkdir(parents=True)
            os.utime(spot, (mtime.timestamp(),) * 2)
            with self.subTest(name), mock.patch.object(held_prune, "delete") as delete:
                ok, lines = held_prune.prune(self.main, NOW, False)
                self.assertEqual((ok, [line.split()[0] for line in lines]), (True, [want] if want else []))
                self.assertEqual(delete.call_count, want == gone)
            spot.rmdir()

    def test_at_30_days_the_tree_goes_with_its_submodule_and_nothing_else_does(self) -> None:
        self.side_commit(self.module())
        spot, head = self.hold_one(), git(self.main, "rev-parse", "agent/claude/topic")
        sibling = self.tree.with_name("sibling")
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/sibling", str(sibling), "origin/main")
        self.assertIn(f"deleted {held_prune.KEEP_DAYS} days after the move", (spot / TIDY.NOTE).read_text())
        before = R.snapshot(self.main, spot)
        done = subprocess.run([sys.executable, SCRIPT], cwd=self.main, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout.strip(), done.stderr), (0, "", ""))
        self.assertEqual(self.prune(days=29, hours=23), (True, []))
        self.assertEqual(self.prune(dry=True), (True, [f"would delete {self.said}"]))
        self.assertEqual(R.snapshot(self.main, spot), before)
        self.assertEqual(self.prune(), (True, [f"deleted {self.said}"]))
        self.assertEqual(self.held(), [])
        mine = str(self.gitdir.relative_to(self.main))
        rest = {k: v for k, v in before.items() if k[0] == 0 and not f"{k[1]}/".startswith(f"{mine}/")}
        self.assertEqual(R.snapshot(self.main), rest)
        listed = git(self.main, "worktree", "list", "--porcelain")
        self.assertEqual(listed.count("worktree /"), 2)
        self.assertEqual(git(self.main, "rev-parse", "agent/claude/topic"), head)

    def stays(self, words: str) -> None:
        before = R.snapshot(self.hold, self.gitdir)
        ok, lines = self.prune()
        self.assertTrue(ok)
        self.assertRegex("\n".join(lines), f"^kept held worktree {self.spot.name}: .*{words}.*$")
        self.assertEqual(R.snapshot(self.hold, self.gitdir), before)

    def test_what_keeps_a_tree_that_is_old_enough(self) -> None:
        spot = self.hold_one()
        lock, away = self.gitdir / "locked", self.main.parent / "away"
        own = lock.read_text()
        for file, text, words in (
            (lock, "claude agent x (pid 999999)", "lock is not the sweep's own"),
            (lock, None, "lock is not the sweep's own"),
            (self.gitdir / "MERGE_HEAD", "x\n", "stopped part way"),
            (self.gitdir / "gitdir", f"{away}/.git\n", "git does not list it"),
            (spot / "tree/.git", f"gitdir: {os.path.relpath(self.gitdir, spot / 'tree')}\n", "do not name each other"),
            (spot / "more.txt", "x\n", "does not hold just"),
            (spot / TIDY.NOTE, None, "does not hold just"),
        ):
            old = file.read_bytes() if file.exists() else None
            file.unlink(missing_ok=True) if text is None else file.write_text(text)
            with self.subTest(file=file.name, text=text):
                self.stays(words)
            file.unlink(missing_ok=True) if old is None else file.write_bytes(old)
        for path in (spot / "tree", spot, self.hold):
            path.rename(away)
            path.symlink_to(away)
            with self.subTest(link=path.name):
                self.stays("has a symbolic link in it")
            path.unlink()
            away.rename(path)
        twin, clone, dot = self.gitdir.with_name("twin"), self.main.parent / "clone", spot / "tree/.git"
        git(self.main, "clone", "-q", str(self.main), str(clone))
        for other, mine, place in (  # why: a second record that names this tree
            (twin, self.gitdir, away),
            (clone / ".git/worktrees/topic", clone / ".git/worktrees/topic", spot / "tree"),
        ):
            shutil.copytree(self.gitdir, other)
            dot.write_text(f"gitdir: {mine}\n")
            (self.gitdir / "gitdir").write_text(f"{place}/.git\n")
            with self.subTest(record=other):
                self.stays("do not name each other")
            (self.gitdir / "gitdir").write_text(f"{dot}\n")
            shutil.rmtree(other)
        dot.write_text(f"gitdir: {self.gitdir}\n")
        outer = self.hold.parents[1] / ".git"
        outer.mkdir()
        self.stays("is inside the checkout")
        outer.rmdir()
        for why in ("process 9 uses it", "cannot tell if a process uses it"):
            with self.subTest(why), mock.patch.object(TIDY, "process_in", return_value=why):
                self.stays(why)
        with mock.patch.object(TIDY, "process_in", lambda *_: lock.write_text("late") and ""):
            self.assertRegex(self.prune()[1][0], "^kept .*lock is not the sweep's own")
        lock.write_text(own)
        with R.LOCKS.gate(self.main):
            self.stays("another sweep runs")
        with mock.patch.object(os, "rename", side_effect=OSError("no")):
            self.stays("no")
        self.assertEqual(self.prune(), (True, [f"deleted {self.said}"]))

    def test_the_next_run_finishes_a_deletion_that_stopped_at_any_point(self) -> None:
        spot, real, partly = self.hold_one(), shutil.rmtree, "partly deleted, the next run goes on: held worktree"

        def cut(path: Path) -> None:
            real(path) if path.name == held_prune.GONE else (path / ".git").unlink()
            raise OSError("cut")

        for stop, line in (
            (mock.patch.object(shutil, "rmtree", cut), f"{partly} {spot.name}: cut"),
            (mock.patch.object(Path, "unlink", side_effect=OSError("cut")), f"{partly} {spot.name}: cut"),
            (mock.patch.object(shutil, "rmtree", cut), f"kept held worktree {spot.name}: cut"),
        ):
            with stop:
                self.assertEqual(self.prune(), (not line.startswith(partly), [line]))
            self.assertNotIn(str(spot), git(self.main, "worktree", "list", "--porcelain"))
            self.assertEqual(self.prune(dry=True), (True, [f"would delete {self.said}"]))
        self.assertEqual(self.prune(), (True, [f"deleted {self.said}"]))
        self.assertEqual(self.held(), [])
        self.assertIn("agent/claude/topic", git(self.main, "branch", "--list", "agent/claude/topic"))


if __name__ == "__main__":
    unittest.main()
