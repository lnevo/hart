"""make ready PR=N (wiki/projects/process-reset.md, P-L31), and a branch whose PR is finished."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", "factory/agent")
import ready_pr as P  # noqa: E402
from ready_case import BRANCH, FakeGitHub, R, ReadyCase, ToolsCase, sh  # noqa: E402

LANE = "agent/claude/lane"


class LaneGitHub(FakeGitHub):
    def __init__(self) -> None:
        super().__init__(open_pr=True)
        self.head = LANE
        self.extra: dict[str, Any] = {}

    def __call__(self, repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        if list(args[:2]) == ["pr", "view"] and args[2] not in ("7", LANE):
            return subprocess.CompletedProcess(args, 1, "", "no pull requests found")
        done = super().__call__(repo, args)
        if list(args[:2]) == ["pr", "view"] and done.returncode == 0:
            return subprocess.CompletedProcess(args, 0, json.dumps({**json.loads(done.stdout), **self.extra}), "")
        return done


class ContinuePr(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        self.lane = self.commit("b.txt", "lane\n", push=LANE)
        sh("git", "reset", "-q", "--hard", "origin/main", cwd=self.wt)
        sh("git", "branch", "-m", "worktree-agent-fix1", cwd=self.wt)
        sh("git", "fetch", "-q", "origin", cwd=self.wt)
        self.gh = LaneGitHub()

    def start(self, pr: int = 7, **over: Any) -> str:
        req = R.Request(("a.txt",), "fix: review finding", "", "Fixed the finding.", pr=pr, **over)
        return str(R.start_branch(self.wt, self.tools(), req)[0])

    def take_lane(self) -> None:
        sh("git", "merge", "-q", "--no-edit", f"origin/{LANE}", cwd=self.wt)

    def test_the_fix_goes_to_the_prs_branch_and_the_worktree_branch_keeps_its_name(self) -> None:
        self.take_lane()
        self.change()
        self.gh.rollup = [{"name": "check", "conclusion": "FAILURE"}]
        # why: PR=3041's review fixes on 12-22 gave no MSG and no TITLE, and make ready refused them
        req = R.Request(("a.txt",), "", "", "## Fixed the finding.\n\nMore.", pr=7)
        shipped = R.ready(self.wt, req, self.tools())
        self.assertEqual((7, self.on_origin(LANE), True), (shipped.pr, shipped.head, shipped.after_red))
        self.assertEqual("Fixed the finding.", sh("git", "log", "-1", "--format=%s", "--", "a.txt", cwd=self.wt))
        self.assertEqual("worktree-agent-fix1", sh("git", "branch", "--show-current", cwd=self.wt))
        self.assertEqual("", self.on_origin("worktree-agent-fix1"))
        self.assertEqual([], self.gh.bodies)
        self.assertIn("Fixed the finding.", self.gh.edits[-1])

    def test_a_head_without_the_prs_commits_is_refused(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "make sync-main PR=7"):
            self.start()

    def test_a_commit_of_another_lane_is_refused_and_a_fix_after_the_sync_is_not(self) -> None:
        self.take_lane()
        self.commit("c.txt", "first fix\n")
        self.assertEqual(LANE, self.start())
        sh("git", "reset", "-q", "--hard", "origin/main", cwd=self.wt)
        self.commit("c.txt", "other lane\n")
        self.take_lane()
        with self.assertRaisesRegex(R.ReadyError, r"holds 1 commit\(s\) on neither main nor PR #7 \(\w+ work: c.txt"):
            self.start()

    def test_a_folder_bound_to_a_pr_opens_no_other_pr_until_that_pr_is_on_main(self) -> None:
        self.take_lane()
        P.bind(self.wt, 7, f"origin/{LANE}")
        with self.assertRaisesRegex(R.ReadyError, r"this folder continues PR #7 .* so a new PR would carry them"):
            self.start(pr=0)
        kept = P.binding_path(self.wt).read_text()
        P.binding_path(self.wt).write_text("not json")
        for pr in (0, 7):
            with self.subTest(pr=pr), self.assertRaisesRegex(R.ReadyError, "names no PR and tip"):
                self.start(pr=pr)
        P.binding_path(self.wt).write_text(kept)
        sh("git", "push", "-q", "origin", f"{self.lane}:refs/heads/main", cwd=self.wt)
        self.assertEqual(BRANCH, self.start(pr=0))

    def test_the_bound_prs_own_branch_ships_to_it(self) -> None:
        sh("git", "checkout", "-q", "-B", LANE, f"origin/{LANE}", cwd=self.wt)
        P.bind(self.wt, 7, f"origin/{LANE}")
        self.assertEqual(LANE, self.start(pr=0))

    def test_a_closed_or_fork_pr_or_a_second_name_is_refused(self) -> None:
        self.take_lane()
        for want, extra, over in (
            ("PR #7 for this branch is already merged; start new work", {"state": "MERGED"}, {}),
            ("PR #7 for this branch is closed", {"state": "CLOSED"}, {}),
            ("only an open agent/claude", {"isCrossRepository": True}, {}),
            ("takes no NEW_PR, BRANCH or TOPIC", {}, {"topic": "x"}),
            ("takes no NEW_PR, BRANCH or TOPIC", {}, {"new_pr": True}),
        ):
            self.gh.extra = extra
            with self.subTest(want=want, over=over), self.assertRaisesRegex(R.ReadyError, want):
                self.start(**over)


class NoPr(ToolsCase):
    def test_no_pr_or_no_answer_from_github_goes_on(self) -> None:
        self.assertIsNone(R.pr_view(self.wt, self.tools(), BRANCH))
        R.refuse_finished(None)


if __name__ == "__main__":
    unittest.main()
