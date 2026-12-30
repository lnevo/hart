# why: the rows factory/ship_rows.py writes for the status and build-times pages, and ship_tidy.py's worktree removal

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from datetime import datetime, timedelta, UTC
from pathlib import Path

from repo_template import git_in as git, load_module, ship_repo

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SHIP = load_module("hart_ship_rows_under_test", hartlib.root.REPO_ROOT / "factory/ship.py")
ROWS, TIDY, MERGE = SHIP.ship_rows, SHIP.ship_tidy, SHIP.ship_merge
GH_FAKE = (
    '#!/bin/sh\nwhile [ "$1" != --state ]; do [ $# -gt 0 ] || exit 1; shift; done\n'
    '[ $# -gt 1 ] && [ -d "$GH_OUT" ] || exit 1\n'
    'if [ -f "$GH_OUT/$2" ]; then exec cat "$GH_OUT/$2"; fi\necho "[]"\n'
)


class RowsCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.log, self.events = self.root / "timings.tsv", self.root / "events"
        env = {"HART_STEP_TIMINGS_LOG": str(self.log), "HART_EVENTS_DIR": str(self.events), "HART_TIMINGS_HOST": "mac"}
        patch = unittest.mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "agent/claude/topic")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)

    def rows(self) -> list[list[str]]:
        return [ln.split("\t") for ln in self.log.read_text().splitlines()] if self.log.exists() else []

    def lines(self, name: str) -> list[dict]:
        return [json.loads(ln) for ln in (self.events / name).read_text().splitlines()]

    def day(self) -> str:
        return time.strftime("%Y-%m-%d")

    def test_row_1_a_passed_and_a_failed_run_each_write_a_ready_event(self) -> None:
        ROWS.begin_run()
        self.addCleanup(ROWS.end_run)
        ROWS.ready_event(self.repo, None)
        with ROWS.step("tests"):
            pass
        ROWS.ready_event(self.repo, SHIP.ShipError("golden said no\nmore"))
        first, second = self.lines(f"{self.day()}.jsonl")
        self.assertEqual((first["kind"], first["text"], first["exit"]), ("ready", "make ready passed", 0))
        self.assertEqual(first["branch"], "agent/claude/topic")
        self.assertEqual((second["exit"], second["step"], second["reason"]), (1, "tests", "golden said no"))
        self.assertEqual(second["text"], "make ready failed at tests")

    def test_row_1_events_off_writes_nothing(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}):
            ROWS.ready_event(self.repo, None)
        self.assertFalse(self.events.exists())

    def test_row_5_wt_created_row_has_the_topic(self) -> None:
        with ROWS.wt_row("my-topic"):
            pass
        (row,) = self.rows()
        self.assertEqual(row[1:3], ["wt", "created"])
        self.assertIn("topic=my-topic", row[10])

    def test_row_6_sub_steps_write_ready_step_rows_and_row_8_carries_the_run_id(self) -> None:
        ROWS.begin_run()
        self.addCleanup(ROWS.end_run)
        for name in ("public-text", "golden", "merge-main", "ux-changed-pages"):
            with ROWS.sub(name):
                pass
        rows = self.rows()
        self.assertEqual([r[2] for r in rows], ["public-text", "golden", "merge-main", "ux-changed-pages"])
        self.assertTrue(all(r[1] == "ready-step" and f"run={os.environ['HART_RUN_ID']}" in r[10] for r in rows))
        self.assertTrue(Path(os.environ["HART_RUN_WAITS"]).is_file())

    def test_row_8_end_run_clears_the_run(self) -> None:
        ROWS.begin_run()
        waits = os.environ["HART_RUN_WAITS"]
        ROWS.end_run()
        self.assertFalse(Path(waits).exists())
        self.assertNotIn("HART_RUN_ID", os.environ)

    def test_row_7_pr_row_counts_pushes_attempts_and_first_start(self) -> None:
        place = self.repo.name
        for _ in range(2):
            with ROWS.timing_rows.timed("ready", "start"):
                pass
        ROWS.pr_row(7, place)
        with ROWS.timing_rows.timed("ready", "pr"):
            pass
        ROWS.pr_row(7, place)
        with ROWS.timing_rows.timed("ready", "pr"):
            pass
        pr_rows = [r for r in self.rows() if r[2] == "pr"]
        first, second = (ROWS.timing_rows.detail_words(r) for r in pr_rows)
        self.assertEqual((first["pr"], first["attempt"], first["pushes"], first["retry"]), ("7", "2", "1", "1"))
        self.assertEqual(second["pushes"], "2")
        self.assertRegex(first["first"], r"^\d{4}-\d\d-\d\dT")

    def test_row_7_landed_row_reads_first_from_the_pr_row_and_keeps_the_land_columns(self) -> None:
        began = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600))
        ROWS.timing_rows.note("pr", detail=f"pr=9 attempt=1 pushes=1 first={began}")
        with ROWS.timing_rows.timed("ready", "pr"):
            pass
        ROWS.landed(9)
        row = self.rows()[-1]
        self.assertEqual((row[1], row[2], row[4]), ("land", "landed", "ok"))
        self.assertAlmostEqual(float(row[3]), 600, delta=5)
        self.assertEqual(ROWS.timing_rows.detail_words(row)["start"], began)

    def test_the_merge_event_carries_pr_commit_project_and_lane(self) -> None:
        ROWS.merge_event(3168, "a" * 40, "Lane: U-3168 of unowned\n\ntext")
        (line,) = self.lines(f"{self.day()}.jsonl")
        self.assertEqual((line["kind"], line["pr"], line["commit"]), ("merge", 3168, "a" * 40))
        self.assertEqual((line["project"], line["lane"]), ("unowned", "U-3168"))

    def test_the_main_red_notice_is_not_sent_twice_for_one_run(self) -> None:
        self.events.mkdir()
        (self.events / f"{self.day()}.jsonl").write_text(json.dumps({"kind": "notice", "key": "main-red:4"}) + "\n")
        self.assertTrue(ROWS.noticed("main-red:4"))
        self.assertFalse(ROWS.noticed("main-red:5"))


