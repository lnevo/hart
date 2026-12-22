"""make ready PR=N (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


T = load(Path(__file__).with_name("ready_case.py"), "hart_test_ready_base_continue")
R, sh = T.R, T.sh
P = load(T.ROOT / "factory/agent/ready_pr.py", "hart_test_ready_pr_binding")
ReadyCase: Any = T.ReadyCase
LANE = "agent/claude/lane"


class LaneGitHub(T.FakeGitHub):  # type: ignore[misc,name-defined]
    def __init__(self) -> None:
        super().__init__(open_pr=True)
        self.head = LANE
        self.state = "OPEN"

    def __call__(self, repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        args = list(args)
        if args[:2] == ["pr", "view"] and args[2] not in ("7", LANE):
            self.calls.append(args)
            return subprocess.CompletedProcess(args, 1, "", "no pull requests found")
        done = super().__call__(repo, args)
        if args[:2] == ["pr", "view"] and done.returncode == 0:
            data = json.loads(done.stdout)
            data["state"] = self.state
            return subprocess.CompletedProcess(args, 0, json.dumps(data), "")
        return done


class ContinuePr(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        sh("git", "checkout", "-q", "-b", LANE, "origin/main", cwd=self.main)
        (self.main / "b.txt").write_text("lane\n")
        sh("git", "commit", "-q", "-am", "lane: b", cwd=self.main)
        sh("git", "push", "-q", "origin", LANE, cwd=self.main)
        sh("git", "checkout", "-q", "main", cwd=self.main)
        sh("git", "branch", "-m", "worktree-agent-fix1", cwd=self.wt)
        self.gh = LaneGitHub()

    def continue_pr(self, **over: Any) -> Any:
        req = R.Request(("a.txt",), "fix: review finding", "", "Fixed the finding.", pr=7, **over)
        return R.ready(self.wt, req, self.tools())

    def merge_lane(self) -> None:
        sh("git", "fetch", "-q", "origin", f"+refs/heads/{LANE}:refs/remotes/origin/{LANE}", cwd=self.wt)
        sh("git", "merge", "-q", "--no-edit", f"origin/{LANE}", cwd=self.wt)

    def test_head_goes_to_the_pr_branch_and_the_worktree_branch_keeps_its_name(self) -> None:
        self.merge_lane()
        self.change()
        shipped = self.continue_pr()
        self.assertEqual(7, shipped.pr)
        self.assertEqual(shipped.head, sh("git", "rev-parse", f"origin/{LANE}", cwd=self.wt))
        self.assertEqual("worktree-agent-fix1", sh("git", "branch", "--show-current", cwd=self.wt))
        self.assertEqual("", sh("git", "ls-remote", "--heads", "origin", "worktree-agent-fix1", cwd=self.wt))
        self.assertFalse(any(c[:2] == ["pr", "create"] for c in self.gh.calls))
        self.assertIn("Fixed the finding.", self.gh.edits[-1])

    def test_a_head_without_the_pr_commits_is_refused_before_any_commit(self) -> None:
        self.change()
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        with self.assertRaisesRegex(R.ReadyError, "make sync-main PR=7"):
            self.continue_pr()
        self.assertEqual(head, sh("git", "rev-parse", "HEAD", cwd=self.wt))

    def test_a_branch_holding_another_prs_commit_is_refused_before_any_commit(self) -> None:
        (self.wt / "c.txt").write_text("other lane\n")
        sh("git", "add", "c.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "other lane: c", cwd=self.wt)
        self.merge_lane()
        self.change()
        head, tip = (sh("git", "rev-parse", ref, cwd=self.wt) for ref in ("HEAD", f"origin/{LANE}"))
        with self.assertRaisesRegex(
            R.ReadyError, r"holds 1 commit\(s\) on neither main nor PR #7 \(\w+ other lane: c\)"
        ):
            self.continue_pr()
        self.assertEqual(head, sh("git", "rev-parse", "HEAD", cwd=self.wt))
        self.assertIn(tip, sh("git", "ls-remote", "--heads", "origin", LANE, cwd=self.wt))

    def bind_lane(self) -> None:
        self.merge_lane()
        P.bind(self.wt, 7, f"origin/{LANE}")

    def test_a_second_task_after_the_sync_cannot_open_its_own_pr(self) -> None:
        self.bind_lane()
        (self.wt / "c.txt").write_text("other task\n")
        sh("git", "add", "c.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "other task: c", cwd=self.wt)
        self.change()
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        with self.assertRaisesRegex(R.ReadyError, r"this folder continues PR #7 .* so a new PR would carry them"):
            self.ship()
        self.assertEqual(head, sh("git", "rev-parse", "HEAD", cwd=self.wt))
        self.assertFalse(any(c[:2] == ["pr", "create"] for c in self.gh.calls))

    def test_a_plain_ready_on_the_bound_prs_own_branch_ships_to_it(self) -> None:
        sh("git", "fetch", "-q", "origin", f"+refs/heads/{LANE}:refs/remotes/origin/{LANE}", cwd=self.wt)
        sh("git", "checkout", "-q", "-B", LANE, f"origin/{LANE}", cwd=self.wt)
        P.bind(self.wt, 7, f"origin/{LANE}")
        self.change()
        shipped = self.ship()
        self.assertEqual(7, shipped.pr)
        self.assertEqual(shipped.head, sh("git", "rev-parse", f"origin/{LANE}", cwd=self.wt))
        self.assertFalse(any(c[:2] == ["pr", "create"] for c in self.gh.calls))

    def test_a_fix_with_no_msg_or_title_commits_with_the_bodys_first_line(self) -> None:
        # why: PR=3041 and PR=3043's review fixes on 12-22 gave no MSG and no TITLE, and make ready refused them
        self.merge_lane()
        self.change()
        req = R.Request(("a.txt",), "", "", "## Fixed the finding.\n\nMore.", pr=7)
        self.assertEqual(7, R.ready(self.wt, req, self.tools()).pr)
        self.assertEqual("Fixed the finding.", sh("git", "log", "-1", "--format=%s", "--", "a.txt", cwd=self.wt))
        self.assertEqual("Update PR #7", R.default_msg(R.Request((), "", pr=7), "b"))
        self.assertEqual("Update agent/claude/b", R.default_msg(R.Request((), ""), "agent/claude/b"))

    def test_a_push_after_a_red_check_is_a_retry(self) -> None:
        self.merge_lane()
        self.change()
        self.gh.rollup = [{"name": "check", "conclusion": "FAILURE"}]
        self.assertTrue(self.continue_pr().after_red)
        self.change(text="again\n")
        self.gh.rollup = [{"name": "check", "conclusion": "SUCCESS"}]
        self.assertFalse(self.continue_pr().after_red)

    def test_once_the_pr_is_on_main_the_folder_ships_new_work(self) -> None:
        self.bind_lane()
        sh("git", "push", "-q", "origin", f"origin/{LANE}:refs/heads/main", cwd=self.wt)
        self.gh = T.FakeGitHub()
        self.change()
        self.assertEqual(7, self.ship().pr)

    def test_a_binding_that_cannot_be_read_refuses(self) -> None:
        self.bind_lane()
        P.binding_path(self.wt).write_text("not json")
        self.change()
        with self.assertRaisesRegex(R.ReadyError, r"names no PR and tip"):
            self.ship()
        with self.assertRaisesRegex(R.ReadyError, r"names no PR and tip"):
            self.continue_pr()

    def test_a_fix_commit_after_the_sync_ships(self) -> None:
        self.bind_lane()
        (self.wt / "c.txt").write_text("first fix\n")
        sh("git", "add", "c.txt", cwd=self.wt)
        sh("git", "commit", "-q", "-m", "fix: first round", cwd=self.wt)
        self.change()
        self.assertEqual(7, self.continue_pr().pr)

    def test_a_closed_pr_is_refused(self) -> None:
        self.merge_lane()
        self.change()
        self.gh.state = "MERGED"
        with self.assertRaisesRegex(R.ReadyError, "PR #7 for this branch is already merged; start new work"):
            self.continue_pr()

    def test_pr_takes_no_branch_topic_or_new_pr(self) -> None:
        for over in ({"branch": "agent/claude/x"}, {"topic": "x"}, {"new_pr": True}):
            with self.subTest(over=over), self.assertRaisesRegex(R.ReadyError, "takes no NEW_PR, BRANCH or TOPIC"):
                self.continue_pr(**over)

    def test_pr_below_one_is_refused(self) -> None:
        for value in ("0", "-3"):
            with self.subTest(value=value), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                R.main(["--body", "b", "--pr", value])

    def test_a_fork_pr_is_refused(self) -> None:
        self.merge_lane()
        self.change()
        real = self.gh.__call__

        def fork(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
            done = real(repo, args)
            if list(args[:2]) == ["pr", "view"] and done.returncode == 0:
                data = json.loads(done.stdout)
                data["isCrossRepository"] = True
                return subprocess.CompletedProcess(args, 0, json.dumps(data), "")
            return done

        self.gh = fork  # type: ignore[assignment]
        with self.assertRaisesRegex(R.ReadyError, "only an open agent/claude"):
            self.continue_pr()

    def test_the_make_target_passes_pr(self) -> None:
        out = subprocess.run(
            ["make", "-n", "ready", "TITLE=t", "BODY=b", "PR=7"], cwd=T.ROOT, capture_output=True, text=True
        )
        self.assertIn("--pr '7'", out.stdout)


if __name__ == "__main__":
    unittest.main()
