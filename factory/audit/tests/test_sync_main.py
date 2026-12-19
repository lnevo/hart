"""make sync-main (factory/agent/sync_main.py): merge origin/main into an agent worktree, leave conflicts to resolve.

Each test builds a bare origin, a main checkout and an agent worktree under its .claude/worktrees/ in a temp folder;
fetches and merges reach only that origin.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from repo_template import RepoTemplate  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


S = load(ROOT / "factory/agent/sync_main.py", "hart_sync_main_test")


def sh(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class SyncCase(unittest.TestCase):
    template: RepoTemplate

    @classmethod
    def setUpClass(cls) -> None:
        cls.template = RepoTemplate(cls.build)
        cls.addClassCleanup(cls.template.close)

    @classmethod
    def build(cls, tmp: Path) -> None:
        origin, main = tmp / "origin.git", tmp / "main"
        sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp)
        sh("git", "clone", "-q", str(origin), str(main), cwd=tmp)
        cls.configure(main)
        sh("git", "checkout", "-q", "-b", "main", cwd=main)
        (main / "a.txt").write_text("one\ntwo\nthree\n")
        (main / "b.txt").write_text("bee\n")
        sh("git", "add", "a.txt", "b.txt", cwd=main)
        sh("git", "commit", "-q", "-m", "init", cwd=main)
        sh("git", "push", "-q", "-u", "origin", "main", cwd=main)
        wt = main / ".claude/worktrees/topic"
        sh("git", "worktree", "add", "-q", "-b", "worktree-agent-abc", str(wt), "origin/main", cwd=main)
        cls.configure(wt)

    def setUp(self) -> None:
        self.tmp = self.template.fresh()
        self.main = self.tmp / "main"
        self.wt = self.main / ".claude/worktrees/topic"
        self.out: list[str] = []
        env = unittest.mock.patch.dict("os.environ", {"HART_EVENTS_DIR": str(self.tmp / "events")})
        env.start()
        self.addCleanup(env.stop)

    def friction(self) -> list[dict[str, Any]]:
        folder = self.tmp / "events" / "friction"
        return [json.loads(x) for f in folder.glob("*.jsonl") for x in f.read_text().splitlines()]

    @staticmethod
    def configure(repo: Path) -> None:
        sh("git", "config", "user.email", "t@example.invalid", cwd=repo)
        sh("git", "config", "user.name", "t", cwd=repo)

    @staticmethod
    def commit(repo: Path, name: str, text: str) -> None:
        (repo / name).write_text(text)
        sh("git", "commit", "-q", "-am", f"{repo.name}: {name}", cwd=repo)

    def main_commit(self, name: str, text: str) -> None:
        self.commit(self.main, name, text)
        sh("git", "push", "-q", "origin", "main", cwd=self.main)

    def sync(self, *argv: str, repo: Path | None = None) -> int:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = S.main(list(argv), repo=repo or self.wt, say=self.out.append)
        self.out.append(err.getvalue())
        return code

    def text(self) -> str:
        return "\n".join(self.out)

    def merging(self) -> bool:
        return S.merging(self.wt)

    def conflict(self) -> None:
        self.main_commit("a.txt", "one\nTWO main\nthree\n")
        self.commit(self.wt, "a.txt", "one\ntwo lane\nthree\n")


class SyncMain(SyncCase):
    def test_a_clean_merge_commits(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        self.commit(self.wt, "a.txt", "one\ntwo lane\nthree\n")
        self.assertEqual(self.sync(), 0, self.text())
        self.assertEqual((self.wt / "b.txt").read_text(), "bee main\n")
        parents = sh("git", "rev-list", "--parents", "-n", "1", "HEAD", cwd=self.wt).split()
        self.assertEqual(len(parents), 3)
        self.assertIn(sh("git", "rev-parse", "origin/main", cwd=self.wt), parents)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.wt), "")
        self.assertIn("merged origin/main", self.text())

    def test_up_to_date_says_so(self) -> None:
        self.assertEqual(self.sync(), 0)
        self.assertIn("nothing to merge", self.text())

    def test_a_conflict_stays_in_place_with_its_hunks(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        self.assertTrue(self.merging())
        self.assertIn("<<<<<<<", (self.wt / "a.txt").read_text())
        self.assertIn("a.txt: changed on both sides, 1 hunk(s) at lines 2-6", self.text())
        self.assertEqual(self.sync(), 2)  # a second plain run refuses the merge in progress
        self.assertIn("merge is in progress", self.text())
        got = self.friction()
        self.assertEqual([(e["kind"], e["sub"], e["tool"], e["ref"]) for e in got],
                         [("friction", "conflict", "sync-main", "origin/main")])  # fmt: skip

    def test_a_clean_merge_is_no_friction(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        self.assertEqual(self.sync(), 0, self.text())
        self.assertEqual(self.friction(), [])

    def test_continue_refuses_markers_then_stages_by_name_and_commits(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        (self.wt / "c.txt").write_text("untracked, not staged\n")
        self.assertEqual(self.sync("--continue"), 1)
        self.assertIn("markers are still in", self.text())
        self.assertTrue(self.merging())
        (self.wt / "a.txt").write_text("one\ntwo both\nthree\n")
        self.assertEqual(self.sync("--continue"), 0, self.text())
        self.assertFalse(self.merging())
        self.assertEqual(sh("git", "show", "HEAD:a.txt", cwd=self.wt), "one\ntwo both\nthree")
        self.assertEqual(len(sh("git", "rev-list", "--parents", "-n", "1", "HEAD", cwd=self.wt).split()), 3)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.wt), "?? c.txt")

    def test_continue_stages_a_file_resolved_by_deleting_it(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        sh("git", "rm", "-q", "b.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "drop b", cwd=self.wt)
        self.assertEqual(self.sync(), 1)
        self.assertIn("b.txt: deleted here, no conflict markers", self.text())
        (self.wt / "b.txt").unlink()
        self.assertEqual(self.sync("--continue"), 0, self.text())
        self.assertNotIn("b.txt", sh("git", "ls-files", cwd=self.wt))

    def test_abort_restores_the_branch(self) -> None:
        self.conflict()
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        self.assertEqual(self.sync(), 1)
        self.assertEqual(self.sync("--abort"), 0)
        self.assertFalse(self.merging())
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.wt), head)
        self.assertEqual((self.wt / "a.txt").read_text(), "one\ntwo lane\nthree\n")

    def test_continue_and_abort_need_a_merge(self) -> None:
        self.assertEqual(self.sync("--continue"), 2)
        self.assertEqual(self.sync("--abort"), 2)
        self.assertIn("no merge in progress", self.text())

    def test_refuses_the_main_checkout_and_main(self) -> None:
        self.assertEqual(self.sync(repo=self.main), 2)
        self.assertIn("main checkout", self.text())
        other = self.main / ".claude/worktrees/on-main"
        sh("git", "checkout", "-q", "--detach", cwd=self.main)
        sh("git", "worktree", "add", "-q", str(other), "main", cwd=self.main)
        self.assertEqual(self.sync(repo=other), 2)
        self.assertIn("the branch is main", self.text())
        elsewhere = self.tmp / "elsewhere"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/x", str(elsewhere), "origin/main", cwd=self.main)
        self.assertEqual(self.sync(repo=elsewhere), 2)
        self.assertIn("is not an agent worktree", self.text())

    def test_an_unrelated_local_edit_survives_the_merge(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        (self.wt / "a.txt").write_text("unfinished\n")
        self.assertEqual(self.sync(), 0, self.text())
        self.assertEqual((self.wt / "b.txt").read_text(), "bee main\n")
        self.assertEqual((self.wt / "a.txt").read_text(), "unfinished\n")
        self.assertEqual(sh("git", "show", "HEAD:a.txt", cwd=self.wt), "one\ntwo\nthree")

    def test_git_refuses_a_merge_that_would_overwrite_a_local_edit(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        (self.wt / "b.txt").write_text("unfinished\n")
        self.assertEqual(self.sync(), 2)
        self.assertIn("would be overwritten by merge", self.text())
        self.assertFalse(self.merging())
        self.assertEqual((self.wt / "b.txt").read_text(), "unfinished\n")

    def test_a_resolved_file_may_hold_a_seven_equals_line(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        (self.wt / "a.txt").write_text("Title\n=======\none\ntwo both\nthree\n")
        self.assertEqual(self.sync("--continue"), 0, self.text())
        self.assertFalse(self.merging())

    def unmerged(self) -> str:
        """The paths git still holds as unmerged: --continue staged none of them."""
        entries = sh("git", "ls-files", "-u", cwd=self.wt).splitlines()
        return " ".join(sorted({e.split("\t")[1] for e in entries}))

    def delete_conflict(self) -> None:
        """b.txt deleted here and changed on main: git leaves main's copy in place, with no markers."""
        self.main_commit("b.txt", "bee main\n")
        sh("git", "rm", "-q", "b.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "drop b", cwd=self.wt)
        self.assertEqual(self.sync(), 1)
        self.assertTrue((self.wt / "b.txt").is_file())

    def test_continue_refuses_a_markerless_file_left_as_the_merge_left_it(self) -> None:
        self.delete_conflict()
        self.assertEqual(self.sync("--continue"), 1)
        self.assertIn("b.txt: deleted here, unchanged since the merge stopped", self.text())
        self.assertTrue(self.merging())
        self.assertEqual(self.unmerged(), "b.txt")  # nothing staged on a refusal
        (self.wt / "b.txt").write_text("bee both\n")
        self.assertEqual(self.sync("--continue"), 0, self.text())
        self.assertEqual(sh("git", "show", "HEAD:b.txt", cwd=self.wt), "bee both")
        self.assertFalse(S.record_path(self.wt).exists())

    def test_keep_stages_a_markerless_file_as_it_is(self) -> None:
        self.delete_conflict()
        self.assertEqual(self.sync("--continue", "--keep", "a.txt"), 2)
        self.assertIn("--keep names a file that is not conflicted: a.txt", self.text())
        self.assertEqual(self.sync("--continue", "--keep", "b.txt"), 0, self.text())
        self.assertEqual(sh("git", "show", "HEAD:b.txt", cwd=self.wt), "bee main")

    def test_keep_never_passes_markers(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        self.assertEqual(self.sync("--continue", "--keep", "a.txt"), 1)
        self.assertIn("a.txt: conflict markers are still in it", self.text())
        self.assertEqual(self.unmerged(), "a.txt")

    def test_a_diff3_base_marker_is_a_leftover(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        (self.wt / "a.txt").write_text("one\n||||||| base\ntwo\nthree\n")
        self.assertEqual(self.sync("--continue"), 1)
        self.assertIn("a.txt: conflict markers are still in it", self.text())

    def test_without_a_record_a_markerless_file_needs_keep(self) -> None:
        self.delete_conflict()
        (self.wt / "b.txt").write_text("bee both\n")
        S.record_path(self.wt).unlink()  # as after a merge this script did not start
        self.assertEqual(self.sync("--continue"), 1)
        self.assertIn("b.txt: deleted here, no record of how the merge left it", self.text())
        self.assertEqual(self.sync("--continue", "--keep", "b.txt"), 0, self.text())

    def test_abort_drops_the_record(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        self.assertTrue(S.record_path(self.wt).is_file())
        self.assertEqual(self.sync("--abort"), 0)
        self.assertFalse(S.record_path(self.wt).exists())

    def test_a_file_deleted_on_both_sides_needs_no_keep(self) -> None:
        """A rename on each side leaves the old name DD (absent) and each new name present as its side left it."""
        sh("git", "mv", "b.txt", "main.txt", cwd=self.main)
        sh("git", "commit", "-q", "-m", "rename b", cwd=self.main)
        sh("git", "push", "-q", "origin", "main", cwd=self.main)
        sh("git", "mv", "b.txt", "lane.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "rename b", cwd=self.wt)
        self.assertEqual(self.sync(), 1)
        self.assertIn("b.txt: deleted on both sides", self.text())
        self.out.clear()
        self.assertEqual(self.sync("--continue"), 1)
        self.assertNotIn("  b.txt:", self.text())
        self.assertEqual(self.sync("--continue", "--keep", "main.txt", "--keep", "lane.txt"), 0, self.text())
        self.assertNotIn("b.txt", sh("git", "ls-files", cwd=self.wt).split())

    def test_a_path_with_a_space_is_named_to_the_script(self) -> None:
        (self.main / "b c.txt").write_text("x\n")
        sh("git", "add", "b c.txt", cwd=self.main)
        sh("git", "commit", "-q", "-m", "add b c", cwd=self.main)
        sh("git", "push", "-q", "origin", "main", cwd=self.main)
        sh("git", "fetch", "-q", "origin", cwd=self.wt)
        sh("git", "reset", "-q", "--hard", "origin/main", cwd=self.wt)
        self.main_commit("b c.txt", "x main\n")
        sh("git", "rm", "-q", "b c.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "drop b c", cwd=self.wt)
        self.assertEqual(self.sync(), 1)
        self.assertEqual(self.sync("--continue"), 1)
        self.assertIn("pass python3 factory/agent/sync_main.py --continue --keep 'b c.txt' once", self.text())
        self.assertEqual(self.sync("--continue", "--keep", "b c.txt"), 0, self.text())

    def test_a_failed_record_write_still_lists_the_conflicts(self) -> None:
        self.conflict()
        with unittest.mock.patch.object(S, "record", side_effect=S.SyncError("cannot use the record: disk full")):
            self.assertEqual(self.sync(), 2)
        self.assertIn("a.txt: changed on both sides, 1 hunk(s) at lines 2-6", self.text())
        self.assertIn("cannot use the record: disk full", self.text())

    def test_a_bare_seven_pipe_row_is_content(self) -> None:
        self.conflict()
        self.assertEqual(self.sync(), 1)
        (self.wt / "a.txt").write_text("one\n|||||||\ntwo both\nthree\n")
        self.assertEqual(self.sync("--continue"), 0, self.text())

    def test_a_new_run_drops_a_stale_record(self) -> None:
        S.record_path(self.wt).write_text('{"merge_head": "old", "files": {}}')
        self.main_commit("b.txt", "bee main\n")
        self.assertEqual(self.sync(), 0, self.text())
        self.assertFalse(S.record_path(self.wt).exists())

    def test_keep_needs_continue(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            S.main(["--keep", "a.txt"], repo=self.wt, say=self.out.append)

    def test_the_make_target_runs_the_script(self) -> None:
        out = subprocess.run(["make", "-n", "sync-main", "CONTINUE=1"], cwd=ROOT, capture_output=True, text=True)
        self.assertIn("factory/agent/sync_main.py --continue", out.stdout)
        out = subprocess.run(
            ["make", "-n", "sync-main", "CONTINUE=1", "KEEP=x/a.txt b.txt"], cwd=ROOT, capture_output=True, text=True
        )
        self.assertIn("--continue  --keep 'x/a.txt' --keep 'b.txt'", out.stdout)
        out = subprocess.run(
            ["make", "-n", "sync-main", "CONTINUE=1", "KEEP=it's.txt"], cwd=ROOT, capture_output=True, text=True
        )
        self.assertIn("--keep 'it'\"'\"'s.txt'", out.stdout)
        out = subprocess.run(["make", "-n", "sync-main", "PR=12"], cwd=ROOT, capture_output=True, text=True)
        self.assertIn("--pr '12'", out.stdout)


class SyncPr(SyncCase):
    HEAD = "agent/claude/lane"

    @classmethod
    def build(cls, tmp: Path) -> None:
        super().build(tmp)
        main = tmp / "main"
        sh("git", "checkout", "-q", "-b", cls.HEAD, "origin/main", cwd=main)
        cls.commit(main, "b.txt", "bee lane\n")
        sh("git", "push", "-q", "origin", cls.HEAD, cwd=main)
        sh("git", "checkout", "-q", "main", cwd=main)

    def setUp(self) -> None:
        super().setUp()
        self.view = {"state": "OPEN", "headRefName": self.HEAD, "isCrossRepository": False}
        patcher = unittest.mock.patch.object(S, "gh_run", self.fake_view)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_view(self, top: Path, args: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 0, json.dumps(self.view), "")

    def test_the_pr_branch_is_merged_and_main_is_not(self) -> None:
        self.main_commit("a.txt", "one main\ntwo\nthree\n")
        self.assertEqual(self.sync("--pr", "12"), 0, self.text())
        self.assertEqual((self.wt / "b.txt").read_text(), "bee lane\n")
        self.assertEqual((self.wt / "a.txt").read_text(), "one\ntwo\nthree\n")
        self.assertIn(f"merged origin/{self.HEAD}", self.text())
        self.assertIn("make ready PR=12", self.text())
        self.assertEqual(sh("git", "branch", "--show-current", cwd=self.wt), "worktree-agent-abc")

    def test_a_closed_pr_a_fork_or_a_branch_not_agent_claude_is_refused(self) -> None:
        for change in ({"state": "MERGED"}, {"isCrossRepository": True}, {"headRefName": "feature/x"}):
            with self.subTest(change=change):
                self.view = {"state": "OPEN", "headRefName": self.HEAD, "isCrossRepository": False, **change}
                self.assertEqual(self.sync("--pr", "12"), 2)
                self.assertIn("only an open agent/claude/* PR", self.text())
        self.assertEqual(
            sh("git", "rev-parse", "HEAD", cwd=self.wt), sh("git", "rev-parse", "origin/main", cwd=self.wt)
        )

    def test_after_a_conflict_continue_points_back_to_the_pr(self) -> None:
        self.main_commit("b.txt", "bee main\n")
        self.assertEqual(self.sync(), 0, self.text())
        self.assertEqual(self.sync("--pr", "12"), 1, self.text())
        self.assertIn("make ready PR=12", self.text())
        (self.wt / "b.txt").write_text("bee both\n")
        self.out.clear()
        self.assertEqual(self.sync("--continue"), 0, self.text())
        self.assertIn("make ready PR=12", self.text())
        self.assertFalse(S.pr_path(self.wt).exists())

    def test_a_branch_holding_another_prs_commit_is_refused_naming_the_folder_with_the_pr_branch(self) -> None:
        self.commit(self.wt, "a.txt", "other lane\n")
        before = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        home = self.main / ".claude/worktrees/lane"
        sh("git", "worktree", "add", "-q", str(home), self.HEAD, cwd=self.main)
        self.assertEqual(self.sync("--pr", "12"), 2, self.text())
        self.assertIn("worktree-agent-abc holds 1 commit(s) on neither main nor PR #12", self.text())
        self.assertIn("topic: a.txt", self.text())
        self.assertIn(f"{self.HEAD} is checked out in {home.resolve()}", self.text())
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.wt), before)
        self.assertFalse(self.merging())

    def test_the_pr_branch_itself_with_an_unpushed_commit_syncs(self) -> None:
        home = self.main / ".claude/worktrees/lane"
        sh("git", "worktree", "add", "-q", str(home), self.HEAD, cwd=self.main)
        self.configure(home)
        self.commit(home, "a.txt", "one\ntwo\nthree lane\n")
        self.assertEqual(self.sync("--pr", "12", repo=home), 0, self.text())

    def test_a_second_sync_after_the_fix_commit_passes(self) -> None:
        self.assertEqual(self.sync("--pr", "12"), 0, self.text())
        self.commit(self.wt, "a.txt", "one\ntwo fixed\nthree\n")
        sh("git", "checkout", "-q", self.HEAD, cwd=self.main)
        self.commit(self.main, "b.txt", "bee lane again\n")
        sh("git", "push", "-q", "origin", self.HEAD, cwd=self.main)
        sh("git", "checkout", "-q", "main", cwd=self.main)
        self.out.clear()
        self.assertEqual(self.sync("--pr", "12"), 0, self.text())
        self.assertEqual((self.wt / "a.txt").read_text(), "one\ntwo fixed\nthree\n")

    def test_a_folder_synced_to_one_pr_refuses_another_after_a_later_commit(self) -> None:
        self.assertEqual(self.sync("--pr", "12"), 0, self.text())
        self.commit(self.wt, "a.txt", "one\ntwo\nthree other task\n")
        before = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        self.out.clear()
        self.assertEqual(self.sync("--pr", "13"), 2, self.text())
        self.assertIn("this folder continues PR #12", self.text())
        self.assertIn("so make ready PR=13 would carry them", self.text())
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.wt), before)

    def test_once_the_bound_pr_is_on_main_another_pr_syncs(self) -> None:
        self.assertEqual(self.sync("--pr", "12"), 0, self.text())
        sh("git", "push", "-q", "origin", f"{self.HEAD}:main", cwd=self.main)
        self.out.clear()
        self.assertEqual(self.sync("--pr", "13"), 0, self.text())

    def test_pr_does_not_go_with_continue_or_abort(self) -> None:
        for step in ("--continue", "--abort"):
            with self.subTest(step=step), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                S.main(["--pr", "12", step], repo=self.wt, say=self.out.append)


if __name__ == "__main__":
    unittest.main()