class TidyBase(unittest.TestCase):
    def setUp(self) -> None:
        root, self.main, self.tree = ship_repo(self, GH_FAKE, {})
        self.out = root / "gh.out"
        self.gh({})
        env = {"GH_OUT": str(self.out), "HART_JOBS_DIR": str(root / "jobs")}
        patch = unittest.mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        busy = unittest.mock.patch.object(TIDY, "process_in", return_value="")
        busy.start()
        self.addCleanup(busy.stop)
        os.chdir(self.main)

    def gh(self, states: dict) -> None:
        head = git(self.tree, "rev-parse", "HEAD") if self.tree.exists() else ""
        merged = [{"headRefOid": head, **pr} for pr in states.get("merged", [])]
        shutil.rmtree(self.out, ignore_errors=True)
        self.out.mkdir()
        for state, listed in ({**states, "merged": merged} if merged else states).items():
            (self.out / state).write_text(json.dumps(listed) + "\n")

    def rm(self) -> str:
        return TIDY.rm(self.main, "topic")

    def lock(self, reason: str) -> None:
        git(self.main, "worktree", "lock", "--reason", reason, str(self.tree))

    def after_the_check(self, act):
        real = TIDY.ship_locks.drop_leftovers
        return unittest.mock.patch.object(TIDY.ship_locks, "drop_leftovers", lambda path: (real(path), act())[0])

    def before_git(self, *words: str, act, skip: bool = False):
        real = TIDY.git

        def fake(repo: Path, *args: str) -> str:
            if args[: len(words)] != words:
                return real(repo, *args)
            act()
            return "" if skip else real(repo, *args)

        return unittest.mock.patch.object(TIDY, "git", fake)

    def lock_text(self) -> str:
        return (Path(git(self.tree, "rev-parse", "--absolute-git-dir")) / "locked").read_text().strip()

    def commit(self, message: str = "unpushed") -> str:
        git(self.tree, "commit", "-q", "--allow-empty", "-m", message)
        return git(self.tree, "rev-parse", "HEAD")


