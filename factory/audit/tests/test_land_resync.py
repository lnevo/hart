"""make land's resync (wiki/decisions/ADR-042-strict-off-main-push-run-watched.md, 2026-12-11 amendment)."""

from __future__ import annotations

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from land_case import HEAD, LAND, NEW_HEAD, FakeGitHub  # noqa: E402
from ready_case import BRANCH, ReadyCase, sh  # noqa: E402

hartlib.root.use("factory/agent")
import events  # noqa: E402
import land_conflict  # noqa: E402
import land_resync  # noqa: E402

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule
ROOT = hartlib.root.REPO_ROOT
SYNC_MAIN = str(ROOT / "factory/agent/sync_main.py")
THIRD = "e" * 40
FOURTH = "f" * 40


class Repo(ReadyCase):
    # why: D1222-81c2; make ready's fixture repo, with the PR's edit pushed and main one commit ahead
    def setUp(self) -> None:
        super().setUp()
        self.pr_head = self.commit("a.txt", "one, the PR's edit\n", push=BRANCH)
        self.main_commit("b.txt", "two, main's edit\n")
        self.git = land_conflict.git_in(self.main)

    def resync(self) -> land_resync.Outcome:
        # why: the test repo has no factory/agent/; the real sync_main.py runs in the worktree all the same
        def run(argv: Any, cwd: Path) -> subprocess.CompletedProcess[str]:
            return land_resync.run_in([SYNC_MAIN if a == land_resync.SYNC_MAIN else a for a in argv], cwd)

        return land_resync.Resync(self.git, run=run)(BRANCH, self.pr_head)

    def remote_tip(self) -> str:
        return sh("git", "rev-parse", f"refs/heads/{BRANCH}", cwd=self.tmp / "origin.git")


class Resync(Repo):
    def test_behind_main_with_a_clean_merge_merges_and_pushes_and_a_dry_run_changes_nothing(self) -> None:
        planned = land_resync.plan(self.git, BRANCH, self.pr_head)
        self.assertEqual((Path(planned.where), planned.why), (self.wt, ""))
        self.assertEqual((self.remote_tip(), self.head()), (self.pr_head, self.pr_head))
        got = self.resync()
        self.assertEqual(got.why, "")
        main = sh("git", "rev-parse", "origin/main", cwd=self.main)
        self.assertEqual((got.main, self.remote_tip(), Path(got.where)), (main, got.head, self.wt))
        self.assertEqual((self.head("HEAD^1"), self.head("HEAD^2")), (self.pr_head, main))

    def test_a_real_conflict_stops_with_a_worktree_or_without_one(self) -> None:
        self.main_commit("a.txt", "one, main's other edit\n")
        self.assertIn("1 file(s) conflict with origin/main: a.txt", self.resync().why)
        self.assertEqual((self.remote_tip(), self.head()), (self.pr_head, self.pr_head))
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        self.assertIn("1 file(s) conflict with origin/main: a.txt", self.resync().why)
        self.assertEqual(self.remote_tip(), self.pr_head)

    def assert_merged_here(self, got: land_resync.Outcome, note: str) -> None:
        # why: LE-24; without a usable worktree land commits git merge-tree's merge and pushes it, touching no worktree
        self.assertEqual(got.why, "")
        self.assertIn(note, got.note)
        main = sh("git", "rev-parse", "origin/main", cwd=self.main)
        self.assertEqual((got.main, got.where, self.remote_tip()), (main, "", got.head))
        parents = sh("git", "rev-parse", f"{got.head}^1", f"{got.head}^2", cwd=self.main).split()
        self.assertEqual(parents, [self.pr_head, main])
        self.assertEqual(sh("git", "show", f"{got.head}:b.txt", cwd=self.main), "two, main's edit")

    def test_a_dirty_worktree_is_left_as_is_and_the_merge_is_pushed(self) -> None:
        (self.wt / "b.txt").write_text("half done\n", encoding="utf-8")
        self.assert_merged_here(self.resync(), "has uncommitted changes (b.txt)")
        self.assertEqual((self.wt / "b.txt").read_text(encoding="utf-8"), "half done\n")
        self.assertEqual(self.head(), self.pr_head)

    def test_a_worktree_not_at_the_pr_head_is_left_as_is_and_the_merge_is_pushed(self) -> None:
        local = self.commit("c.txt", "not pushed\n")
        self.assert_merged_here(self.resync(), f"not the PR head {self.pr_head[:12]}")
        self.assertEqual(self.head(), local)

    def test_a_branch_that_moved_refuses_the_push_without_a_worktree(self) -> None:
        moved = self.commit("c.txt", "pushed by the lane\n", push=BRANCH)
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        got = self.resync()
        self.assertIn(f"the push to origin/{BRANCH} was refused", got.why)
        self.assertEqual(self.remote_tip(), moved)

    def test_csv_rows_both_sides_appended_merge_by_the_driver_and_push(self) -> None:
        # why: LE-24; GitHub merges a csv-rows file (boundaries_baseline.csv) by line and calls the PR conflicting; the csv-rows driver does not
        rel, header = "ceiling.csv", "date,pr_or_branch,lines_added,reason\n"
        driver = f"python3 {ROOT / 'factory/agent/csv_rows_merge.py'} %O %A %B %L %P"
        sh("git", "config", "merge.csv-rows.driver", driver, cwd=self.main)
        self.main_commit(".gitattributes", f"{rel} merge=csv-rows\n")
        base = self.main_commit(rel, header + '2026-12-01,a,1,"base, row"\n')
        sh("git", "reset", "-q", "--hard", base, cwd=self.wt)
        self.pr_head = self.commit(rel, header + '2026-12-01,a,1,"base, row"\n2026-12-03,pr,2,"the PR"\n')
        sh("git", "push", "-q", "-f", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=self.wt)
        self.main_commit(rel, header + '2026-12-01,a,1,"base, row"\n2026-12-02,main,3,"main"\n')
        plain = ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", "main", self.pr_head]
        # why: no driver in the bare repo, as on GitHub
        by_line = subprocess.run(plain, cwd=self.tmp / "origin.git", capture_output=True, text=True)
        self.assertEqual((by_line.returncode, by_line.stdout.splitlines()[1:]), (1, [rel]))
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        got = self.resync()
        self.assertEqual(got.why, "")
        self.assertIn(f"{BRANCH} has no worktree on this Mac", got.note)
        rows = sh("git", "show", f"{got.head}:{rel}", cwd=self.main).splitlines()
        self.assertEqual(rows[0] + "\n", header)
        self.assertEqual([r.split(",")[1] for r in rows[1:]], ["a", "main", "pr"])
        self.assertEqual(self.remote_tip(), got.head)

    def test_never_on_main_or_in_the_main_checkout(self) -> None:
        self.assertIn("land never resyncs main", land_resync.Resync(self.git)("main", self.pr_head).why)
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        sh("git", "checkout", "-q", BRANCH, cwd=self.main)
        self.assert_merged_here(self.resync(), "main checkout, which land never merges in")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.main), self.pr_head)


