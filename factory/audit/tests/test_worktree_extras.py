"""factory/agent/worktrees.py: a merged worktree with commits after the merged head goes only when each of those
commits is already on origin/main, and kept lines say "kept" (needs a look) or "waiting" (clears by itself).

Temporary repos stand in for hart, origin/main is a local ref, and GitHub is a dict of merged PR heads."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses look the module up by name
    spec.loader.exec_module(mod)
    return mod


WT = _load("hart_worktrees_extras_test", ROOT / "factory/agent/worktrees.py")
mock.patch.object(WT, "PrSearch", return_value=mock.Mock(result=lambda: None)).start()  # why: GitHub is mocked
hartlib.root.use("factory/audit/tests")
from host_case import hermetic  # noqa: E402
from repo_template import RepoTemplate, forget_cached_git  # noqa: E402

MERGED_AT = "2026-01-01T12:00:00Z"


# Commits are dated long ago, so the grace period (counted from the merge or the last commit) has passed.
DATED = {**os.environ, "GIT_AUTHOR_DATE": "2026-01-01T12:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T12:00:00Z"}


def git(*args: str, cwd: str) -> str:
    return subprocess.run(
        ["git", "-C", cwd, *args], check=True, capture_output=True, text=True, env=DATED
    ).stdout.strip()


def commit_file(cwd: str, name: str) -> str:
    Path(cwd, name).write_text(f"{name}\n", encoding="utf-8")
    git("add", name, cwd=cwd)
    git("commit", "-q", "-m", name, cwd=cwd)
    return git("rev-parse", "HEAD", cwd=cwd)


class Extras(unittest.TestCase):
    """main has a worktree on agent/claude/x whose PR (one commit) was merged into main with a merge commit."""

    template: RepoTemplate

    @classmethod
    def setUpClass(cls) -> None:
        cls.template = RepoTemplate(cls.build)
        cls.addClassCleanup(cls.template.close)

    @staticmethod
    def build(base: Path) -> None:
        main, wt = f"{base}/repo", f"{base}/wt"
        os.makedirs(main)
        git("init", "-q", "-b", "main", cwd=main)
        git("config", "user.email", "t@example.invalid", cwd=main)
        git("config", "user.name", "t", cwd=main)
        git("commit", "-q", "--allow-empty", "-m", "init", cwd=main)
        git("worktree", "add", "-q", "-b", "agent/claude/x", wt, cwd=main)
        commit_file(wt, "a.txt")
        git("merge", "-q", "--no-ff", "agent/claude/x", "-m", "merge PR", cwd=main)
        git("update-ref", "refs/remotes/origin/main", "main", cwd=main)

    def setUp(self) -> None:
        hermetic(self)
        base = str(self.template.fresh())
        forget_cached_git(WT.worktree_git)
        self.main, self.wt = f"{base}/repo", f"{base}/wt"
        self.pr_head = git("rev-parse", "agent/claude/x", cwd=self.main)
        self.events = Path(base, "events")
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.events)}))

    def commit(self, cwd: str, name: str) -> str:
        return commit_file(cwd, name)

    def sync(self) -> None:
        git("update-ref", "refs/remotes/origin/main", "main", cwd=self.main)

    def tree(self) -> Any:  # a WT.Worktree; WT is loaded by path, so mypy cannot name it
        return next(t for t in WT.worktrees(self.main) if t.path == self.wt)

    def prs(self) -> list[dict]:
        return [{"headRefOid": self.pr_head, "mergedAt": MERGED_AT}]

    opened: frozenset[str] | None = frozenset()

    def sweep_lines(self, dry_run: bool = True, gh_down: bool = False) -> list[str]:
        by_branch = None if gh_down else {"agent/claude/x": self.prs()}
        with (
            mock.patch.object(WT, "ROOT", Path(self.main)),
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: by_branch),
            mock.patch.object(WT, "open_branches", lambda main, limit=1000: self.opened),
            mock.patch.object(WT.worktree_closed, "closed_by_branch", lambda main, limit=1000: None if gh_down else {}),
            mock.patch.object(WT.shutil, "which", lambda name: "/usr/bin/gh"),
        ):
            return WT.sweep(dry_run=dry_run)

    def test_a_later_commit_whose_patch_is_on_main_lets_it_go(self) -> None:
        extra = self.commit(self.wt, "b.txt")
        git("cherry-pick", extra, cwd=self.main)
        self.sync()
        self.assertEqual(WT.extras_on_base(self.main, self.pr_head, extra, "origin/main"), 0)
        self.assertIsNotNone(WT.merged_at(self.tree(), self.main, self.prs(), base="origin/main"))
        lines = self.sweep_lines(dry_run=False)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        self.assertFalse(os.path.exists(self.wt))

    def test_a_removal_logs_a_done_event_for_its_branch(self) -> None:
        lines = self.sweep_lines(dry_run=False)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        logged = [json.loads(line) for f in self.events.glob("*.jsonl") for line in f.read_text().splitlines()]
        self.assertEqual(
            [(e["kind"], e["branch"], e["status"], e["text"]) for e in logged],
            [("worktree", "agent/claude/x", "done", "removed wt")],
        )

    def test_a_kept_worktree_logs_nothing(self) -> None:
        self.commit(self.wt, "b.txt")
        self.sweep_lines(dry_run=False)
        self.assertFalse(self.events.exists())

    def test_a_later_commit_not_on_main_keeps_it_and_says_how_many(self) -> None:
        self.commit(self.wt, "b.txt")
        self.assertIsNone(WT.merged_at(self.tree(), self.main, self.prs(), base="origin/main"))
        lines = self.sweep_lines()
        self.assertEqual(
            lines,
            [
                f"kept {self.wt} (agent/claude/x): its PR is merged, but 1 commit(s) after the "
                "merged head are not on origin/main"
            ],
        )

    def test_a_branch_that_merged_main_back_after_the_pick_lets_it_go(self) -> None:
        extra = self.commit(self.wt, "b.txt")
        git("cherry-pick", extra, cwd=self.main)
        self.commit(self.main, "c.txt")
        self.sync()
        git("merge", "-q", "origin/main", "-m", "merge main back", cwd=self.wt)
        head = git("rev-parse", "HEAD", cwd=self.wt)
        self.assertEqual(WT.extras_on_base(self.main, self.pr_head, head, "origin/main"), 0)

    def test_a_merge_with_work_of_its_own_keeps_it(self) -> None:
        self.commit(self.main, "c.txt")
        self.sync()
        git("merge", "-q", "--no-commit", "origin/main", cwd=self.wt)
        Path(self.wt, "own.txt").write_text("own\n", encoding="utf-8")
        git("add", "own.txt", cwd=self.wt)
        git("commit", "-q", "-m", "merge main back, with a file of its own", cwd=self.wt)
        head = git("rev-parse", "HEAD", cwd=self.wt)
        self.assertEqual(WT.extras_on_base(self.main, self.pr_head, head, "origin/main"), 1)

    def test_a_pr_head_that_is_no_ancestor_counts_nothing(self) -> None:
        other = self.commit(self.main, "c.txt")
        self.assertIsNone(WT.extras_on_base(self.main, other, self.pr_head, "main"))

    def test_uncommitted_changes_keep_it_even_when_the_commits_are_on_main(self) -> None:
        extra = self.commit(self.wt, "b.txt")
        git("cherry-pick", extra, cwd=self.main)
        self.sync()
        Path(self.wt, "loose.txt").write_text("x\n", encoding="utf-8")
        with mock.patch.object(WT.worktree_rules, "RESCUE_AFTER", timedelta(days=3650)):  # why: before the rescue
            lines = self.sweep_lines(dry_run=False)
        self.assertTrue(lines[0].startswith("kept") and "uncommitted" in lines[0], lines)
        self.assertTrue(os.path.isdir(self.wt))

    def test_a_live_sessions_lock_is_waiting_not_kept(self) -> None:
        git("worktree", "lock", "--reason", f"claude agent agent-x (pid {os.getpid()})", self.wt, cwd=self.main)
        lines = self.sweep_lines(dry_run=False)
        self.assertEqual(lines, [f"waiting {self.wt} (agent/claude/x): locked"])
        self.assertTrue(os.path.isdir(self.wt))


class ReusedName(Extras):  # why: lane F38, a new worktree from main under a branch name whose old PR merged
    def reuse(self, commits: int) -> None:
        git("worktree", "remove", "-f", self.wt, cwd=self.main)
        git("branch", "-D", "agent/claude/x", cwd=self.main)
        git("worktree", "add", "-q", "-b", "agent/claude/x", self.wt, "main", cwd=self.main)
        for n in range(commits):
            self.commit(self.wt, f"new{n}.txt")

    def assert_kept(self, lines: list[str], text: str) -> None:
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(("kept", "waiting")), lines)
        self.assertIn(text, lines[0])
        self.assertNotIn("its PR is merged, but", lines[0])
        self.assertTrue(os.path.isdir(self.wt))

    def test_the_old_pr_does_not_own_a_worktree_made_from_main(self) -> None:
        self.reuse(4)
        head = git("rev-parse", "HEAD", cwd=self.wt)
        self.assertFalse(WT.worktree_git.pr_owns(self.main, self.pr_head, head))
        self.assertIsNone(WT.merged_at(self.tree(), self.main, self.prs(), base="origin/main"))

    def test_work_on_top_of_the_merged_head_is_still_its_own(self) -> None:
        later = self.commit(self.wt, "b.txt")
        self.assertTrue(WT.worktree_git.pr_owns(self.main, self.pr_head, later))
        self.commit(self.main, "c.txt")
        self.sync()
        git("merge", "-q", "origin/main", "-m", "merge main back", cwd=self.wt)
        self.assertTrue(WT.worktree_git.pr_owns(self.main, self.pr_head, git("rev-parse", "HEAD", cwd=self.wt)))

    def test_an_open_pr_on_the_reused_branch_keeps_it_as_open_work(self) -> None:
        self.opened = frozenset({"agent/claude/x"})
        self.reuse(4)
        self.assert_kept(self.sweep_lines(dry_run=False), "its PR is open")

    def test_an_open_pr_keeps_a_fresh_reused_worktree_with_no_commits_yet(self) -> None:
        self.opened = frozenset({"agent/claude/x"})
        self.reuse(0)  # why: before F38 its commit on main read as merged and the sweep removed it
        self.assert_kept(self.sweep_lines(dry_run=False), "its PR is open")

    def test_unpushed_commits_after_an_old_merge_are_kept(self) -> None:
        self.reuse(4)
        self.assert_kept(self.sweep_lines(dry_run=False), "earlier PR did not take this work")

    def test_a_gh_error_keeps_a_reused_worktree(self) -> None:
        self.opened = None
        self.reuse(4)
        self.assert_kept(self.sweep_lines(dry_run=False), "GitHub did not say")

    def test_a_gh_error_on_the_merged_list_keeps_a_merged_worktree(self) -> None:
        self.opened = None
        with mock.patch.object(WT, "merged_prs", lambda branch, main: None):
            lines = self.sweep_lines(dry_run=False, gh_down=True)
        self.assertFalse(any(line.startswith("removed") for line in lines), lines)
        self.assertTrue(os.path.isdir(self.wt))

    def test_the_plain_merged_case_is_still_removed(self) -> None:
        lines = self.sweep_lines(dry_run=False)
        self.assertTrue(lines and lines[0].startswith("removed"), lines)
        self.assertFalse(os.path.exists(self.wt))


class FanOut(unittest.TestCase):  # why: lane LE-14, a fan-out's local merges are on no remote after its lane landed
    def setUp(self) -> None:
        hermetic(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = os.path.realpath(tmp.name)
        self.main, self.wt, self.branch = f"{base}/repo", f"{base}/wf_t-1", "worktree-wf_t-1"
        os.makedirs(self.main)
        git("init", "-q", "-b", "main", cwd=self.main)
        git("config", "user.email", "t@example.invalid", cwd=self.main)
        git("config", "user.name", "t", cwd=self.main)
        commit_file(self.main, "shared.txt")
        git("branch", "agent/claude/l", cwd=self.main)
        git("worktree", "add", "-q", "-b", self.branch, self.wt, cwd=self.main)
        git("worktree", "add", "-q", f"{base}/lane", "agent/claude/l", cwd=self.main)
        self.lane = f"{base}/lane"
        commit_file(self.lane, "lane.txt")
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": f"{base}/events"}))

    def land_lane(self) -> None:
        git("merge", "-q", "--no-ff", "agent/claude/l", "-m", "merge lane PR", cwd=self.main)
        git("update-ref", "refs/remotes/origin/main", "main", cwd=self.main)

    def head(self) -> str:
        return git("rev-parse", "HEAD", cwd=self.wt)

    def sweep_lines(self) -> list[str]:
        git("worktree", "remove", "--force", self.lane, cwd=self.main)  # why: the lane's own worktree is not judged
        index = Path(WT.git_dir(self.wt), "index")
        idle = time.time() - 3 * 3600  # why: past a wf_ folder's idle limit (1 hour) and lane_truth.FRESH
        os.utime(index, (idle, idle))
        with (
            mock.patch.object(WT, "ROOT", Path(self.main)),
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: {}),
            mock.patch.object(WT, "open_branches", lambda main, limit=1000: frozenset()),
            mock.patch.object(WT.worktree_closed, "closed_by_branch", lambda main, limit=1000: {}),
            mock.patch.object(WT.shutil, "which", lambda name: "/usr/bin/gh"),
        ):
            return WT.sweep(dry_run=False)

    def assert_removed(self) -> None:
        lines = self.sweep_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"removed {self.wt} ({self.branch}, "), lines)
        self.assertFalse(os.path.exists(self.wt))
        self.assertIsNone(WT.branch_head(self.branch, self.main))

    def assert_kept(self, text: str) -> None:
        lines = self.sweep_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith((f"kept {self.wt}", f"waiting {self.wt}")), lines)
        self.assertIn(text, lines[0])
        self.assertTrue(os.path.isdir(self.wt))

    def test_a_local_merge_of_the_lane_goes_once_the_lane_landed(self) -> None:
        git("merge", "-q", "--no-ff", "agent/claude/l", "-m", "merge lane locally", cwd=self.wt)
        self.land_lane()
        self.assertFalse(WT.worktree_git.git_ok("merge-base", "--is-ancestor", self.head(), "main", cwd=self.main))
        self.assertTrue(WT.worktree_git.absorbed(self.main, self.head(), "origin/main"))
        self.assert_removed()

    def test_a_fix_the_lane_took_under_another_commit_goes(self) -> None:
        commit_file(self.wt, "fix.txt")
        Path(self.lane, "fix.txt").write_text("fix.txt\n", encoding="utf-8")
        Path(self.lane, "more.txt").write_text("more\n", encoding="utf-8")
        git("add", "fix.txt", "more.txt", cwd=self.lane)
        git("commit", "-q", "-m", "the lane's own fix, with more", cwd=self.lane)
        self.land_lane()
        self.assert_removed()

    def test_a_commit_main_lacks_keeps_it(self) -> None:
        commit_file(self.wt, "own.txt")
        self.land_lane()
        self.assertFalse(WT.worktree_git.absorbed(self.main, self.head(), "origin/main"))
        self.assert_kept("no PR yet, and commits not on origin/main")

    def test_a_merge_with_a_line_of_its_own_keeps_it(self) -> None:
        git("merge", "-q", "--no-ff", "--no-commit", "agent/claude/l", cwd=self.wt)
        Path(self.wt, "lane.txt").write_text("lane.txt\nown line\n", encoding="utf-8")
        git("add", "lane.txt", cwd=self.wt)
        git("commit", "-q", "-m", "merge lane, with a line of its own", cwd=self.wt)
        self.land_lane()
        self.assertFalse(WT.worktree_git.absorbed(self.main, self.head(), "origin/main"))
        self.assert_kept("no PR yet, and commits not on origin/main")

    def test_a_conflict_kept_on_both_sides_adds_nothing(self) -> None:
        for cwd, line in ((self.lane, "lane"), (self.main, "main")):
            Path(cwd, "shared.txt").write_text(f"shared.txt\n{line}\n", encoding="utf-8")
            git("commit", "-q", "-am", f"{line} line", cwd=cwd)
        git("update-ref", "refs/remotes/origin/main", "main", cwd=self.main)
        git("merge", "-q", "agent/claude/l", "-m", "merge lane locally", cwd=self.wt)
        both = "shared.txt\nlane\nmain\n"
        for cwd, other in ((self.wt, "origin/main"), (self.main, "agent/claude/l")):
            done = subprocess.run(["git", "-C", cwd, "merge", "-q", other], capture_output=True, env=DATED)
            self.assertNotEqual(done.returncode, 0)  # why: the conflict this test is about
            Path(cwd, "shared.txt").write_text(both, encoding="utf-8")
            git("commit", "-q", "-am", f"merge {other}, both lines", cwd=cwd)
        git("update-ref", "refs/remotes/origin/main", "main", cwd=self.main)
        self.assertTrue(WT.worktree_git.absorbed(self.main, self.head(), "origin/main"))
        self.assert_removed()

    def test_uncommitted_changes_keep_an_absorbed_fan_out(self) -> None:
        git("merge", "-q", "--no-ff", "agent/claude/l", "-m", "merge lane locally", cwd=self.wt)
        self.land_lane()
        Path(self.wt, "loose.txt").write_text("x\n", encoding="utf-8")
        self.assert_kept("uncommitted or untracked changes")

    def test_a_live_sessions_lock_keeps_an_absorbed_fan_out(self) -> None:
        git("merge", "-q", "--no-ff", "agent/claude/l", "-m", "merge lane locally", cwd=self.wt)
        self.land_lane()
        git("worktree", "lock", "--reason", f"claude agent wf_t-1 (pid {os.getpid()})", self.wt, cwd=self.main)
        self.assert_kept("locked")

    def test_an_absorbed_branch_with_no_pr_is_deleted_with_force(self) -> None:
        tree = WT.Worktree("/gone", "abc", "b", note=WT.worktree_rules.Note(WT.worktree_rules.NO_PR))
        self.addCleanup(WT.worktree_git.ABSORBED.discard, ("/repo", "abc"))
        with mock.patch.object(WT, "on_remote", return_value=False):
            self.assertEqual(WT.branch_delete_flag(tree, "/repo"), "-d")
            WT.worktree_git.ABSORBED.add(("/repo", "abc"))
            self.assertEqual(WT.branch_delete_flag(tree, "/repo"), "-D")


class DetachedWait(unittest.TestCase):
    def test_a_detached_worktree_waits_its_folders_idle_limit(self) -> None:
        self.assertEqual(WT.idle_limit("/r/.claude/worktrees/review-1787"), timedelta(hours=1))
        self.assertEqual(WT.idle_limit("/tmp/scratch/wt2"), timedelta(hours=6))
        self.assertIsInstance(WT.Waiting("locked"), str)


class NewChecksTheLane(unittest.TestCase):  # why: a lane events.append refuses would crash make wt after new()
    def test_a_lane_with_a_slash_stops_before_the_worktree(self) -> None:
        err = io.StringIO()
        with mock.patch.object(WT, "new") as made, mock.patch.object(WT, "record_new") as logged, redirect_stderr(err):
            self.assertEqual(WT.main(["new", "t", "--project", "code-sweep", "--lane", "S6/x"]), 1)
        made.assert_not_called()
        logged.assert_not_called()
        self.assertEqual(err.getvalue(), "error: lane must be a plain id such as P-L16 or S1b, not 'S6/x'\n")

    def test_a_plain_lane_makes_the_worktree(self) -> None:
        with (
            mock.patch.object(WT, "new", return_value="/x/t") as made,
            mock.patch.object(WT, "record_new") as logged,
            redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(WT.main(["new", "t", "--project", "code-sweep", "--lane", "S6"]), 0)
        made.assert_called_once_with("t", "claude")
        logged.assert_called_once_with("t", "agent/claude/t", "code-sweep", "S6", "")
        self.assertEqual(out.getvalue(), "/x/t\n")


if __name__ == "__main__":
    unittest.main()
