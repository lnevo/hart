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
                self.merge(2)
                self.assertEqual(git(self.tree, "status", "--porcelain"), "")
                self.kept(f"changes: {name[:3]}")
                self.merge(25)
                self.kept("(?s:.*)it changed in the last 24 hours")
            subprocess.run(["rm", "-rf", str(self.tree / name / ".git")], check=True)


class InUseCase(HoldBase):
    """What the old sweep's callers named with --keep, for a clean merged tree and for one with changes."""

    def each(self, words: str) -> None:
        for dirty in (False, True):
            with self.subTest(dirty=dirty):
                self.dirty() if dirty else self.age()
                self.kept(words)

    def test_a_live_sessions_lock(self) -> None:
        self.lock(f"claude agent x (pid {os.getpid()})")
        self.each("locked .claude agent x")

    def test_a_live_session_behind_the_lane_lock(self) -> None:
        self.lock(f"hart: lane branch agent/claude/topic; was: claude agent x (pid {os.getpid()})")
        self.each("locked .hart: lane branch")

    @unittest.skipUnless(LSOF, "this host has no lsof")
    def test_a_process_with_its_folder_open(self) -> None:
        folder = self.put("a/b/x.txt", "x\n").parent
        git(self.tree, "add", "a/b/x.txt")
        self.publish("a folder")
        self.merge(25)
        with unittest.mock.patch.dict(os.environ, {"PATH": f"{self.main.parent / 'bin'}:{CRON}"}):
            busy = subprocess.Popen([sys.executable, "-c", "input()"], cwd=folder, stdin=subprocess.PIPE)
            try:
                with unittest.mock.patch.object(TIDY, "process_in", PROCESS_IN):
                    self.each(f"process {busy.pid} uses it|cannot tell if a process uses it")
            finally:
                busy.communicate(b"\n")

    def test_the_caller_stands_in_it(self) -> None:
        (self.tree / "inner").mkdir()
        for place in (self.tree, self.tree / "inner"):
            os.chdir(place)
            self.each("it is the current folder")


class ReportCase(HoldBase):
    def report(self, *more: str) -> dict:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(SHIP.main(["sweep", "--json", *more]), 0)
        return json.loads(out.getvalue())

    def entry(self, *more: str) -> tuple[str, str]:
        data = self.report(*more)
        self.assertIs(data["complete"], True)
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
            self.assertEqual(self.entry(), ("waiting", "busy"))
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
        self.assertEqual(self.entry(), ("waiting", "unknown"))

    def test_a_sweep_out_of_time_or_shut_out_is_not_complete(self) -> None:
        self.assertIs(self.report("--budget", "-1")["complete"], False)
        for line in ("left 3: out of time, the next sweep goes on", "held worktrees: not looked at (x)"):
            self.assertFalse(TIDY.complete(["kept topic: x", line]))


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
