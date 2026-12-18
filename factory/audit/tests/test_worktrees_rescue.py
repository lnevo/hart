from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from worktrees_case import WT, sh  # noqa: E402
import worktree_git  # noqa: E402  (worktrees.py put its folder on sys.path)

BRANCH = "agent/claude/hk-x"


class GitHelpers(unittest.TestCase):
    def test_worktrees_raises_the_helpers_error_and_reads_a_missing_folder_as_clean(self) -> None:
        self.assertIs(WT.GitCommandError, worktree_git.GitCommandError)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(worktree_git.GitCommandError, r"git status failed in .*not a git repository"):
                worktree_git.git("status", cwd=tmp)
            self.assertTrue(worktree_git.is_dirty(tmp), "a folder git cannot read may hold work")
            self.assertFalse(worktree_git.is_dirty(tmp + "/gone"))
            self.assertIsNone(worktree_git.branch_head("agent/x", tmp))

    def test_ignored_files_unreadable_by_git_keep_the_worktree_and_a_missing_folder_has_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("git could not list its ignored files", worktree_git.ignored_why(tmp) or "")
            self.assertIsNone(worktree_git.ignored_why(tmp + "/gone"))


class Merged(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = os.path.realpath(tmp.name) + "/repo"
        os.makedirs(self.main)
        sh("git", "init", "-q", "-b", "main", self.main, cwd=tmp.name)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, ".gitignore").write_text("ignored.txt\n__pycache__/\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        self.wt = f"{self.main}/.claude/worktrees/hk-x"
        sh("git", "worktree", "add", "-q", "-b", BRANCH, self.wt, cwd=self.main)
        Path(self.wt, "f.txt").write_text("work\n")
        sh("git", "add", "f.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "work", cwd=self.wt)
        self.head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        sh("git", "merge", "-q", "--no-ff", "-m", "merge", BRANCH, cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=self.main)
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}))  # why: never the real event log

    def leave_changes(self, ago: timedelta = timedelta(hours=2)) -> None:
        stamp = (datetime.now(UTC) - ago).timestamp()
        Path(self.wt, "__pycache__").mkdir(exist_ok=True)
        for name, text in (
            ("f.txt", "work, edited after the merge"),
            ("new.txt", "untracked draft"),
            ("__pycache__/m.pyc", ""),  # why: a cache is ignored and disposable; ignored work keeps the worktree
        ):
            Path(self.wt, name).write_text(text + "\n")
            os.utime(Path(self.wt, name), (stamp, stamp))
        os.utime(self.wt, (stamp, stamp))

    def sweep(self, ago: timedelta, busy=None) -> tuple[list[str], list[dict]]:
        merged = (datetime.now(UTC) - ago).isoformat()
        prs = {BRANCH: [{"headRefOid": self.head, "mergedAt": merged}]}
        run = WT.SweepRun(False, [], None, WT.Clock(), busy or WT.Busy([]))
        with mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: prs):
            lines = WT.sweep_repo(self.main, WT.worktrees(self.main), run, WT.Scope("main"))
        return lines, run.report

    def rescue_ref(self) -> str:
        return sh("git", "for-each-ref", "--format=%(refname)", "refs/rescue/", cwd=self.main)