class TidyCase(TidyBase):
    def test_warm_golden_starts_with_the_golden_gate_python(self) -> None:
        script = self.main / "factory/agent/golden_warm.py"
        script.parent.mkdir(parents=True)
        script.write_text("")
        with unittest.mock.patch.object(TIDY, "run", return_value="golden warm: started") as run:
            self.assertEqual(TIDY.warm_golden(self.main), "golden warm: started")
        run.assert_called_once_with(self.main, SHIP.GOLDEN_GATE[0], str(script), "start", timeout=120)
        self.assertNotEqual(SHIP.GOLDEN_GATE[0], "python3")

    def test_rm_refuses_changes_a_lock_a_process_and_the_current_folder(self) -> None:
        (self.tree / "new.txt").write_text("x\n")
        with self.assertRaisesRegex(SHIP.ShipError, "changes"):
            self.rm()
        (self.tree / "new.txt").unlink()
        git(self.main, "worktree", "lock", "--reason", "live", str(self.tree))
        with self.assertRaisesRegex(SHIP.ShipError, "locked"):
            self.rm()
        git(self.main, "worktree", "unlock", str(self.tree))
        with unittest.mock.patch.object(TIDY, "process_in", return_value="process 9 uses it"):
            with self.assertRaisesRegex(SHIP.ShipError, "process 9"):
                self.rm()
        os.chdir(self.tree)
        with self.assertRaisesRegex(SHIP.ShipError, "current folder"):
            self.rm()

    def test_rm_refuses_the_main_checkout(self) -> None:
        with self.assertRaisesRegex(SHIP.ShipError, "not a worktree under"):
            TIDY.rm(self.main, str(self.main))

    def test_rm_saves_unpushed_commits_under_refs_rescue(self) -> None:
        (self.tree / "b.txt").write_text("b\n")
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "-qm", "unpushed")
        head = git(self.tree, "rev-parse", "HEAD")
        self.assertIn("saved as refs/rescue/agent/claude/topic", self.rm())
        self.assertEqual(git(self.main, "rev-parse", "refs/rescue/agent/claude/topic"), head)
        self.assertFalse(self.tree.exists())

    def test_a_branch_another_worktree_rebases_or_bisects_is_kept(self) -> None:
        other = self.main.parent / "other"
        ref = "agent/claude/topic"
        (self.tree / "a.txt").write_text("two\n")
        git(self.tree, "add", "-A")
        self.commit()
        self.commit("one more, so the bisect has a step")
        empty = git(self.main, "hash-object", "-w", "-t", "tree", "/dev/null")
        clash = git(self.main, "commit-tree", "-p", "HEAD", "-m", "clash", empty)
        for command in (("rebase", clash), ("bisect", "start", ref, "main")):
            with self.subTest(command[0]):
                git(self.main, "worktree", "add", "-q", "--force", str(other), ref)
                subprocess.run(["git", *command], cwd=other, capture_output=True)
                self.assertIn(f"branch {ref} kept: a rebase or bisect uses it", self.rm())
                self.assertTrue(git(self.main, "branch", "--list", ref))
                git(self.main, "worktree", "remove", "--force", str(other))
                git(self.main, "worktree", "add", "-q", str(self.tree), ref)

    def old(self, path: Path, hours: float = 7) -> None:
        gitdir = Path(git(path, "rev-parse", "--absolute-git-dir"))
        for name in ("HEAD", "index"):
            os.utime(gitdir / name, (time.time() - hours * 3600,) * 2)

    def test_the_later_of_head_and_index_says_when_a_tree_was_touched(self) -> None:
        gitdir = Path(git(self.tree, "rev-parse", "--absolute-git-dir"))
        for fresh in ("HEAD", "index"):
            self.old(self.tree)
            os.utime(gitdir / fresh)
            with self.subTest(fresh):
                self.assertLess(datetime.now(UTC) - TIDY.ship_locks.touched(gitdir), timedelta(minutes=5))

    def test_a_released_lock_is_unlocked_and_a_held_one_is_never_forced(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock("hart: lane branch agent/claude/topic")
        calls: list[tuple] = []
        real = TIDY.git
        TIDY.git = lambda repo, *a: (calls.append(a), real(repo, *a))[1]
        self.addCleanup(setattr, TIDY, "git", real)
        self.assertEqual(TIDY.sweep(self.main), ["removed topic"])
        self.assertIn(("worktree", "unlock", str(self.tree)), calls)
        self.assertIn(("worktree", "remove", str(self.tree)), calls)
        self.assertFalse(self.tree.exists())

    def test_a_commit_or_a_branch_switch_after_the_check_keeps_the_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        with self.after_the_check(lambda: git(self.tree, "checkout", "-q", "--detach")):
            self.assertIn("its HEAD moved after the check", TIDY.sweep(self.main)[0])
        git(self.tree, "checkout", "-q", "agent/claude/topic")
        with self.after_the_check(self.commit):
            self.assertIn("its HEAD moved after the check", TIDY.sweep(self.main)[0])
        self.assertTrue(self.tree.exists())

    def test_a_lock_taken_just_before_the_removal_is_not_replaced(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock("hart: lane branch agent/claude/topic")
        with self.before_git("worktree", "remove", act=lambda: self.lock("claude agent new")):
            self.assertIn("its lock was not put back", TIDY.sweep(self.main)[0])
        self.assertEqual(self.lock_text(), "claude agent new")

    def test_a_taken_rescue_ref_is_not_overwritten(self) -> None:
        base, head = git(self.main, "rev-parse", "HEAD"), self.commit()
        ref = "refs/rescue/agent/claude/topic"
        git(self.main, "update-ref", ref, base)
        self.assertRegex(self.rm(), rf"saved as {ref}-\d{{8}}-\d{{6}}$")
        self.assertEqual(git(self.main, "rev-parse", ref), base)
        self.assertIn(head, git(self.main, "for-each-ref", "--format=%(objectname)", f"{ref}-*"))

    def test_a_rescue_ref_that_already_holds_the_head_is_used(self) -> None:
        git(self.main, "update-ref", "refs/rescue/agent/claude/topic", self.commit())
        self.assertRegex(self.rm(), "saved as refs/rescue/agent/claude/topic$")

    def test_a_rescue_ref_that_cannot_be_written_or_read_back_keeps_the_tree(self) -> None:
        head = self.commit()
        git(self.main, "update-ref", "refs/rescue/agent", head)
        with self.assertRaisesRegex(SHIP.ShipError, "topic is kept: its unpushed commits could not be saved .*rescue"):
            self.rm()
        git(self.main, "update-ref", "-d", "refs/rescue/agent")
        with self.before_git("update-ref", act=lambda: None, skip=True):
            with self.assertRaisesRegex(SHIP.ShipError, "could not be saved .*does not hold"):
                self.rm()
        self.assertEqual(git(self.tree, "rev-parse", "agent/claude/topic"), head)

    def test_a_branch_that_moved_or_is_checked_out_elsewhere_is_kept_and_named(self) -> None:
        new = git(self.main, "commit-tree", "-p", "HEAD", "-m", "late", "HEAD^{tree}")
        ref = "refs/heads/agent/claude/topic"
        for command in (("worktree", "prune"), ("update-ref", "-d")):
            with self.subTest(command), self.before_git(*command, act=lambda: git(self.main, "update-ref", ref, new)):
                self.assertRegex(self.rm(), "^removed topic; branch agent/claude/topic kept: .+")
                self.assertEqual(git(self.main, "rev-parse", ref), new)
                git(self.main, "update-ref", ref, "main")
                git(self.main, "worktree", "add", "-q", str(self.tree), "agent/claude/topic")
        other = self.main.parent / "other"
        git(self.main, "worktree", "add", "-q", "--force", str(other), "agent/claude/topic")
        self.assertIn(f"kept: it is checked out in {other}", self.rm())

    def test_the_branch_goes_with_its_config(self) -> None:
        git(self.main, "config", "branch.agent/claude/topic.remote", "origin")
        self.assertEqual(self.rm(), "removed topic")
        self.assertEqual(git(self.main, "branch", "--list", "agent/claude/topic"), "")
        self.assertNotIn("claude/topic", git(self.main, "config", "--list", "--local"))

    def test_gitignored_files_go_with_the_tree_and_a_real_mirror_folder_keeps_it(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        (self.main / ".git/info/exclude").write_text("*.secret\n__pycache__/\n.claude/progress/\n.cache/\nmedia\n")
        (self.tree / "__pycache__").mkdir()
        (self.tree / "__pycache__/x.pyc").write_text("x")
        (self.tree / ".cache").mkdir()
        (self.tree / ".cache/y").write_text("y")
        (self.tree / "media").mkdir()
        (self.tree / "media/photo.jpg").write_text("mine")
        (self.tree / ".claude/progress").mkdir(parents=True)
        (self.tree / ".claude/progress/n.md").write_text("n")
        (self.tree / "keep.secret").write_text("s")
        (line,) = TIDY.sweep(self.main)
        self.assertEqual(line, "kept topic: its mirror media is a real folder, not a link to the main checkout's")
        shutil.rmtree(self.tree / "media")
        (self.tree / "media").symlink_to(self.main)
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")

    def test_a_pr_head_that_is_not_local_keeps_the_tree_with_a_line(self) -> None:
        self.gh({"merged": [{"number": 4, "headRefOid": "1" * 40}]})
        self.assertEqual(TIDY.sweep(self.main), ["waiting topic: PR head not local"])
        self.assertTrue(self.tree.exists())

    def test_a_pr_head_missing_locally_is_fetched_once_and_then_judged(self) -> None:
        git(self.tree, "commit", "-q", "--allow-empty", "-m", "own")
        head = git(self.tree, "rev-parse", "HEAD")
        git(self.tree, "push", "-q", "origin", "HEAD:refs/heads/side")
        git(self.main, "update-ref", "-d", "refs/remotes/origin/side")
        git(self.main, "gc", "-q", "--prune=now")
        self.gh({"merged": [{"number": 4, "headRefOid": head}]})
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")

    def test_untracked_work_keeps_a_tree_even_with_status_showuntrackedfiles_off(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        git(self.main, "config", "status.showUntrackedFiles", "no")
        (self.tree / "work.txt").write_text("mine\n")
        self.assertEqual(TIDY.sweep(self.main), ["kept topic: changes: ?? work.txt"])
        self.assertTrue((self.tree / "work.txt").exists())

    def test_a_tree_behind_the_merged_head_counts_as_merged_and_one_ahead_does_not(self) -> None:
        old = git(self.tree, "rev-parse", "HEAD")
        (self.tree / "b.txt").write_text("b\n")
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "-qm", "later")
        new = git(self.tree, "rev-parse", "HEAD")
        self.gh({"merged": [{"number": 4, "headRefOid": old}]})
        self.assertEqual(TIDY.sweep(self.main), ["worktree sweep: nothing merged to remove"])
        self.gh({"merged": [{"number": 4, "headRefOid": new}]})
        self.assertRegex(TIDY.sweep(self.main)[0], r"^removed topic; unpushed commits saved as")

    def test_progress_notes_are_copied_to_the_main_checkout_before_the_removal(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        (self.tree / ".claude/progress").mkdir(parents=True)
        (self.tree / ".claude/progress/p-topic.md").write_text("note\n")
        (self.main / ".git/info/exclude").write_text(".claude/progress/\n")  # why: the repo ignores progress notes
        self.assertIn("progress notes copied: p-topic.md", TIDY.sweep(self.main)[0])
        self.assertEqual((self.main / ".claude/progress/p-topic.md").read_text(), "note\n")
        self.assertFalse(self.tree.exists())

    def test_a_note_written_after_the_copy_keeps_the_tree_until_the_next_sweep(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        (self.main / ".git/info/exclude").write_text(".claude/progress/\n")
        note = self.tree / ".claude/progress/p-topic.md"
        note.parent.mkdir(parents=True)
        note.write_text("one\n")
        for act, name in ((lambda: note.write_text("two\n"), "p-topic-topic.md"),
                          (lambda: note.with_name("new.md").write_text("new\n"), "new.md")):  # fmt: skip
            with self.subTest(name), self.after_the_check(act):
                self.assertIn(
                    f"waiting topic: topic is kept: its notes changed after the check: {name}", TIDY.sweep(self.main)
                )
                self.assertTrue((self.main / ".claude/progress" / name).is_file())
        self.assertTrue(TIDY.sweep(self.main)[0].startswith("removed topic"))

    def test_an_idle_clean_tree_on_origin_main_with_no_pr_is_removed_and_says_why(self) -> None:
        self.assertEqual(TIDY.sweep(self.main), ["worktree sweep: nothing merged to remove"])
        self.old(self.tree)
        (line,) = TIDY.sweep(self.main)
        self.assertEqual(line, "removed topic (idle on origin/main with no PR for 6:00:00)")
        self.assertFalse(self.tree.exists())

    def test_an_idle_tree_with_an_open_pr_or_off_main_is_kept(self) -> None:
        self.old(self.tree)
        self.gh({"open": [{"number": 4}]})
        self.assertIn("open PR #4", TIDY.sweep(self.main)[0])
        self.gh({})
        (self.tree / "b.txt").write_text("b\n")
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "-qm", "own work")
        self.old(self.tree)
        self.assertEqual(TIDY.sweep(self.main), ["worktree sweep: nothing merged to remove"])

    def test_a_row_writer_that_fails_does_not_fail_the_run(self) -> None:
        with unittest.mock.patch.object(ROWS, "branch_of", side_effect=subprocess.TimeoutExpired("git", 30)):
            ROWS.ready_event(self.main, None)


if __name__ == "__main__":
    unittest.main()
