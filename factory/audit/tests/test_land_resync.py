"""make land's resync (wiki/decisions/ADR-042-strict-off-main-push-run-watched.md, 2026-12-11 amendment)."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from repo_template import RepoTemplate  # noqa: E402
from land_case import HEAD, LAND, NEW_HEAD, FakeGitHub  # noqa: E402

hartlib.root.use("factory/agent")
import events  # noqa: E402
import land_conflict  # noqa: E402
import land_resync  # noqa: E402

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule
ROOT = hartlib.root.REPO_ROOT
SYNC_MAIN = str(ROOT / "factory/agent/sync_main.py")
BRANCH = "agent/claude/topic"
THIRD = "e" * 40
FOURTH = "f" * 40
OK_STEPS: list[tuple[str, list[str]]] = [("fast check", ["true"])]


def sh(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Repo(unittest.TestCase):
    template: RepoTemplate
    head: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.template = RepoTemplate(cls.build)
        cls.addClassCleanup(cls.template.close)

    @classmethod
    def build(cls, tmp: Path) -> None:
        origin, main = tmp / "origin.git", tmp / "main"
        sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp)
        sh("git", "clone", "-q", str(origin), str(main), cwd=tmp)
        sh("git", "config", "user.email", "t@example.invalid", cwd=main)
        sh("git", "config", "user.name", "t", cwd=main)
        sh("git", "checkout", "-q", "-b", "main", cwd=main)
        cls.commit(main, "a.txt", "one\n")
        cls.commit(main, "b.txt", "two\n")
        sh("git", "push", "-q", "-u", "origin", "main", cwd=main)
        wt = main / ".claude/worktrees/topic"
        sh("git", "worktree", "add", "-q", "-b", BRANCH, str(wt), "main", cwd=main)
        cls.head = cls.commit(wt, "a.txt", "one, the PR's edit\n")
        sh("git", "push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=wt)
        cls.commit(main, "b.txt", "two, main's edit\n")
        sh("git", "push", "-q", "origin", "main", cwd=main)

    def setUp(self) -> None:
        self.tmp = self.template.fresh()
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"})
        env.start()
        self.addCleanup(env.stop)
        self.origin, self.main = self.tmp / "origin.git", self.tmp / "main"
        self.wt = self.main / ".claude/worktrees/topic"
        self.git = land_conflict.git_in(self.main)

    @staticmethod
    def commit(repo: Path, rel: str, text: str) -> str:
        (repo / rel).write_text(text, encoding="utf-8")
        sh("git", "add", rel, cwd=repo)
        sh("git", "commit", "-q", "-m", rel, cwd=repo)
        return sh("git", "rev-parse", "HEAD", cwd=repo)

    def resync(self, steps: list[tuple[str, list[str]]] = OK_STEPS) -> land_resync.Outcome:
        # why: the test repo has no factory/agent/; the real sync_main.py runs in the worktree all the same
        def run(argv: Any, cwd: Path) -> subprocess.CompletedProcess[str]:
            return land_resync.run_in([SYNC_MAIN if a == land_resync.SYNC_MAIN else a for a in argv], cwd)

        return land_resync.Resync(self.git, run=run, steps=lambda: steps)(BRANCH, self.head)

    def remote_tip(self) -> str:
        return sh("git", "rev-parse", f"refs/heads/{BRANCH}", cwd=self.origin)


class Resync(Repo):
    def test_behind_main_with_a_clean_merge_merges_checks_and_pushes(self) -> None:
        got = self.resync()
        self.assertEqual(got.why, "")
        main = sh("git", "rev-parse", "origin/main", cwd=self.main)
        self.assertEqual(got.main, main)
        self.assertEqual(self.remote_tip(), got.head)
        self.assertNotEqual(got.head, self.head)
        self.assertEqual(sh("git", "rev-parse", "HEAD^1", "HEAD^2", cwd=self.wt).split(), [self.head, main])
        self.assertEqual(Path(got.where), self.wt)

    def test_a_real_conflict_stops_and_changes_nothing(self) -> None:
        self.commit(self.main, "a.txt", "one, main's other edit\n")
        sh("git", "push", "-q", "origin", "main", cwd=self.main)
        got = self.resync()
        self.assertIn("1 file(s) conflict with origin/main: a.txt", got.why)
        self.assertEqual((self.remote_tip(), sh("git", "rev-parse", "HEAD", cwd=self.wt)), (self.head, self.head))

    def assert_merged_here(self, got: land_resync.Outcome, note: str) -> None:
        # why: LE-24; without a usable worktree land commits git merge-tree's merge and pushes it, touching no worktree
        self.assertEqual(got.why, "")
        self.assertIn(note, got.note)
        main = sh("git", "rev-parse", "origin/main", cwd=self.main)
        self.assertEqual((got.main, got.where, self.remote_tip()), (main, "", got.head))
        parents = sh("git", "rev-parse", f"{got.head}^1", f"{got.head}^2", cwd=self.main).split()
        self.assertEqual(parents, [self.head, main])
        self.assertEqual(sh("git", "show", f"{got.head}:b.txt", cwd=self.main), "two, main's edit")

    def test_no_worktree_merges_without_one_and_pushes(self) -> None:
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        self.assert_merged_here(self.resync([("fast check", ["false"])]), f"{BRANCH} has no worktree on this Mac")

    def test_a_dirty_worktree_is_left_as_is_and_the_merge_is_pushed(self) -> None:
        (self.wt / "b.txt").write_text("half done\n", encoding="utf-8")
        self.assert_merged_here(self.resync(), "has uncommitted changes (b.txt)")
        self.assertEqual((self.wt / "b.txt").read_text(encoding="utf-8"), "half done\n")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.wt), self.head)

    def test_a_worktree_not_at_the_pr_head_is_left_as_is_and_the_merge_is_pushed(self) -> None:
        local = self.commit(self.wt, "c.txt", "not pushed\n")
        self.assert_merged_here(self.resync(), f"not the PR head {self.head[:12]}")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.wt), local)

    def test_a_real_conflict_without_a_worktree_stops(self) -> None:
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        self.commit(self.main, "a.txt", "one, main's other edit\n")
        sh("git", "push", "-q", "origin", "main", cwd=self.main)
        self.assertIn("1 file(s) conflict with origin/main: a.txt", self.resync().why)
        self.assertEqual(self.remote_tip(), self.head)

    def test_a_branch_that_moved_refuses_the_push_without_a_worktree(self) -> None:
        moved = self.commit(self.wt, "c.txt", "pushed by the lane\n")
        sh("git", "push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=self.wt)
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        got = self.resync()
        self.assertIn(f"the push to origin/{BRANCH} was refused", got.why)
        self.assertEqual(self.remote_tip(), moved)

    def test_csv_rows_both_sides_appended_merge_by_the_driver_and_push(self) -> None:
        # why: LE-24; GitHub merges factory_ceiling.csv by line and calls the PR conflicting; the csv-rows driver does not
        rel, header = "ceiling.csv", "date,pr_or_branch,lines_added,reason\n"
        driver = f"python3 {ROOT / 'factory/agent/csv_rows_merge.py'} %O %A %B %L %P"
        sh("git", "config", "merge.csv-rows.driver", driver, cwd=self.main)
        (self.main / ".gitattributes").write_text(f"{rel} merge=csv-rows\n", encoding="utf-8")
        sh("git", "add", ".gitattributes", cwd=self.main)
        base = self.commit(self.main, rel, header + '2026-12-01,a,1,"base, row"\n')
        sh("git", "push", "-q", "origin", "main", cwd=self.main)
        sh("git", "switch", "-q", "--detach", base, cwd=self.wt)
        sh("git", "branch", "-q", "-f", BRANCH, base, cwd=self.wt)
        sh("git", "switch", "-q", BRANCH, cwd=self.wt)
        self.head = self.commit(self.wt, rel, header + '2026-12-01,a,1,"base, row"\n2026-12-03,pr,2,"the PR"\n')
        sh("git", "push", "-q", "-f", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=self.wt)
        self.commit(self.main, rel, header + '2026-12-01,a,1,"base, row"\n2026-12-02,main,3,"main"\n')
        sh("git", "push", "-q", "origin", "main", cwd=self.main)
        plain = ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", "main", self.head]
        by_line = subprocess.run(plain, cwd=self.origin, capture_output=True, text=True)  # why: no driver, as GitHub
        self.assertEqual((by_line.returncode, by_line.stdout.splitlines()[1:]), (1, [rel]))
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        got = self.resync()
        self.assertEqual(got.why, "")
        rows = sh("git", "show", f"{got.head}:{rel}", cwd=self.main).splitlines()
        self.assertEqual(rows[0] + "\n", header)
        self.assertEqual([r.split(",")[1] for r in rows[1:]], ["a", "main", "pr"])
        self.assertEqual(self.remote_tip(), got.head)

    def test_never_on_main(self) -> None:
        got = land_resync.Resync(self.git, steps=lambda: OK_STEPS)("main", self.head)
        self.assertIn("land never resyncs main", got.why)

    def test_never_in_the_main_checkout(self) -> None:
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        sh("git", "checkout", "-q", BRANCH, cwd=self.main)
        self.assert_merged_here(self.resync(), "main checkout, which land never merges in")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.main), self.head)

    def test_a_failed_fast_check_stops_and_pushes_nothing(self) -> None:
        got = self.resync([("make static", ["false"])])
        self.assertIn("make static failed after the merge (exit 1)", got.why)
        self.assertIn("not pushed", got.why)
        self.assertEqual(self.remote_tip(), self.head)

    def test_the_dry_run_prints_the_decision_and_changes_nothing(self) -> None:
        got = land_resync.plan(self.git, BRANCH, self.head)
        self.assertEqual((Path(got.where), got.why), (self.wt, ""))
        self.assertEqual((self.remote_tip(), sh("git", "rev-parse", "HEAD", cwd=self.wt)), (self.head, self.head))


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