class Rescue(Merged):
    def test_a_day_after_the_merge_its_changes_are_saved_then_it_is_removed(self) -> None:
        self.leave_changes()
        lines, report = self.sweep(timedelta(hours=25))
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"removed {self.wt} ({BRANCH}, PR merged; its changes are saved to"))
        self.assertIn("refs/rescue/hk-x", lines[0])
        self.assertFalse(os.path.exists(self.wt))
        self.assertEqual(self.rescue_ref(), "refs/rescue/hk-x")
        self.assertEqual(sh("git", "show", "refs/rescue/hk-x:new.txt", cwd=self.main), "untracked draft")
        self.assertEqual(sh("git", "show", "refs/rescue/hk-x:f.txt", cwd=self.main), "work, edited after the merge")
        self.assertNotIn("__pycache__", sh("git", "ls-tree", "--name-only", "refs/rescue/hk-x", cwd=self.main))
        self.assertEqual(sh("git", "stash", "list", cwd=self.main), "", "the shared stash stack is not touched")
        patches = list(Path(self.main, ".claude/progress/archive").glob("rescue-hk-x-*.patch"))
        self.assertEqual(len(patches), 1)
        self.assertIn(str(patches[0]), lines[0])
        self.assertIn("+untracked draft", patches[0].read_text())
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("removed", "rescue")])

    def test_an_ignored_file_keeps_it_unsaved_because_the_rescue_leaves_ignored_files_out(self) -> None:
        Path(self.wt, "ignored.txt").write_text("local data\n")
        old = (datetime.now(UTC) - timedelta(hours=2)).timestamp()
        os.utime(Path(self.wt, "ignored.txt"), (old, old))  # why: the rescue would go ahead, but for this file
        self.leave_changes()
        lines, report = self.sweep(timedelta(days=2))
        self.assertTrue(Path(self.wt, "ignored.txt").exists())
        self.assertEqual(self.rescue_ref(), "")
        self.assertEqual(
            lines, [f"kept {self.wt} ({BRANCH}): it has gitignored files that removal would delete: ignored.txt"]
        )
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("kept", "ignored")])

    def test_a_regenerable_build_output_is_dropped_and_another_ignored_file_beside_it_keeps_it(self) -> None:
        Path(self.main, ".git/info/exclude").write_text("/docs/pipeline-map/index.html\n")
        Path(self.wt, "docs/pipeline-map").mkdir(parents=True)
        Path(self.wt, "docs/pipeline-map/index.html").write_text("built\n")
        Path(self.wt, "ignored.txt").write_text("local data\n")
        lines, _ = self.sweep(timedelta(days=2))
        self.assertEqual(
            lines, [f"kept {self.wt} ({BRANCH}): it has gitignored files that removal would delete: ignored.txt"]
        )
        Path(self.wt, "ignored.txt").unlink()
        lines, report = self.sweep(timedelta(days=2))
        self.assertFalse(os.path.exists(self.wt), lines)
        self.assertEqual([e["action"] for e in report], ["removed"])

    def test_a_missing_or_malformed_regenerable_list_keeps_it(self) -> None:
        Path(self.main, ".git/info/exclude").write_text("/docs/INDEX.md\n")
        Path(self.wt, "docs").mkdir()
        Path(self.wt, "docs/INDEX.md").write_text("built\n")
        bad = Path(self.main, "bad.csv")
        bad.write_text("path\ndocs/INDEX.md\n")
        for csv_path in (bad, Path(self.main, "gone.csv")):
            worktree_git.regenerable.cache_clear()
            with mock.patch.object(worktree_git, "REGENERABLE_CSV", csv_path):
                why = worktree_git.ignored_why(self.wt) or ""
            self.assertTrue(why.startswith("its ignored files could not be read:"), why)
        worktree_git.regenerable.cache_clear()
        self.assertIsNone(worktree_git.ignored_why(self.wt))

    def test_ignored_files_written_after_the_plan_keep_it_at_removal(self) -> None:
        self.leave_changes()
        real = WT.save_changes

        def save_then_write(tree, main):
            Path(self.wt, "ignored.txt").write_text("written during the sweep\n")
            return real(tree, main)

        with mock.patch.object(WT, "save_changes", save_then_write):
            lines, report = self.sweep(timedelta(days=2))
        self.assertTrue(Path(self.wt, "ignored.txt").exists())
        self.assertIn("it has gitignored files that removal would delete: ignored.txt", lines[0])
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("kept", "refused")])

    def test_an_unreadable_progress_folder_keeps_it_and_the_sweep_goes_on(self) -> None:
        Path(self.main, ".git/info/exclude").write_text("/.claude/progress/\n")
        progress = Path(self.wt, ".claude/progress")
        progress.mkdir(parents=True)
        Path(progress, "note.md").write_text("notes\n")
        progress.chmod(0)
        self.addCleanup(progress.chmod, 0o755)
        if os.access(progress, os.R_OK):
            self.skipTest("this user reads a mode-000 folder")
        lines, report = self.sweep(timedelta(days=2))
        self.assertTrue(progress.is_dir())
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"kept {self.wt} ({BRANCH}): its ignored files could not be read:"), lines)
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("kept", "ignored")])

    def test_a_folder_read_error_at_removal_keeps_it(self) -> None:
        with mock.patch.object(worktree_git, "ignored_files", side_effect=FileNotFoundError("gone mid-sweep")):
            self.assertEqual(worktree_git.ignored_why(self.wt), "its ignored files could not be read: gone mid-sweep")

    def test_a_taken_rescue_ref_gets_a_stamped_one(self) -> None:
        sh("git", "update-ref", "refs/rescue/hk-x", "HEAD", cwd=self.main)
        self.leave_changes()
        lines, _ = self.sweep(timedelta(days=2))
        self.assertIn("refs/rescue/hk-x-", lines[0])
        self.assertEqual(len(self.rescue_ref().splitlines()), 2)

    def test_a_refused_removal_is_not_saved_again_while_its_changes_stay_the_same(self) -> None:
        self.leave_changes()
        with mock.patch.object(
            WT, "submodule_risk", autospec=True, return_value="a submodule holds an unpushed commit"
        ):
            first, _ = self.sweep(timedelta(days=2))
            second, report = self.sweep(timedelta(days=2))
        self.assertTrue(os.path.isdir(self.wt))
        self.assertEqual(self.rescue_ref(), "refs/rescue/hk-x")
        patches = list(Path(self.main, ".claude/progress/archive").glob("rescue-hk-x-*.patch"))
        self.assertEqual(len(patches), 1)
        for lines in (first, second):
            self.assertIn(f"saved to refs/rescue/hk-x and {patches[0]}", lines[0])
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("kept", "refused")])
        Path(self.wt, "newer.txt").write_text("a later change\n")
        old = (datetime.now(UTC) - timedelta(hours=2)).timestamp()
        for touched in (Path(self.wt, "newer.txt"), Path(self.wt)):
            os.utime(touched, (old, old))
        with mock.patch.object(
            WT, "submodule_risk", autospec=True, return_value="a submodule holds an unpushed commit"
        ):
            third, _ = self.sweep(timedelta(days=2))
        self.assertIn("refs/rescue/hk-x-", third[0], "a new change is saved again, under a stamped ref")
        self.assertEqual(len(self.rescue_ref().splitlines()), 2)

    def test_the_time_spent_saving_counts_against_the_budget(self) -> None:
        self.leave_changes()
        clock = WT.Clock()
        time_spent: list[int] = []

        def slow_save(tree, main):
            time_spent.append(1)
            WT.time.sleep(0.05)
            return None, "saving failed"

        prs = {BRANCH: [{"headRefOid": self.head, "mergedAt": (datetime.now(UTC) - timedelta(days=2)).isoformat()}]}
        run = WT.SweepRun(False, [], 20.0, clock, WT.Busy([]))
        with (
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: prs),
            mock.patch.object(WT, "save_changes", slow_save),
        ):
            WT.sweep_repo(self.main, WT.worktrees(self.main), run, WT.Scope("main"))
        self.assertEqual(time_spent, [1])
        self.assertGreaterEqual(clock.removing, 0.05)

    def test_when_saving_fails_it_is_kept(self) -> None:
        self.leave_changes()
        Path(self.main, ".claude/progress").mkdir(parents=True)
        Path(self.main, ".claude/progress/archive").write_text("a file where the archive folder goes\n")
        lines, report = self.sweep(timedelta(days=2))
        self.assertTrue(os.path.isdir(self.wt))
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"kept {self.wt}: saving its uncommitted and untracked changes failed"))
        self.assertEqual(self.rescue_ref(), "")
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("kept", "rescue-failed")])

    def test_a_file_that_is_not_utf8_is_saved_byte_for_byte_then_it_is_removed(self) -> None:
        self.leave_changes()
        latin = Path(self.wt, "data.csv")
        latin.write_bytes(b"caf\xe9\n")
        old = (datetime.now(UTC) - timedelta(hours=2)).timestamp()
        for touched in (latin, Path(self.wt)):
            os.utime(touched, (old, old))
        lines, report = self.sweep(timedelta(days=2))
        self.assertFalse(os.path.exists(self.wt), lines)
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("removed", "rescue")])
        (patch,) = Path(self.main, ".claude/progress/archive").glob("rescue-hk-x-*.patch")
        self.assertIn(b"+caf\xe9\n", patch.read_bytes())
        shown = WT.worktree_rules._git_bytes("show", "refs/rescue/hk-x:data.csv", cwd=self.main)
        self.assertEqual(shown, b"caf\xe9\n")

    def test_a_failure_reading_git_keeps_that_worktree_and_the_sweep_goes_on(self) -> None:
        self.leave_changes()
        other = f"{self.main}/.claude/worktrees/hk-y"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/hk-y", other, self.head, cwd=self.main)
        real = WT.worktree_rules.subprocess.run

        def undecodable(cmd, **kw):
            if "diff" in cmd:
                raise UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid continuation byte")
            return real(cmd, **kw)

        merged = (datetime.now(UTC) - timedelta(days=2)).isoformat()
        prs = {
            BRANCH: [{"headRefOid": self.head, "mergedAt": merged}],
            "agent/claude/hk-y": [{"headRefOid": self.head, "mergedAt": merged}],
        }
        run = WT.SweepRun(False, [], None, WT.Clock(), WT.Busy([]))
        with (
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: prs),
            mock.patch.object(WT.worktree_rules.subprocess, "run", undecodable),
        ):
            lines = WT.sweep_repo(self.main, WT.worktrees(self.main), run, WT.Scope("main"))
        self.assertTrue(os.path.isdir(self.wt))
        self.assertFalse(os.path.exists(other), lines)
        kept = next(line for line in lines if line.startswith(f"kept {self.wt}:"))
        self.assertIn("saving its uncommitted and untracked changes failed: git diff:", kept)
        by_path = {Path(e["path"]).name: (e["action"], e["reason"]) for e in run.report}
        self.assertEqual(by_path, {"hk-x": ("kept", "rescue-failed"), "hk-y": ("removed", "merged")})

    def test_changes_made_after_the_save_keep_it(self) -> None:
        self.leave_changes()
        saved = WT.worktree_rules.Rescue("refs/rescue/hk-x", Path("/p"), WT.worktree_rules.working_tree(self.wt))
        Path(self.wt, "newer.txt").write_text("written after the save\n")
        self.assertEqual(WT.remove_saved(self.wt, self.main, saved), "changes appeared since they were saved")
        self.assertTrue(os.path.isdir(self.wt))

    def test_under_a_day_it_is_kept_with_the_merge_as_since(self) -> None:
        self.leave_changes()
        lines, report = self.sweep(timedelta(hours=3))
        self.assertTrue(os.path.isdir(self.wt))
        self.assertEqual(self.rescue_ref(), "")
        self.assertIn("24 hours after the merge they are saved to refs/rescue/", lines[0])
        (entry,) = report
        self.assertEqual((entry["action"], entry["reason"], entry["branch"]), ("kept", "dirty", BRANCH))
        since = datetime.fromisoformat(entry["since"])
        self.assertLess(abs(datetime.now(UTC) - timedelta(hours=3) - since), timedelta(minutes=1))

    def test_a_change_under_an_hour_old_keeps_it_unsaved(self) -> None:
        self.leave_changes(ago=timedelta(minutes=10))
        lines, _ = self.sweep(timedelta(days=3))
        self.assertTrue(os.path.isdir(self.wt))
        self.assertEqual(self.rescue_ref(), "")
        self.assertIn("not saved and removed while a change is under an hour old", lines[0])

    def test_a_live_sessions_lock_keeps_it(self) -> None:
        self.leave_changes()
        sh("git", "worktree", "lock", "--reason", f"claude session (pid {os.getpid()})", self.wt, cwd=self.main)
        lines, report = self.sweep(timedelta(days=3))
        self.assertTrue(os.path.isdir(self.wt))
        self.assertEqual(self.rescue_ref(), "")
        self.assertEqual(lines, [f"waiting {self.wt} ({BRANCH}): locked"])
        self.assertEqual([(e["action"], e["reason"]) for e in report], [("waiting", "locked")])

    def test_a_process_in_it_keeps_it_unsaved(self) -> None:
        self.leave_changes()
        lines, report = self.sweep(timedelta(days=3), WT.Busy([(4242, self.wt)], me=1))
        self.assertTrue(os.path.isdir(self.wt))
        self.assertEqual(self.rescue_ref(), "")
        self.assertIn("not saved and removed while in use: process 4242 runs in it", lines[0])
        self.assertEqual(report[0]["reason"], "dirty")


