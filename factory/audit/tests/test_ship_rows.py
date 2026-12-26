# why: the rows factory/ship_rows.py writes for the status and build-times pages, and ship_tidy.py's worktree removal

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

_spec = importlib.util.spec_from_file_location("hart_ship_rows_under_test", hartlib.root.REPO_ROOT / "factory/ship.py")
SHIP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SHIP)
ROWS, TIDY, MERGE = SHIP.ship_rows, SHIP.ship_tidy, SHIP.ship_merge
GH_FAKE = (
    f"#!{sys.executable}\nimport json, os, sys\n"
    "print(json.dumps(json.load(open(os.environ['GH_OUT'])).get(sys.argv[sys.argv.index('--state') + 1], [])))\n"
)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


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

    def test_a_ready_pr_with_no_job_row_adds_one_and_sets_it_done_later(self) -> None:
        jobs = self.root / "jobs.tsv"
        with unittest.mock.patch.dict(os.environ, {"HART_JOBS_FILE": str(jobs)}):
            SHIP.job_line(12, title="Add the thing")
            SHIP.job_line(12, "done")
        (row,) = [ln.split("\t") for ln in jobs.read_text().splitlines()]
        self.assertEqual((row[3], row[5], row[6]), ("done", "Add the thing", "12"))


class TidyCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.main, bare = root / "main", root / "origin.git"
        git(root, "init", "-q", "--bare", "-b", "main", str(bare))
        git(root, "clone", "-q", str(bare), str(self.main))
        for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
            git(self.main, "config", k, v)
        (self.main / "a.txt").write_text("one\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "base")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.tree = self.main / ".claude/worktrees/topic"
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/topic", str(self.tree), "origin/main")
        shim = root / "bin"
        shim.mkdir()
        (shim / "gh").write_text(GH_FAKE)
        (shim / "gh").chmod(0o755)
        self.out = root / "gh.out"
        self.gh({})
        env = {"PATH": f"{shim}:{os.environ['PATH']}", "GH_OUT": str(self.out)}
        patch = unittest.mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        busy = unittest.mock.patch.object(TIDY, "process_in", return_value="")
        busy.start()
        self.addCleanup(busy.stop)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.main)

    def gh(self, states: dict) -> None:
        head = git(self.tree, "rev-parse", "HEAD") if self.tree.exists() else ""
        merged = [{"headRefOid": head, **pr} for pr in states.get("merged", [])]
        self.out.write_text(json.dumps({**states, "merged": merged} if merged else states))

    def rm(self) -> str:
        return TIDY.rm(self.main, "topic")

    def test_warm_golden_starts_with_the_golden_gate_python(self) -> None:
        script = self.main / "factory/agent/golden_warm.py"
        script.parent.mkdir(parents=True)
        script.write_text("")
        with unittest.mock.patch.object(TIDY, "run", return_value="golden warm: started") as run:
            self.assertEqual(TIDY.warm_golden(self.main), "golden warm: started")
        run.assert_called_once_with(self.main, SHIP.GOLDEN_GATE[0], str(script), "start", timeout=120)
        self.assertNotEqual(SHIP.GOLDEN_GATE[0], "python3")

    def test_rm_refuses_an_open_pr(self) -> None:
        self.gh({"open": [{"number": 4}]})
        with self.assertRaisesRegex(SHIP.ShipError, "open PR #4"):
            self.rm()
        self.assertTrue(self.tree.exists())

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

    def test_sweep_removes_a_merged_clean_tree_and_keeps_a_locked_one(self) -> None:
        self.gh({"open": [{"number": 4}], "merged": [{"number": 4}]})
        git(self.main, "worktree", "lock", "--reason", "live", str(self.tree))
        (kept,) = TIDY.sweep(self.main)
        self.assertIn("kept topic: open PR #4", kept)
        self.gh({"merged": [{"number": 4}]})
        (line,) = TIDY.sweep(self.main)
        self.assertEqual(line, "kept topic: locked (live)")
        git(self.main, "worktree", "unlock", str(self.tree))
        (line,) = TIDY.sweep(self.main)
        self.assertEqual(line, "removed topic")
        self.assertFalse(self.tree.exists())

    def submodule(self) -> tuple[Path, Path]:
        rel = TIDY.SUBMODULES[0]
        root, bare = self.main.parent, self.main.parent / "sub.git"
        git(root, "init", "-q", "--bare", "-b", "main", str(bare))
        copies = (self.tree / rel, self.main / rel)
        for i, copy in enumerate(copies):
            git(root, "clone", "-q", str(bare), str(copy))
            for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
                git(copy, "config", k, v)
            if i == 0:
                (copy / "s.txt").write_text("s\n")
                git(copy, "add", "-A")
                git(copy, "commit", "-qm", "seed")
                git(copy, "push", "-q", "origin", "HEAD:main")
        git(copies[1], "fetch", "-q", "origin")
        return copies

    def test_a_submodule_with_changes_a_stash_or_an_unheld_commit_is_kept(self) -> None:
        inside, twin = self.submodule()
        tree = TIDY.Tree(self.tree, "agent/claude/topic", git(self.tree, "rev-parse", "HEAD"))
        self.assertEqual(TIDY.submodule_risk(self.main, tree), "")
        (inside / "s.txt").write_text("changed\n")
        self.assertIn("has changes", TIDY.submodule_risk(self.main, tree))
        with self.assertRaisesRegex(SHIP.ShipError, "has changes"):
            TIDY.remove(self.main, tree)
        git(inside, "stash", "-q")
        self.assertIn("has a stash", TIDY.submodule_risk(self.main, tree))
        git(inside, "stash", "drop", "-q")
        (inside / "t.txt").write_text("t\n")
        git(inside, "add", "-A")
        git(inside, "commit", "-qm", "local only")
        self.assertIn("that no remote or the main checkout's copy holds", TIDY.submodule_risk(self.main, tree))
        git(twin, "fetch", "-q", str(inside), "HEAD:refs/heads/saved")
        self.assertEqual(TIDY.submodule_risk(self.main, tree), "")
        self.assertTrue(self.tree.exists())

    def module(self, rel: str) -> Path:
        bare = self.main.parent / f"{Path(rel).name}.git"
        seed = git(self.main, "rev-parse", "HEAD")
        git(self.main, "init", "-q", "--bare", "-b", "main", str(bare))
        git(self.main, "push", "-q", str(bare), f"{seed}:refs/heads/main")
        git(self.tree, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(bare), rel)
        git(self.tree, "commit", "-qm", f"add {rel}")
        git(self.tree, "push", "-q", "origin", "HEAD:refs/heads/side")
        self.gh({"merged": [{"number": 4}]})
        return self.tree / rel

    def side_commit(self, sub: Path) -> str:
        new = git(sub, "commit-tree", "-p", "HEAD", "-m", "private", "HEAD^{tree}")
        git(sub, "update-ref", "refs/heads/side", new)
        return new

    def test_a_side_branch_in_the_plugin_submodule_keeps_the_tree(self) -> None:
        rel = TIDY.SUBMODULES[0]
        sub = self.module(rel)
        new = self.side_commit(sub)
        self.assertEqual(git(sub, "status", "--porcelain"), "")
        self.assertIn(f"kept topic: {rel} has commit {new[:12]}", TIDY.sweep(self.main)[0])
        self.assertEqual(git(sub, "rev-parse", "side"), new)
        git(sub, "push", "-q", "origin", "side")
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")
        self.assertFalse(self.tree.exists())

    def test_work_in_a_submodule_off_the_list_or_nested_in_one_keeps_the_tree(self) -> None:
        sub = self.module("external/other")
        self.side_commit(sub)
        self.assertIn("kept topic: external/other has commit", TIDY.sweep(self.main)[0])
        git(sub, "branch", "-qD", "side")
        (sub / "a.txt").write_text("stashed\n")
        git(sub, "stash", "-q")
        self.assertIn("kept topic: external/other has a stash", TIDY.sweep(self.main)[0])
        git(sub, "stash", "drop", "-q")
        (Path(git(sub, "rev-parse", "--absolute-git-dir")) / "info/exclude").write_text("*.out\n")
        for name, words in (("late.txt", "changes: "), ("late.out", "has gitignored files")):
            (sub / name).write_text("mine\n")
            self.assertIn(words, TIDY.sweep(self.main)[0])
            (sub / name).unlink()
        bare = str(self.main.parent / "other.git")
        git(sub, "-c", "protocol.file.allow=always", "submodule", "add", "-q", bare, "deep/inner")
        git(sub, "commit", "-qm", "inner")
        git(sub, "push", "-q", "origin", "HEAD:main")
        git(self.tree, "commit", "-qam", "bump")
        self.gh({"merged": [{"number": 4}]})
        self.side_commit(sub / "deep/inner")
        self.assertIn("kept topic: external/other/deep/inner has commit", TIDY.sweep(self.main)[0])
        git(sub / "deep/inner", "branch", "-qD", "side")
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")

    def test_a_deinitialized_or_broken_submodule_keeps_the_tree(self) -> None:
        sub = self.module("external/other")
        home = Path(git(sub, "rev-parse", "--absolute-git-dir"))
        new = self.side_commit(sub)
        git(self.tree, "submodule", "deinit", "-q", "external/other")
        said = "kept topic: submodule external/other is deinitialized or cannot be read"
        self.assertIn(said, TIDY.sweep(self.main)[0])
        self.assertEqual(git(self.main, f"--git-dir={home}", "rev-parse", "side"), new)
        (home / "HEAD").unlink()
        self.assertIn(said, TIDY.sweep(self.main)[0])

    def test_a_draft_is_kept_when_the_rescue_fails(self) -> None:
        git(self.main, "update-ref", "refs/rescue/agent", self.commit())
        (self.tree / "pr-body-x.md").write_text("body\n")
        with self.assertRaisesRegex(SHIP.ShipError, "could not be saved"):
            self.rm()
        self.assertEqual((self.tree / "pr-body-x.md").read_text(), "body\n")

    def test_a_slow_fetch_counts_in_the_budget(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        clock = [0.0]
        with (
            unittest.mock.patch.object(TIDY.time, "monotonic", lambda: clock[0]),
            self.before_git("fetch", act=lambda: clock.__setitem__(0, TIDY.BUDGET + 1)),
        ):
            self.assertEqual(TIDY.sweep(self.main), ["left 1: out of time, the next sweep goes on"])
        self.assertTrue(self.tree.exists())

    def test_a_half_done_removal_says_partly_removed_and_names_the_folder(self) -> None:
        (self.tree / "held").mkdir()
        (self.tree / "held/x.txt").write_text("x\n")
        git(self.tree, "add", "-A")
        self.commit()
        self.gh({"merged": [{"number": 4}]})
        self.lock("hart: lane branch agent/claude/topic")
        (self.tree / "held").chmod(0o555)
        self.addCleanup((self.tree / "held").chmod, 0o755)
        (line,) = TIDY.sweep(self.main)
        self.assertRegex(line, f"^partly removed topic: {self.tree} is no longer a worktree")
        self.assertNotIn("lock", line)
        self.assertTrue((self.tree / "held/x.txt").exists())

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

    def lock(self, reason: str) -> None:
        git(self.main, "worktree", "lock", "--reason", reason, str(self.tree))

    def test_the_lane_lock_does_not_keep_a_merged_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock("hart: lane branch agent/claude/topic")
        self.assertEqual(TIDY.sweep(self.main), ["removed topic"])

    def test_the_lane_lock_keeps_a_tree_when_its_was_part_names_a_live_pid(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock(f"hart: lane branch agent/claude/topic; was: claude agent x (pid {os.getpid()})")
        (line,) = TIDY.sweep(self.main)
        self.assertRegex(line, r"^kept topic: locked \(hart: lane branch")
        self.assertTrue(self.tree.exists())

    def test_the_lane_lock_with_a_dead_pid_in_its_was_part_does_not_keep_a_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock("hart: lane branch agent/claude/topic; was: claude agent x (pid 999999)")
        self.assertEqual(TIDY.sweep(self.main), ["removed topic (its session pid 999999 is gone)"])

    def old(self, path: Path) -> None:
        gitdir = Path(git(path, "rev-parse", "--absolute-git-dir"))
        for name in ("HEAD", "index"):
            os.utime(gitdir / name, (time.time() - 7 * 3600,) * 2)

    def test_a_dead_session_lock_removes_a_merged_tree_once_it_is_idle_and_says_so(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock("claude agent x (pid 999999)")
        (line,) = TIDY.sweep(self.main)
        self.assertIn("its session is gone but the worktree changed in the last hour", line)
        self.old(self.tree)
        self.assertEqual(TIDY.sweep(self.main), ["removed topic (its session pid 999999 is gone)"])

    def test_a_live_session_lock_and_a_lock_with_no_pid_keep_a_merged_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.old(self.tree)
        self.lock(f"claude agent x (pid {os.getpid()})")
        self.assertIn("kept topic: locked (claude agent x (pid", TIDY.sweep(self.main)[0])
        self.assertTrue(self.tree.exists())

    def test_a_released_lock_is_unlocked_and_a_held_one_is_never_forced(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock("hart: lane branch agent/claude/topic")
        calls: list[tuple] = []
        real = TIDY.git
        TIDY.git = lambda repo, *a: (calls.append(a), real(repo, *a))[1]
        self.addCleanup(setattr, TIDY, "git", real)
        TIDY.sweep(self.main)
        self.assertIn(("worktree", "unlock", str(self.tree)), calls)
        self.assertIn(("worktree", "remove", str(self.tree)), calls)
        self.assertFalse(self.tree.exists())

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

    def test_a_file_written_after_the_check_keeps_the_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        (self.main / ".git/info/exclude").write_text("*.out\n")
        for name, words in (("late.txt", "changes: ?? late.txt"), ("late.out", "gitignored files")):
            with self.subTest(name), self.after_the_check(lambda: (self.tree / name).write_text("mine\n")):
                self.assertIn(words, TIDY.sweep(self.main)[0])
                self.assertEqual((self.tree / name).read_text(), "mine\n")
                (self.tree / name).unlink()

    def test_a_commit_or_a_branch_switch_after_the_check_keeps_the_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        with self.after_the_check(lambda: git(self.tree, "checkout", "-q", "--detach")):
            self.assertIn("its HEAD moved after the check", TIDY.sweep(self.main)[0])
        git(self.tree, "checkout", "-q", "agent/claude/topic")
        with self.after_the_check(self.commit):
            self.assertIn("its HEAD moved after the check", TIDY.sweep(self.main)[0])
        self.assertTrue(self.tree.exists())

    def test_a_lock_taken_or_changed_after_the_check_keeps_the_tree_and_the_lock(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        with self.after_the_check(lambda: self.lock("claude agent new")):
            self.assertIn("its lock changed after the check", TIDY.sweep(self.main)[0])
        self.assertEqual(self.lock_text(), "claude agent new")
        git(self.main, "worktree", "unlock", str(self.tree))
        self.lock("hart: lane branch agent/claude/topic")
        with self.after_the_check(lambda: (git(self.main, "worktree", "unlock", str(self.tree)), self.lock("other"))):
            self.assertIn("its lock changed after the check", TIDY.sweep(self.main)[0])
        self.assertEqual(self.lock_text(), "other")

    def test_a_refused_removal_puts_the_released_lock_back(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock("hart: lane branch agent/claude/topic")
        with self.before_git("worktree", "remove", act=lambda: (self.tree / "late.txt").write_text("mine\n")):
            self.assertRegex(TIDY.sweep(self.main)[0], "^kept topic: topic is kept: .*modified or untracked files")
        self.assertEqual(self.lock_text(), "hart: lane branch agent/claude/topic")
        self.assertEqual((self.tree / "late.txt").read_text(), "mine\n")

    def test_a_lock_taken_just_before_the_removal_is_not_replaced(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.lock("hart: lane branch agent/claude/topic")
        with self.before_git("worktree", "remove", act=lambda: self.lock("claude agent new")):
            self.assertIn("its lock was not put back", TIDY.sweep(self.main)[0])
        self.assertEqual(self.lock_text(), "claude agent new")

    def test_a_tree_with_an_initialized_submodule_is_removed_and_one_with_late_work_is_kept(self) -> None:
        rel = TIDY.SUBMODULES[0]
        self.submodule()
        git(self.tree, "submodule", "add", "-q", str(self.main.parent / "sub.git"), rel)
        git(self.tree, "commit", "-qm", "submodule")
        self.gh({"merged": [{"number": 4}]})
        work = self.tree / rel / "late.txt"
        with self.after_the_check(lambda: work.write_text("mine\n")):
            self.assertIn(f"changes:  M {rel}", TIDY.sweep(self.main)[0])
        self.assertEqual(work.read_text(), "mine\n")
        work.unlink()
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")
        self.assertFalse(self.tree.exists())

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

    def test_rm_refuses_a_lane_lock_that_a_sweep_would_release(self) -> None:
        self.lock("hart: lane branch agent/claude/topic")
        with self.assertRaisesRegex(SHIP.ShipError, "locked"):
            self.rm()
        self.assertTrue(self.tree.exists())

    def test_a_tree_with_gitignored_files_is_kept_and_caches_mirrors_and_notes_are_not_counted(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        (self.main / ".git/info/exclude").write_text("*.secret\n__pycache__/\n.claude/progress/\n.cache/\nmedia\n")
        (self.tree / "__pycache__").mkdir()
        (self.tree / "__pycache__/x.pyc").write_text("x")
        (self.tree / ".cache").mkdir()
        (self.tree / ".cache/y").write_text("y")
        (self.tree / "media").symlink_to(self.main)
        (self.tree / ".claude/progress").mkdir(parents=True)
        (self.tree / ".claude/progress/n.md").write_text("n")
        (self.tree / "keep.secret").write_text("s")
        (line,) = TIDY.sweep(self.main)
        self.assertEqual(line, "kept topic: it has gitignored files that removal would delete: keep.secret")
        (self.tree / "keep.secret").unlink()
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")

    def test_a_gh_call_that_times_out_is_not_a_merge(self) -> None:
        with unittest.mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("gh", 1)):
            done = SHIP.gh(self.main, "pr", "list", "--state", "merged", check=False, timeout=1)
        self.assertEqual(done.returncode, 124)

    def test_a_tree_whose_head_is_not_in_the_merged_pr_is_not_merged(self) -> None:
        # why: a new worktree that reuses an old topic must not be swept because an earlier PR of that name merged
        other = git(self.main, "commit-tree", "-m", "other", "HEAD^{tree}")  # a commit this tree does not hold
        self.gh({"merged": [{"number": 4, "headRefOid": other}]})
        self.assertEqual(TIDY.sweep(self.main), ["worktree sweep: nothing merged to remove"])
        self.assertTrue(self.tree.exists())

    def test_a_pr_head_that_is_not_local_keeps_the_tree_with_a_line(self) -> None:
        self.gh({"merged": [{"number": 4, "headRefOid": "1" * 40}]})
        self.assertEqual(TIDY.sweep(self.main), ["kept topic: PR head not local"])
        self.assertTrue(self.tree.exists())

    def test_a_pr_head_missing_locally_is_fetched_once_and_then_judged(self) -> None:
        git(self.tree, "commit", "-q", "--allow-empty", "-m", "own")
        head = git(self.tree, "rev-parse", "HEAD")
        git(self.tree, "push", "-q", "origin", "HEAD:refs/heads/side")
        git(self.main, "update-ref", "-d", "refs/remotes/origin/side")
        git(self.main, "gc", "-q", "--prune=now")
        self.gh({"merged": [{"number": 4, "headRefOid": head}]})
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")

    def test_a_failed_fetch_is_one_line_and_the_sweep_goes_on(self) -> None:
        git(self.main, "remote", "set-url", "origin", str(self.main.parent / "nowhere.git"))
        self.assertEqual(TIDY.sweep(self.main), ["fetch failed, using last-fetched refs"])

    def test_untracked_pr_body_files_do_not_keep_a_tree_and_are_removed_with_it(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        (self.tree / "pr-body-x.md").write_text("body\n")
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")
        self.assertFalse(self.tree.exists())

    def test_an_untracked_file_that_is_not_a_pr_body_keeps_the_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        (self.tree / "pr-body-x.md").write_text("body\n")
        (self.tree / "notes.md").write_text("n\n")
        self.assertEqual(TIDY.sweep(self.main), ["kept topic: changes: ?? notes.md"])

    def test_untracked_work_keeps_a_tree_even_with_status_showuntrackedfiles_off(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        git(self.main, "config", "status.showUntrackedFiles", "no")
        (self.tree / "work.txt").write_text("mine\n")
        self.assertEqual(TIDY.sweep(self.main), ["kept topic: changes: ?? work.txt"])
        self.assertTrue((self.tree / "work.txt").exists())

    def test_a_pr_head_fetch_is_short_and_is_skipped_offline_or_past_the_budget(self) -> None:
        self.gh({"merged": [{"number": 4, "headRefOid": "1" * 40}]})
        calls: list[list] = []
        real = subprocess.run

        def spy(argv, *a, **kw):
            if argv[:3] == ["git", "fetch", "-q"] and "1" * 40 in argv:
                calls.append([argv, kw.get("timeout")])
            return real(argv, *a, **kw)

        with unittest.mock.patch.object(subprocess, "run", spy):
            TIDY.sweep(self.main)
            self.assertEqual([c[1] for c in calls], [TIDY.GH_TIMEOUT])
            calls.clear()
            with unittest.mock.patch.object(TIDY, "merged_at", wraps=TIDY.merged_at) as seen:
                TIDY.sweep(self.main, budget=-1)
                seen.assert_not_called()
            git(self.main, "remote", "set-url", "origin", str(self.main.parent / "nowhere.git"))
            self.assertEqual(
                TIDY.sweep(self.main), ["fetch failed, using last-fetched refs", "kept topic: PR head not local"]
            )
            self.assertEqual(calls, [])

    def test_a_regenerable_ignored_file_does_not_keep_a_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        (self.main / ".git/info/exclude").write_text("docs/INDEX.md\n")
        (self.tree / "docs").mkdir(exist_ok=True)
        (self.tree / "docs/INDEX.md").write_text("generated\n")
        self.assertRegex(TIDY.sweep(self.main)[0], "^removed topic")

    def test_unreadable_progress_or_lock_keeps_the_tree_with_a_reason(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        with unittest.mock.patch.object(TIDY.ship_locks, "unsaved", side_effect=OSError("denied")):
            (self.main / ".git/info/exclude").write_text("x.out\n")
            (self.tree / "x.out").write_text("x")
            self.assertIn("could not be read", TIDY.sweep(self.main)[0])
        (self.tree / "x.out").unlink()
        self.lock("hart: lane branch agent/claude/topic")
        with unittest.mock.patch.object(Path, "read_text", side_effect=OSError("denied")):
            self.assertIn("lock unreadable", TIDY.sweep(self.main)[0])

    def test_no_removal_starts_once_the_budget_ran_out_during_the_checks(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        clock = iter([0.0, 0.0, 99.0, 99.0, 99.0])
        with unittest.mock.patch.object(TIDY.time, "monotonic", lambda: next(clock, 99.0)):
            self.assertEqual(TIDY.sweep(self.main, budget=20), ["left 1: out of time, the next sweep goes on"])
        self.assertTrue(self.tree.exists())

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

    def test_a_failed_progress_copy_keeps_the_tree(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        with unittest.mock.patch.object(TIDY.ship_locks, "save_progress", side_effect=OSError("disk full")):
            (line,) = TIDY.sweep(self.main)
        self.assertIn("kept topic: topic is kept: its progress notes were not copied (disk full)", line)
        self.assertTrue(self.tree.exists())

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

    def test_a_tree_merged_inside_the_grace_waits_and_one_merged_long_ago_goes(self) -> None:
        now = datetime.now(timezone.utc)
        self.gh({"merged": [{"number": 4, "mergedAt": now.isoformat()}]})
        (line,) = TIDY.sweep(self.main)
        self.assertRegex(line, r"waiting topic: merged 0 minutes ago, the 30-minute grace")
        self.gh({"merged": [{"number": 4, "mergedAt": (now - timedelta(hours=1)).isoformat()}]})
        self.assertEqual(TIDY.sweep(self.main), ["removed topic"])

    def test_the_grace_applies_to_the_sweep_of_one_branch_too(self) -> None:
        self.gh({"merged": [{"number": 4, "mergedAt": datetime.now(timezone.utc).isoformat()}]})
        (line,) = TIDY.sweep(self.main, "agent/claude/topic")
        self.assertRegex(line, r"^waiting topic: merged 0 minutes ago")

    def test_a_sweep_out_of_time_says_how_many_it_left(self) -> None:
        self.gh({"merged": [{"number": 4}]})
        self.assertEqual(TIDY.sweep(self.main, budget=-1), ["left 1: out of time, the next sweep goes on"])
        self.assertTrue(self.tree.exists())

    def test_sweep_leaves_a_fresh_worktree_that_has_no_merged_pr(self) -> None:
        self.assertEqual(TIDY.sweep(self.main), ["worktree sweep: nothing merged to remove"])
        self.assertTrue(self.tree.exists())

    def test_a_lsof_that_errors_counts_as_a_process_in_the_folder(self) -> None:
        unittest.mock.patch.stopall()
        failed = subprocess.CompletedProcess([], 1, "", "lsof: WARNING: can't stat()")
        with unittest.mock.patch.object(subprocess, "run", return_value=failed):
            self.assertIn("cannot tell", TIDY.process_in(self.tree))

    def test_a_row_writer_that_fails_does_not_fail_the_run(self) -> None:
        with unittest.mock.patch.object(ROWS, "branch_of", side_effect=subprocess.TimeoutExpired("git", 30)):
            ROWS.ready_event(self.main, None)


if __name__ == "__main__":
    unittest.main()