def friction(folder: Path) -> list[dict[str, Any]]:
    return list(events.read(date.min, events.friction_dir(folder)))


class LandResync(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.calls: list[tuple[str, str]] = []

    def land(self, gh: FakeGitHub, outcomes: list[land_resync.Outcome]) -> tuple[int, str, Any]:
        def resync(branch: str, head: str) -> land_resync.Outcome:
            self.calls.append((branch, head))
            return outcomes.pop(0)

        lander = land_case.lander(gh, resync=resync, events=True, events_folder=self.tmp)
        lander.check_eta = lambda number, pr: None  # why: the ETA gate reads the real event log
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lander.land(12)
        return code, buf.getvalue(), lander

    def test_behind_main_resyncs_and_arms_the_new_head(self) -> None:
        gh = FakeGitHub(before=[{}, {}, {"mergeable": "UNKNOWN"}, {"headRefOid": NEW_HEAD, "mergeable": "MERGEABLE"}])
        gh.pr["mergeable"] = "CONFLICTING"
        code, out, _ = self.land(gh, [land_resync.Outcome(NEW_HEAD, "c" * 40, "/wt")])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.calls, [("agent/x", HEAD)])
        self.assertIn(f"land resynced PR #12: merged origin/main at {'c' * 12} in /wt, pushed {NEW_HEAD[:12]}", out)
        self.assertEqual(gh.merge_call()[-1], NEW_HEAD)
        got = friction(self.tmp)
        self.assertEqual([(e["sub"], e["pr"], e["head"], e["new_head"]) for e in got], [("resync", 12, HEAD, NEW_HEAD)])

    def test_a_resync_without_a_worktree_says_so_and_arms_the_new_head(self) -> None:
        gh = FakeGitHub(before=[{}, {}, {"mergeable": "UNKNOWN"}, {"headRefOid": NEW_HEAD, "mergeable": "MERGEABLE"}])
        gh.pr["mergeable"] = "CONFLICTING"
        note = "agent/x has no worktree on this Mac"
        code, out, _ = self.land(gh, [land_resync.Outcome(NEW_HEAD, "c" * 40, note=note)])
        self.assertEqual(code, 0, out)
        self.assertIn(f"at {'c' * 12} with git merge-tree, no worktree used ({note}), pushed {NEW_HEAD[:12]}", out)
        self.assertEqual(gh.merge_call()[-1], NEW_HEAD)

    def test_a_refused_resync_stops_as_a_collision_with_the_reason(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeable"] = "CONFLICTING"
        code, out, _ = self.land(gh, [land_resync.Outcome(why="agent/x has no worktree on this Mac")])
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("conflicts with main", out)
        self.assertIn("land did not resync: agent/x has no worktree on this Mac", out)
        self.assertIsNone(gh.merge_call())
        self.assertEqual([(e["sub"], e["tool"]) for e in friction(self.tmp)], [("conflict", "land")])

    def test_at_most_two_resyncs_in_one_run(self) -> None:
        moved = [{"headRefOid": h, "mergeable": "CONFLICTING"} for h in (NEW_HEAD, THIRD)]
        gh = FakeGitHub(before=[{}, {}, *moved])
        gh.pr["mergeable"] = "CONFLICTING"
        outcomes = [land_resync.Outcome(h, "c" * 40, "/wt") for h in (NEW_HEAD, THIRD, FOURTH)]
        code, out, _ = self.land(gh, outcomes)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(len(self.calls), 2)
        self.assertIn("land did not resync: it was resynced 2 times in this land run already", out)
        self.assertEqual([e["sub"] for e in friction(self.tmp)], ["resync", "resync", "conflict"])

    def test_a_gate_that_refuses_stops_before_any_resync_push(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeable"] = "CONFLICTING"
        lander = land_case.lander(gh, resync=lambda branch, head: self.fail("resynced before the gates"))
        lander.check_eta = lambda number, pr: None  # why: the ETA gate reads the real event log

        def red(number: int, pr: Any) -> None:
            raise LAND.Refused("main is red")

        lander.check_main = red
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lander.land(12)
        self.assertEqual(code, LAND.REFUSED_EXIT, buf.getvalue())
        self.assertIn("main is red", buf.getvalue())
        self.assertIsNone(gh.merge_call())

    def test_without_a_resync_a_conflict_stops_as_before(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeable"] = "CONFLICTING"
        code, out = land_case.land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertNotIn("did not resync", out)


if __name__ == "__main__":
    unittest.main()