class StraysAndJson(Merged):
    def run_main(self, *args: str) -> str:
        out = io.StringIO()
        prs = {BRANCH: [{"headRefOid": self.head, "mergedAt": "2026-01-01T00:00:00Z"}]}
        with (
            mock.patch.object(WT, "ROOT", Path(self.main)),
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: prs),
            mock.patch.object(WT.shutil, "which", return_value="/usr/bin/gh"),
            mock.patch.object(WT, "submodule_repos", return_value=[]),
            mock.patch.object(WT.Busy, "scan", return_value=WT.Busy([])),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(WT.main(["sweep", *args]), 0)
        return out.getvalue()

    def make_strays(self) -> None:
        home = Path(self.main, ".claude/worktrees")
        (home / "le-l6-static.log").write_text("a log\n")
        (home / "old-copy").mkdir()
        (home / ".metadata_never_index").write_text("")

    def test_stray_entries_are_listed_kept_and_left_in_place(self) -> None:
        self.make_strays()
        lines = self.run_main("--dry-run").splitlines()
        home = f"{self.main}/.claude/worktrees"
        stray = [line for line in lines if "(stray)" in line]
        self.assertEqual(
            stray,
            [
                f"kept {home}/le-l6-static.log (stray): {WT.STRAY}",
                f"kept {home}/old-copy (stray): {WT.STRAY}",
            ],
        )
        self.assertTrue(Path(home, "le-l6-static.log").is_file() and Path(home, "old-copy").is_dir())

    def test_json_gives_every_entry_a_reason_code_and_since(self) -> None:
        self.make_strays()
        self.leave_changes()
        with mock.patch.object(WT.worktree_rules, "RESCUE_AFTER", timedelta(days=36500)):  # why: kept, not rescued
            data = json.loads(self.run_main("--json"))
        self.assertEqual(set(data), {"lines", "entries", "complete"})
        self.assertIs(data["complete"], True)
        self.assertEqual(len(data["lines"]), len(data["entries"]))
        for entry in data["entries"]:
            self.assertEqual(set(entry), {"action", "path", "branch", "reason", "since", "text"})
            self.assertIsNotNone(datetime.fromisoformat(entry["since"]).tzinfo, entry)
        by_path = {Path(e["path"]).name: (e["action"], e["reason"]) for e in data["entries"]}
        self.assertEqual(
            by_path, {"hk-x": ("kept", "dirty"), "le-l6-static.log": ("kept", "stray"), "old-copy": ("kept", "stray")}
        )
        merged = next(e for e in data["entries"] if e["reason"] == "dirty")
        self.assertEqual(merged["since"], "2026-01-01T00:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
