"""factory/agent/worktree_rules.py through the sweep: a worktree that holds nothing beyond origin/main goes once it is
clean and idle, PR or not; one with work of its own, a stopped merge, an open PR or a live session's lock stays.

Temporary repos stand in for hart; GitHub is replaced (no merged PRs, a canned set of open PR branches), so nothing
here touches the network or the real worktrees.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


WT = load(ROOT / "factory/agent/worktrees.py", "hart_worktrees_rules_test")
mock.patch.object(WT, "PrSearch", return_value=mock.Mock(result=lambda: None)).start()  # why: GitHub is mocked
import worktree_rules as RULES  # noqa: E402  (worktrees.py put its folder on sys.path)
import worktree_closed  # noqa: E402

hartlib.root.use("factory/audit/tests")
from host_case import hermetic  # noqa: E402

HOUR = 3600


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Trees(unittest.TestCase):
    def setUp(self) -> None:
        hermetic(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = os.path.realpath(tmp.name)
        self.main = self.base + "/repo"
        os.makedirs(self.main)
        sh("git", "init", "-q", "-b", "main", self.main, cwd=self.base)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, "a.txt").write_text("a\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "main", cwd=self.main)
        self.open: frozenset[str] | None = frozenset()
        self.closed: dict[str, list[dict]] | None = {}
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}))  # why: never the real event log

    def tree(self, name: str, branch: str | None = None, idle_hours: float = 2) -> str:
        path = f"{self.main}/.claude/worktrees/{name}"
        sh(
            "git",
            "worktree",
            "add",
            "-q",
            *(["-b", branch] if branch else ["--detach"]),
            path,
            "origin/main",
            cwd=self.main,
        )
        self.age(path, idle_hours)
        return path

    def age(self, path: str, hours: float) -> None:
        stamp = time.time() - hours * HOUR
        for name in ("index", "HEAD"):  # last_touched reads the index; a dead session's lock also reads HEAD
            os.utime(sh("git", "rev-parse", "--path-format=absolute", "--git-path", name, cwd=path), (stamp, stamp))

    def github(self) -> contextlib.ExitStack:
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: {}))
        stack.enter_context(mock.patch.object(WT, "open_branches", lambda main, limit=1000: self.open))
        closed = mock.patch.object(WT.worktree_closed, "closed_by_branch", lambda main, limit=1000: self.closed)
        stack.enter_context(closed)
        return stack

    def sweep(self, dry_run: bool = False, report: list[dict] | None = None) -> list[str]:
        run = WT.SweepRun(dry_run, [], None, WT.Clock(), report=[] if report is None else report)
        with self.github():
            return WT.sweep_repo(self.main, WT.worktrees(self.main), run, WT.Scope("main"))


class NothingUnique(Trees):
    def test_a_clean_agent_worktree_on_main_is_removed_with_its_branch(self) -> None:
        path = self.tree("agent-a1", "agent/claude/done-lane")
        lines = self.sweep()
        self.assertIn(
            f"removed {path} (agent/claude/done-lane, nothing beyond origin/main, untouched 1 hour(s))", lines
        )
        self.assertFalse(os.path.isdir(path))
        self.assertIsNone(WT.branch_head("agent/claude/done-lane", self.main))

    def test_dry_run_names_it_and_removes_nothing(self) -> None:
        path = self.tree("agent-a2", "agent/claude/x")
        self.assertIn(f"would remove {path} (agent/claude/x)", self.sweep(dry_run=True))
        self.assertTrue(os.path.isdir(path))

    def test_dirty_or_untracked_changes_keep_it(self) -> None:
        edited, untracked = self.tree("agent-b1", "agent/claude/b1"), self.tree("agent-b2", "agent/claude/b2")
        Path(edited, "a.txt").write_text("changed\n")
        Path(untracked, "new.txt").write_text("new\n")
        self.age(edited, 2)
        self.age(untracked, 2)
        self.sweep()
        self.assertTrue(os.path.isdir(edited) and os.path.isdir(untracked))

    def test_a_commit_of_its_own_keeps_it(self) -> None:
        path = self.tree("agent-c1", "agent/claude/c1")
        sh("git", "commit", "-q", "--allow-empty", "-m", "mine", cwd=path)
        self.age(path, 2)
        self.sweep()
        self.assertTrue(os.path.isdir(path))

    def test_a_live_sessions_lock_keeps_it(self) -> None:
        path = self.tree("agent-d1", "agent/claude/d1")
        sh("git", "worktree", "lock", "--reason", f"claude agent d1 (pid {os.getpid()})", path, cwd=self.main)
        self.assertIn(f"waiting {path} (agent/claude/d1): locked", self.sweep())
        self.assertTrue(os.path.isdir(path))

    def test_an_open_pr_or_no_answer_from_github_keeps_it(self) -> None:
        path = self.tree("agent-e1", "agent/claude/e1")
        for answer in (frozenset({"agent/claude/e1"}), None):
            self.open = answer
            self.sweep()
            self.assertTrue(os.path.isdir(path), answer)

    def test_a_stopped_merge_keeps_it(self) -> None:
        path = self.tree("agent-f1", "agent/claude/f1")
        gitdir = sh("git", "rev-parse", "--path-format=absolute", "--git-dir", cwd=path)
        Path(gitdir, "MERGE_HEAD").write_text("0" * 40 + "\n")
        self.sweep()
        self.assertTrue(os.path.isdir(path))

    def test_age_thresholds_one_hour_for_one_job_worktrees_six_hours_for_others(self) -> None:
        fresh_agent = self.tree("agent-g1", "agent/claude/g1", idle_hours=0.5)
        old_agent = self.tree("agent-g2", "agent/claude/g2", idle_hours=1.1)
        # a make wt worktree on main whose branch had a PR before: five hours idle is not enough
        old_pr = {"headRefOid": "0" * 40, "number": 9, "closedAt": "2026-01-01T00:00:00Z", "state": "CLOSED"}
        self.closed = {b: [old_pr] for b in ("agent/claude/my-topic", "agent/claude/old-topic")}
        topic = self.tree("my-topic", "agent/claude/my-topic", idle_hours=5)
        old_topic = self.tree("old-topic", "agent/claude/old-topic", idle_hours=6.1)
        self.sweep()
        self.assertEqual(
            [os.path.isdir(p) for p in (fresh_agent, old_agent, topic, old_topic)], [True, False, True, False]
        )

    def test_workflow_and_review_worktrees_with_no_pr_of_their_own_go_after_an_hour(self) -> None:
        wf = self.tree("wf_41171a05-ec9-3", "worktree-wf_41171a05-ec9-3", idle_hours=1.5)
        review = self.tree("review-1791", "agent/claude/review-1791", idle_hours=1.5)
        detached = self.tree("review-1787", None, idle_hours=1.5)
        fresh_wf = self.tree("wf_41171a05-ec9-4", "worktree-wf_41171a05-ec9-4", idle_hours=0.5)
        lines = self.sweep()
        self.assertIn(
            f"removed {wf} (worktree-wf_41171a05-ec9-3, nothing beyond origin/main, untouched 1 hour(s))", lines
        )
        self.assertFalse(os.path.isdir(review), lines)
        self.assertTrue(
            any(l.startswith(f"removed {detached} ") and "detached, commit on origin" in l for l in lines), lines
        )
        self.assertTrue(os.path.isdir(fresh_wf))

    def test_a_branch_whose_commits_are_on_a_remote_branch_goes_and_one_with_unpushed_commits_stays(self) -> None:
        pushed = self.tree("wf_aa-1", "worktree-wf_aa-1")
        sh("git", "commit", "-q", "--allow-empty", "-m", "pushed", cwd=pushed)
        sh("git", "update-ref", "refs/remotes/origin/agent/claude/p-l99", "HEAD", cwd=pushed)
        local = self.tree("wf_aa-2", "worktree-wf_aa-2")
        sh("git", "commit", "-q", "--allow-empty", "-m", "only here", cwd=local)
        detached = self.tree("review-1", None)
        sh("git", "commit", "-q", "--allow-empty", "-m", "only here too", cwd=detached)
        for path in (pushed, local, detached):
            self.age(path, 2)
        lines = self.sweep()
        self.assertIn(
            f"removed {pushed} (worktree-wf_aa-1, every commit on a remote branch, untouched 1 hour(s))", lines
        )
        self.assertTrue(os.path.isdir(local) and os.path.isdir(detached), lines)
        self.assertTrue(any(l.startswith(f"kept {detached} ") and "no remote branch" in l for l in lines), lines)

    def test_a_pushed_branch_with_an_open_pr_stays(self) -> None:
        path = self.tree("wf_bb-1", "worktree-wf_bb-1")
        sh("git", "commit", "-q", "--allow-empty", "-m", "pushed", cwd=path)
        sh("git", "update-ref", "refs/remotes/origin/worktree-wf_bb-1", "HEAD", cwd=path)
        self.age(path, 2)
        self.open = frozenset({"worktree-wf_bb-1"})
        self.sweep()
        self.assertTrue(os.path.isdir(path))

    def test_a_dead_sessions_agent_worktree_goes_an_hour_after_its_lock_is_gone(self) -> None:
        path = self.tree("agent-k1", "agent/claude/k1", idle_hours=0.5)
        sh("git", "worktree", "lock", "--reason", "claude agent k1 (pid 4242)", path, cwd=self.main)
        self.age(path, 0.5)
        with mock.patch.object(WT, "pid_running", return_value=False):
            self.sweep()
            self.assertTrue(os.path.isdir(path), "under an hour since its last use")
            self.age(path, 1.5)
            self.sweep()
        self.assertFalse(os.path.isdir(path))

    def test_a_detached_agent_worktree_on_main_goes_after_an_hour(self) -> None:
        path = self.tree("agent-h1", None, idle_hours=2)
        lines = self.sweep()
        self.assertFalse(os.path.isdir(path), lines)
        self.assertTrue(any(l.startswith(f"removed {path}") and "detached, commit on origin" in l for l in lines))

    def test_the_main_checkout_is_never_removed(self) -> None:
        self.age(self.main, 48)
        self.sweep()
        self.assertTrue(os.path.isdir(self.main + "/.git"))


class NoPr(Trees):
    def entries(self) -> dict[str, dict]:
        report: list[dict] = []
        self.sweep(dry_run=True, report=report)
        return {e["path"]: e for e in report}

    def merged_with_submodule(self) -> str:
        """A worktree an hour and a half idle on origin/main with ext/sub checked out from the main checkout's copy."""
        src = self.base + "/subsrc"
        sh("git", "init", "-q", "-b", "main", src, cwd=self.base)
        sh(
            "git",
            "-c",
            "user.email=t@example.invalid",
            "-c",
            "user.name=t",
            "commit",
            "-qm",
            "s",
            "--allow-empty",
            cwd=src,
        )
        sh("git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", src, "ext/sub", cwd=self.main)
        sh("git", "commit", "-q", "-m", "submodule", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "main", cwd=self.main)
        path = self.tree("hk-merged-note", "agent/claude/hk-merged-note", idle_hours=1.5)
        sh("git", "-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init", cwd=path)
        self.age(path, 1.5)
        return path

    def test_an_empty_worktree_over_an_hour_old_goes_with_its_submodule_and_branch(self) -> None:
        path = self.merged_with_submodule()
        lines = self.sweep()
        self.assertIn(
            f"removed {path} (agent/claude/hk-merged-note, no PR, nothing beyond origin/main, untouched 1 hour(s))",
            lines,
        )
        self.assertFalse(os.path.isdir(path))
        self.assertIsNone(WT.branch_head("agent/claude/hk-merged-note", self.main))

    def test_a_submodule_commit_only_the_main_checkouts_copy_holds_does_not_keep_the_worktree(self) -> None:
        path = self.merged_with_submodule()
        sub = path + "/ext/sub"
        for ref in sh("git", "for-each-ref", "--format=%(refname)", "refs/remotes/", cwd=sub).split():
            sh("git", "update-ref", "-d", ref, cwd=sub)  # why: as a clone whose refs came from the main copy
        lines = self.sweep()
        self.assertIn(
            f"removed {path} (agent/claude/hk-merged-note, no PR, nothing beyond origin/main, untouched 1 hour(s))",
            lines,
        )
        self.assertFalse(os.path.isdir(path))

    def test_a_no_pr_branch_is_forced_only_when_its_commit_is_on_a_remote_branch(self) -> None:
        tree = WT.Worktree("/gone", "abc", "agent/claude/x", note=RULES.Note(RULES.NO_PR))
        git = mock.Mock(return_value="")
        with (
            mock.patch.object(WT, "git", git),
            mock.patch.object(WT, "branch_head", return_value="abc"),
            mock.patch.object(WT, "on_remote", side_effect=[True, False]),
        ):
            WT.after_removal(tree, "/repo")
            WT.after_removal(tree, "/repo")
            WT.after_removal(WT.Worktree("/gone", "abc", "agent/claude/x", note=RULES.Note("merged")), "/repo")
        self.assertEqual(
            [c.args for c in git.call_args_list if c.args[0] == "branch"],
            [("branch", flag, "agent/claude/x") for flag in ("-D", "-d", "-D")],
        )

    def test_a_no_pr_branch_on_origin_main_goes_when_local_main_lags(self) -> None:
        # why: HK-L9 review: git branch -d in the main checkout measures a branch with no upstream against local main
        Path(self.main, "b.txt").write_text("b\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "ahead", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "main", cwd=self.main)
        sh("git", "reset", "-q", "--hard", "HEAD~1", cwd=self.main)
        path = self.tree("hk-lag", "agent/claude/hk-lag")
        lines = self.sweep()
        self.assertFalse(os.path.isdir(path))
        self.assertFalse(any("branch delete failed" in line for line in lines), lines)
        self.assertIsNone(WT.branch_head("agent/claude/hk-lag", self.main))

    def test_under_an_hour_it_waits_and_is_listed_with_its_since_time(self) -> None:
        path = self.tree("hk-fresh", "agent/claude/hk-fresh", idle_hours=0.5)
        line = f"waiting {path} (agent/claude/hk-fresh): fresh, no PR yet; removed once untouched for 1 hour(s)"
        self.assertIn(line, self.sweep())
        self.assertTrue(os.path.isdir(path))
        got = self.entries()[path]
        self.assertEqual((got["action"], got["reason"]), ("waiting", "fresh"))
        self.assertIsNotNone(got["since"])

    def test_a_commit_ahead_is_kept_and_listed(self) -> None:
        path = self.tree("hk-ahead", "agent/claude/hk-ahead")
        sh("git", "commit", "-q", "--allow-empty", "-m", "mine", cwd=path)
        self.age(path, 2)
        self.assertIn(f"kept {path} (agent/claude/hk-ahead): no PR yet, and commits not on origin/main", self.sweep())
        self.assertTrue(os.path.isdir(path))
        self.assertEqual(self.entries()[path]["action"], "kept")

    def test_changes_keep_it_and_it_is_listed(self) -> None:
        path = self.tree("hk-dirty", "agent/claude/hk-dirty")
        Path(path, "new.txt").write_text("new\n")
        self.age(path, 2)
        line = f"kept {path} (agent/claude/hk-dirty): no PR yet, and uncommitted or untracked changes"
        self.assertIn(line, self.sweep())
        self.assertTrue(os.path.isdir(path))

    def test_no_worktree_under_the_folder_is_missing_from_the_json(self) -> None:
        paths = [
            self.tree("fresh", "agent/claude/fresh", idle_hours=0.2),
            self.tree("old", "agent/claude/old"),
            self.tree("open-pr", "agent/claude/open-pr"),
            self.tree("ahead", "agent/claude/ahead"),
            self.tree("review-5", None, idle_hours=0.2),
        ]
        sh("git", "commit", "-q", "--allow-empty", "-m", "mine", cwd=paths[3])
        self.open = frozenset({"agent/claude/open-pr"})
        out = io.StringIO()
        with (
            self.github(),
            mock.patch.object(WT, "ROOT", Path(self.main)),
            mock.patch.object(WT.shutil, "which", lambda name: "/usr/bin/gh"),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(WT.main(["sweep", "--dry-run", "--json"]), 0)
        listed = {e["path"] for e in json.loads(out.getvalue())["entries"]}
        home = Path(self.main, ".claude/worktrees")
        self.assertEqual(listed, {str(p) for p in home.iterdir()})
        self.assertEqual(len(listed), len(paths))


class Rule(unittest.TestCase):
    """nothing_unique_since on its own: each read is made only when the earlier ones pass."""

    NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)

    def probe(self, on_base=True, stopped=False, idle=timedelta(hours=2), dirty=False) -> RULES.Probe:
        return RULES.Probe(lambda: on_base, lambda: stopped, lambda: self.NOW - idle, lambda: dirty)

    def test_github_is_asked_only_for_a_branch_that_got_that_far(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "agent-x")
            os.mkdir(path)
            asked: list[int] = []

            def opened() -> frozenset[str]:
                asked.append(1)
                return frozenset()

            self.assertIsNone(RULES.nothing_unique_since(path, "b", self.probe(on_base=False), opened, self.NOW))
            self.assertIsNone(
                RULES.nothing_unique_since(path, "b", self.probe(idle=timedelta(minutes=5)), opened, self.NOW)
            )
            self.assertEqual(asked, [])
            self.assertEqual(
                RULES.nothing_unique_since(path, "b", self.probe(), opened, self.NOW), self.NOW - timedelta(hours=2)
            )
            self.assertEqual(asked, [1])
            self.assertIsNone(RULES.nothing_unique_since(path, "b", self.probe(dirty=True), opened, self.NOW))
            on_remote = RULES.Probe(
                lambda: False, lambda: False, lambda: self.NOW - timedelta(hours=2), lambda: False, lambda: True
            )
            self.assertEqual(
                RULES.nothing_unique_since(path, "b", on_remote, opened, self.NOW), self.NOW - timedelta(hours=2)
            )

    def test_no_pr_verdicts_carry_their_reason_code(self) -> None:
        self.assertEqual(worktree_closed.NONE.code, "closed")
        with tempfile.TemporaryDirectory() as tmp:
            codes = {
                state: RULES.no_pr(tmp, "origin/main", state, self.probe(), self.NOW).code
                for state in (None, "open", "earlier", "none")
            }
            self.assertEqual(codes, {None: "unknown", "open": "open-pr", "earlier": "idle", "none": "no-pr"})
            gone = RULES.no_pr(tmp, "origin/main", "none", self.probe(), self.NOW)
            self.assertEqual(gone.when, self.NOW - timedelta(hours=2))
            fresh = RULES.no_pr(tmp, "origin/main", "none", self.probe(idle=timedelta(minutes=20)), self.NOW)
            self.assertEqual((fresh.when, fresh.wait, fresh.code), (None, True, "fresh"))
        self.assertEqual(RULES.no_pr("/no/such/dir", "origin/main", "none", self.probe(), self.NOW).why, "")

    def test_pr_state_reads_the_three_lists(self) -> None:
        closed = {"b": [{"number": 1}]}
        self.assertEqual(RULES.pr_state("b", [], {}, frozenset({"b"})), "open")
        self.assertEqual(RULES.pr_state("b", [], closed, frozenset()), "earlier")
        self.assertEqual(RULES.pr_state("b", [{"x": 1}], {}, frozenset()), "earlier")
        self.assertEqual(RULES.pr_state("b", [], {}, frozenset()), "none")
        for merged, shut, opened in ((None, {}, frozenset()), ([], None, frozenset()), ([], {}, None)):
            self.assertIsNone(RULES.pr_state("b", merged, shut, opened))

    def test_idle_limit_and_words(self) -> None:
        self.assertEqual(RULES.idle_limit("/r/.claude/worktrees/agent-abc/"), RULES.IDLE_AGENT)
        self.assertEqual(RULES.idle_limit("/r/.claude/worktrees/ux-lane"), RULES.IDLE_OTHER)
        self.assertEqual(RULES.idle_words("/x/agent-1"), "1 hour(s)")
        self.assertEqual(RULES.idle_limit("/r/.claude/worktrees/wf_41171a05-ec9-1"), RULES.IDLE_AGENT)
        self.assertEqual(RULES.idle_limit("/r/.claude/worktrees/review-1803"), RULES.IDLE_AGENT)
        self.assertEqual(RULES.idle_words("/x/topic"), "6 hour(s)")

    def test_non_json_from_gh_is_no_answer(self) -> None:
        for out in ("<html>rate limited</html>", '[{"number": 1}]', '{"a": 1}', "[1]"):
            done = subprocess.CompletedProcess([], 0, out, "")
            with mock.patch.object(RULES.subprocess, "run", return_value=done):
                self.assertIsNone(RULES.merged_by_branch("/r"), out)
        for out in ("not json", '{"a": 1}'):
            done = subprocess.CompletedProcess([], 0, out, "")
            with mock.patch.object(RULES.subprocess, "run", return_value=done):
                self.assertIsNone(RULES.merged_prs("agent/x", "/r"), out)
                self.assertIsNone(RULES.open_branches("/r"), out)

    def test_open_branches_from_gh(self) -> None:
        done = subprocess.CompletedProcess([], 0, '[{"headRefName": "agent/claude/a"}]', "")
        with mock.patch.object(RULES.subprocess, "run", return_value=done):
            self.assertEqual(RULES.open_branches("/r"), frozenset({"agent/claude/a"}))
            self.assertIsNone(RULES.open_branches("/r", limit=1), "a full list may hide a branch")
        with mock.patch.object(RULES.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "x")):
            self.assertIsNone(RULES.open_branches("/r"))
        with mock.patch.object(RULES.subprocess, "run", side_effect=OSError("no gh")):
            self.assertIsNone(RULES.open_branches("/r"))

    def test_any_git_failure_is_a_rescue_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RULES.RescueError, "^git read-tree: .*not a git"):
                RULES.working_tree(tmp)
        with self.assertRaisesRegex(RULES.RescueError, "^git show: .*null"):
            RULES._git_bytes("show", "a\0b", cwd=ROOT)  # why: a NUL in an argument is a ValueError


if __name__ == "__main__":
    unittest.main()
