"""make land (tools/agent/land.py): refusals, auto-merge, the wait for the merge, main's push run, the result line.

GitHub is a fake: an injected callable answers each gh call from a FakeGitHub, and one test puts a fake gh script on
PATH. Nothing here reaches the network or merges a real PR.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest import mock

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HEAD = "a" * 40
NEW_HEAD = "b" * 40
MERGE = "d" * 40
MAIN = "c" * 40
SLUG = "owner/repo"
ENV = mock.patch.dict(os.environ, {"HART_CI_REPO": SLUG})


def setUpModule() -> None:
    ENV.start()


def tearDownModule() -> None:
    ENV.stop()


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


LAND = load(ROOT / "tools/agent/land.py", "hart_land_test")


def check(status: str, conclusion: str = "") -> list[dict[str, str]]:
    return [{"__typename": "CheckRun", "name": "check", "status": status, "conclusion": conclusion}]


def push_run(status: str, conclusion: str = "", sha: str = MERGE) -> dict[str, object]:
    return {"databaseId": 90, "headSha": sha, "status": status, "conclusion": conclusion,
            "url": "https://example.test/run/90"}


@dataclass
class FakeGitHub:
    pr: dict[str, Any] = field(default_factory=lambda: {
        "state": "OPEN", "headRefOid": HEAD, "headRefName": "agent/x", "mergeable": "MERGEABLE",
        "baseRefName": "main", "isDraft": False, "autoMergeRequest": None, "mergeCommit": None,
        "statusCheckRollup": check("IN_PROGRESS"),
        "files": [{"path": "www/index.html"}, {"path": "jmri/layouts/hart/output/tables.xml"}]})
    before: list[dict[str, Any]] = field(default_factory=list)      # changes for the reads before arming
    polls: list[dict[str, Any]] = field(default_factory=list)
    updates: list[dict[str, Any]] = field(default_factory=list)
    arm_errors: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    disable_error: str = ""
    push_runs: list[list[dict[str, object]]] = field(default_factory=lambda: [[push_run("completed", "success")]])
    calls: list[list[str]] = field(default_factory=list)
    main_conclusion: str = "success"
    armed: bool = False

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args == ["api", f"repos/{SLUG}/commits/main"]:
            return json.dumps({"sha": MAIN})
        if args[:1] == ["api"] and "actions/workflows/check.yml/runs" in " ".join(args):
            return json.dumps({"total_count": 1, "workflow_runs": [{
                "id": 1, "run_number": 1, "head_sha": MAIN, "event": "push", "head_branch": "main",
                "path": ".github/workflows/check.yml", "status": "completed", "conclusion": self.main_conclusion,
                "html_url": "https://example.test/main/1"}]})
        if args[:2] == ["pr", "view"]:
            if not self.armed and self.before:
                self.pr.update(self.before.pop(0))
            elif self.armed:
                self.pr.update(self.polls.pop(0) if len(self.polls) > 1 else (self.polls[0] if self.polls else {
                    "state": "MERGED", "mergeCommit": {"oid": MERGE}, "statusCheckRollup": check("COMPLETED", "SUCCESS")}))
            return json.dumps(self.pr)
        if args[:2] == ["pr", "ready"]:
            self.pr["isDraft"] = False
            return ""
        if args[:2] == ["pr", "merge"] and "--disable-auto" in args:
            self.pr["autoMergeRequest"], self.armed = None, False
            if self.disable_error:
                raise LAND.LandError(self.disable_error)
            return ""
        if args[:2] == ["pr", "merge"] and self.arm_errors:
            error, change = self.arm_errors.pop(0)
            self.pr.update(change)
            raise LAND.LandError(error)
        if args[:2] == ["pr", "update-branch"]:
            assert args == ["pr", "update-branch", "12"], "a merge, never --rebase"
            change = self.updates.pop(0)
            if "error" in change:
                raise LAND.LandError(change["error"])
            self.pr.update(change)
            return ""
        if args[:2] == ["pr", "merge"]:
            assert "--admin" not in args
            self.pr["autoMergeRequest"], self.armed = {"enabledAt": "now"}, True
            return ""
        if args[:2] == ["run", "list"]:
            return json.dumps(self.push_runs.pop(0) if len(self.push_runs) > 1 else self.push_runs[0])
        raise AssertionError(f"unexpected gh call {args}")

    def merge_call(self) -> list[str] | None:
        return next((c for c in self.calls if c[:2] == ["pr", "merge"] and "--disable-auto" not in c), None)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def lander(gh: FakeGitHub, **kw: Any) -> Any:
    clock = Clock()
    return LAND.Lander(gh=gh, sleep=clock.sleep, clock=clock, poll=30, **kw)


def land(gh: FakeGitHub, **kw: Any) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = lander(gh).land(12, **kw)
    return code, buf.getvalue()


class Refusals(unittest.TestCase):
    def assert_refused(self, gh: FakeGitHub, words: str) -> str:
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn(words, out)
        self.assertIn("Nothing was merged", out)
        self.assertIsNone(gh.merge_call(), "auto-merge is never armed")
        return out

    def test_closed_pr(self) -> None:
        gh = FakeGitHub()
        gh.pr["state"] = "CLOSED"
        self.assert_refused(gh, "PR #12 is CLOSED, not open")

    def test_base_not_main(self) -> None:
        gh = FakeGitHub()
        gh.pr["baseRefName"] = "release"
        self.assert_refused(gh, "targets 'release', not main")

    def test_conflict_is_refused_naming_the_branch(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeable"] = "CONFLICTING"
        self.assert_refused(gh, "conflicts with main: merge origin/main into agent/x and push (make sync-main; "
                                "gh pr update-branch 12 once nothing conflicts)")

    def test_unknown_mergeable_is_read_again_until_known(self) -> None:
        gh = FakeGitHub(before=[{"mergeable": "UNKNOWN"}, {"mergeable": "UNKNOWN"}, {"mergeable": "CONFLICTING"}])
        gh.pr["mergeable"] = "UNKNOWN"
        self.assert_refused(gh, "conflicts with main")
        self.assertEqual(sum(c[:2] == ["pr", "view"] for c in gh.calls), 3)

    def test_mergeable_never_known(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeable"] = "UNKNOWN"
        self.assert_refused(gh, f"after {LAND.MERGEABLE_WAIT} s")

    def test_main_red_is_refused_before_arming(self) -> None:
        gh = FakeGitHub(main_conclusion="failure")
        gh.pr["isDraft"] = True
        self.assert_refused(gh, f"main is red ({MAIN[:12]}): no merges. Main red: give no go")
        self.assertFalse(any(c[:2] == ["pr", "ready"] for c in gh.calls), "a draft stays a draft")

    def test_main_green_is_a_line_and_the_land_goes_on(self) -> None:
        code, out = land(FakeGitHub(), watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"main red check: main's push run for {MAIN[:12]} passed", out)


class Merging(unittest.TestCase):
    def test_auto_merge_is_armed_with_the_head(self) -> None:
        gh = FakeGitHub()
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(gh.merge_call(), ["pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD])
        self.assertIn(f"Merged #12: {MERGE}", out)

    def test_squash_only_when_asked(self) -> None:
        gh = FakeGitHub()
        land(gh, squash=True, watch_main=False)
        self.assertIn("--squash", gh.merge_call() or [])
        self.assertNotIn("--merge", gh.merge_call() or [])

    def test_a_draft_is_marked_ready_before_auto_merge(self) -> None:
        gh = FakeGitHub()
        gh.pr["isDraft"] = True
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        verbs = [c[:2] for c in gh.calls if c[:2] in (["pr", "ready"], ["pr", "merge"])]
        self.assertEqual(verbs, [["pr", "ready"], ["pr", "merge"]])
        self.assertIn("PR #12 marked ready", out)

    def test_not_a_draft_is_never_marked_ready(self) -> None:
        gh = FakeGitHub()
        land(gh, watch_main=False)
        self.assertFalse(any(c[:2] == ["pr", "ready"] for c in gh.calls))

    def test_merged_after_a_long_pending_check(self) -> None:
        hours = int(5 * 3600 / 30)        # five hours of polls while `check` is queued, then running
        gh = FakeGitHub(polls=[{"statusCheckRollup": check("QUEUED")}] * (hours // 2) +
                        [{"statusCheckRollup": check("IN_PROGRESS")}] * (hours // 2) +
                        [{"state": "MERGED", "mergeCommit": {"oid": MERGE}}])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Merged #12: {MERGE}", out)
        beats = [line for line in out.splitlines() if "waiting for the merge" in line]
        self.assertGreater(len(beats), 50, "a heartbeat line every few minutes")
        self.assertLess(len(beats), hours // 5)
        self.assertIn("`check` queued", beats[0])

    def test_a_new_head_is_armed_again_with_its_own_sha(self) -> None:
        gh = FakeGitHub(polls=[{"headRefOid": NEW_HEAD}, {"statusCheckRollup": check("COMPLETED", "SUCCESS"),
                                                          "state": "MERGED", "mergeCommit": {"oid": MERGE}}])
        code, out = land(gh, squash=True, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"head moved to {NEW_HEAD[:12]}", out)
        arms = [c for c in gh.calls if c[:2] == ["pr", "merge"]]
        self.assertEqual(arms, [["pr", "merge", "12", "--auto", "--squash", "--match-head-commit", sha]
                                for sha in (HEAD, NEW_HEAD)])
        self.assertIn(f"auto-merge armed on #12 at {NEW_HEAD[:12]}", out)

    def test_a_cancelled_or_skipped_check_waits_for_a_rerun(self) -> None:
        for conclusion in ("CANCELLED", "SKIPPED"):
            with self.subTest(conclusion=conclusion):
                gh = FakeGitHub(polls=[{"statusCheckRollup": check("COMPLETED", conclusion)},
                                       {"state": "MERGED", "mergeCommit": {"oid": MERGE}}])
                code, out = land(gh, watch_main=False)
                self.assertEqual(code, 0, out)
                self.assertNotIn("--disable-auto", sum(gh.calls, []))

    def test_the_newest_check_decides(self) -> None:
        old = {"name": "check", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "2026-12-04T10:00:00Z",
               "completedAt": "2026-12-04T10:05:00Z"}
        new = {"name": "check", "status": "IN_PROGRESS", "conclusion": "", "startedAt": "2026-12-04T11:00:00Z"}
        self.assertEqual(LAND.check_state({"statusCheckRollup": [new, old]}), ("IN_PROGRESS", ""))
        self.assertEqual(LAND.check_state({"statusCheckRollup": [old]}), ("COMPLETED", "FAILURE"))
        self.assertEqual(LAND.check_state({"statusCheckRollup": []}), ("", ""))

    def test_one_read_without_auto_merge_then_the_merge_is_a_merge(self) -> None:
        gh = FakeGitHub(polls=[{"autoMergeRequest": None}, {"state": "MERGED", "mergeCommit": {"oid": MERGE}}])
        gh.polls[0]["autoMergeRequest"] = None
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Merged #12: {MERGE}", out)

    def test_a_network_error_while_waiting_reads_again(self) -> None:
        gh = FakeGitHub()
        answers = iter([LAND.LandError("gh pr view failed (exit 1): dial tcp: i/o timeout")])

        def flaky(args: list[str]) -> str:
            if args[:2] == ["pr", "view"] and gh.pr["autoMergeRequest"] is not None:
                err = next(answers, None)
                if err is not None:
                    raise err
            return gh(args)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LAND.Lander(gh=flaky, sleep=lambda s: None, clock=lambda: 0.0).land(12, watch_main=False)
        self.assertEqual(code, 0, buf.getvalue())
        self.assertIn("reading again at the next poll", buf.getvalue())


class Stops(unittest.TestCase):
    def test_check_failed_turns_auto_merge_off(self) -> None:
        gh = FakeGitHub(polls=[{"statusCheckRollup": check("COMPLETED", "FAILURE")}])
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn(f"`check` on {HEAD[:12]} ended failure: not merged; auto-merge turned off", out)
        self.assertIn(["pr", "merge", "12", "--disable-auto"], gh.calls)

    def test_a_conflict_while_waiting_turns_auto_merge_off(self) -> None:
        gh = FakeGitHub(polls=[{"mergeable": "CONFLICTING"}])
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn("merge origin/main into agent/x and push (make sync-main; gh pr update-branch", out)
        self.assertIn(["pr", "merge", "12", "--disable-auto"], gh.calls)

    def test_auto_merge_turned_off_on_github(self) -> None:
        gh = FakeGitHub(polls=[{"autoMergeRequest": None}])
        gh.polls[0]["autoMergeRequest"] = None
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn("was turned off on GitHub", out)


THIRD_HEAD = "e" * 40
PASSED = {"statusCheckRollup": check("COMPLETED", "SUCCESS"), "mergeStateStatus": "CLEAN"}


def new_head(sha: str) -> dict[str, Any]:
    return {"headRefOid": sha, "mergeStateStatus": "BLOCKED", "statusCheckRollup": check("IN_PROGRESS")}


def behind() -> FakeGitHub:
    gh = FakeGitHub()
    gh.pr["mergeStateStatus"] = "BEHIND"
    return gh


class UpToDate(unittest.TestCase):
    def updates(self, gh: FakeGitHub) -> list[list[str]]:
        return [c for c in gh.calls if c[:2] == ["pr", "update-branch"]]

    def arms(self, gh: FakeGitHub) -> list[str]:
        return [c[-1] for c in gh.calls if c[:2] == ["pr", "merge"] and "--match-head-commit" in c]

    def test_behind_is_updated_checked_and_armed_on_the_new_head(self) -> None:
        gh = behind()
        gh.updates = [new_head(NEW_HEAD)]
        gh.before = [{}, {}, PASSED]
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.updates(gh), [["pr", "update-branch", "12"]])
        self.assertEqual(self.arms(gh), [NEW_HEAD], "armed only after `check` passed on the updated head")
        self.assertIn(f"`check` passed on the updated head {NEW_HEAD[:12]}", out)
        self.assertIn(f"Merged #12: {MERGE}", out)
        self.assertIn("main's push run 90 passed", out)

    def test_main_moving_again_while_check_runs_updates_again(self) -> None:
        gh = behind()
        gh.updates = [new_head(NEW_HEAD), new_head(THIRD_HEAD)]
        gh.before = [{}, {**PASSED, "mergeStateStatus": "BEHIND"}, PASSED]
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.updates(gh)), 2)
        self.assertEqual(self.arms(gh), [THIRD_HEAD])
        self.assertIn("update-branch 2 of at most 5", out)

    def test_main_moving_every_round_stops_after_the_bound(self) -> None:
        gh = behind()
        heads = [f"{i:x}" * 40 for i in range(1, LAND.UPDATE_ROUNDS + 1)]
        gh.updates = [new_head(h) for h in heads]
        gh.before = [{}] + [{**PASSED, "mergeStateStatus": "BEHIND"}] * LAND.UPDATE_ROUNDS
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(len(self.updates(gh)), LAND.UPDATE_ROUNDS)
        self.assertIn(f"main moved again after {LAND.UPDATE_ROUNDS} updates of PR #12", out)
        self.assertIn("Nothing was merged", out)
        self.assertEqual(self.arms(gh), [])

    def test_an_update_conflict_stops_with_the_local_merge(self) -> None:
        gh = behind()
        gh.updates = [{"error": "gh pr update-branch failed (exit 1): merge conflict between base and head"}]
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("merge conflict", out)
        self.assertIn("merge origin/main into agent/x and push (make sync-main", out)
        self.assertEqual(self.arms(gh), [])

    def test_dirty_is_a_conflict_before_any_update(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeStateStatus"] = "DIRTY"
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("conflicts with main: merge origin/main into agent/x", out)
        self.assertEqual(self.updates(gh), [])

    def test_check_failing_on_the_updated_head_stops(self) -> None:
        gh = behind()
        gh.updates = [new_head(NEW_HEAD)]
        gh.before = [{}, {"statusCheckRollup": check("COMPLETED", "FAILURE")}]
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn(f"`check` on {NEW_HEAD[:12]} ended failure", out)
        self.assertEqual(self.arms(gh), [])

    def test_main_red_refuses_before_any_update(self) -> None:
        gh = behind()
        gh.main_conclusion = "failure"
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("main is red", out)
        self.assertEqual(self.updates(gh), [])

    def test_falling_behind_while_armed_turns_auto_merge_off_updates_and_arms_again(self) -> None:
        gh = FakeGitHub(polls=[{"mergeStateStatus": "BEHIND"}, {"state": "MERGED", "mergeCommit": {"oid": MERGE}}])
        gh.updates = [{**new_head(NEW_HEAD), **PASSED}]
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        verbs = [c[3] if c[:2] == ["pr", "merge"] else c[1] for c in gh.calls if c[0] == "pr" and c[1] != "view"]
        self.assertEqual(verbs, ["--auto", "--disable-auto", "update-branch", "--auto"])
        self.assertEqual(self.arms(gh), [HEAD, NEW_HEAD])
        self.assertIn(f"Merged #12: {MERGE}", out)

    def test_a_network_error_on_update_reads_again_and_retries(self) -> None:
        gh = behind()
        gh.updates = [{"error": "gh pr update-branch failed (exit 1): dial tcp: i/o timeout"}, new_head(NEW_HEAD)]
        gh.before = [{}, {}, {}, PASSED]
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.updates(gh)), 2)
        self.assertIn("i/o timeout; reading PR #12 again", out)
        self.assertIn("update-branch 1 of at most 5", out)
        self.assertEqual(self.arms(gh), [NEW_HEAD])

    def test_head_modified_on_update_reads_the_new_head(self) -> None:
        gh = behind()
        gh.updates = [{"error": "gh pr update-branch failed (exit 1): Head branch was modified. Review and try again."}]
        gh.before = [{}, {"headRefOid": NEW_HEAD, "mergeStateStatus": "CLEAN"}]
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.arms(gh), [NEW_HEAD])

    def test_retries_on_update_are_bounded(self) -> None:
        gh = behind()
        gh.updates = [{"error": "gh pr update-branch failed (exit 1): dial tcp: i/o timeout"}] * (LAND.GH_RETRIES + 1)
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(len(self.updates(gh)), LAND.GH_RETRIES + 1)
        self.assertNotIn("make sync-main", out, "a network error is not a conflict")

    def test_another_update_error_is_said_alone(self) -> None:
        gh = behind()
        gh.updates = [{"error": "gh pr update-branch failed (exit 1): HTTP 403: Resource not accessible"}]
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("HTTP 403: Resource not accessible. Nothing was merged", out)
        self.assertNotIn("make sync-main", out)

    def test_any_other_conclusion_on_the_updated_head_stops(self) -> None:
        for conclusion in ("CANCELLED", "SKIPPED", "NEUTRAL", "ACTION_REQUIRED", "STALE"):
            with self.subTest(conclusion=conclusion):
                gh = behind()
                gh.updates = [new_head(NEW_HEAD)]
                gh.before = [{}, {"statusCheckRollup": check("COMPLETED", conclusion)}]
                code, out = land(gh)
                self.assertEqual(code, LAND.REFUSED_EXIT, out)
                self.assertIn(f"`check` on {NEW_HEAD[:12]} ended {conclusion.lower()}", out)

    def test_check_never_starting_on_the_updated_head_stops(self) -> None:
        gh = behind()
        gh.updates = [{**new_head(NEW_HEAD), "statusCheckRollup": []}]
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn(f"`check` has not started on {NEW_HEAD[:12]} after {LAND.REGISTER_WAIT} s", out)

    def test_check_never_starting_while_armed_stops(self) -> None:
        gh = FakeGitHub(polls=[{"statusCheckRollup": []}])
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn(f"`check` has not started on {HEAD[:12]}", out)
        self.assertIn(["pr", "merge", "12", "--disable-auto"], gh.calls)

    def test_a_push_in_the_gap_before_arming_arms_the_new_head(self) -> None:
        gh = FakeGitHub(arm_errors=[("gh pr merge failed (exit 1): Head branch was modified. Review and try the "
                                     "merge again.", {"headRefOid": NEW_HEAD})])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.arms(gh), [HEAD, NEW_HEAD])
        self.assertIn(f"auto-merge armed on #12 at {NEW_HEAD[:12]}", out)

    def test_arming_retries_are_bounded(self) -> None:
        moved: tuple[str, dict[str, Any]] = ("gh pr merge failed (exit 1): Head branch was modified.", {})
        gh = FakeGitHub(arm_errors=[moved] * (LAND.GH_RETRIES + 1))
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(len(self.arms(gh)), LAND.GH_RETRIES + 1)

    def test_auto_merge_already_off_counts_as_turned_off(self) -> None:
        gh = FakeGitHub(polls=[{"statusCheckRollup": check("COMPLETED", "FAILURE")}],
                        disable_error="gh pr merge failed (exit 1): auto-merge is not enabled for this pull request")
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("ended failure: not merged; auto-merge turned off", out)

    def test_a_failed_check_stops_before_a_behind_pr_is_updated(self) -> None:
        gh = FakeGitHub(polls=[{"mergeStateStatus": "BEHIND", "statusCheckRollup": check("COMPLETED", "FAILURE")}])
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(self.updates(gh), [])

    def test_unknown_merge_state_is_read_again(self) -> None:
        gh = FakeGitHub(before=[{}, {"mergeStateStatus": "BEHIND"}, PASSED])
        gh.pr["mergeStateStatus"] = "UNKNOWN"
        gh.updates = [new_head(NEW_HEAD)]
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.arms(gh), [NEW_HEAD])

    def test_unknown_merge_state_for_long_arms_the_head(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeStateStatus"] = "UNKNOWN"
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(sum(c[:2] == ["pr", "view"] for c in gh.calls), 1 + LAND.STATE_READS + 1)
        self.assertEqual(self.arms(gh), [HEAD])

    def test_clean_and_passed_but_not_merged_is_armed_again(self) -> None:
        clean = {"mergeStateStatus": "CLEAN", "statusCheckRollup": check("COMPLETED", "SUCCESS")}
        gh = FakeGitHub(polls=[clean] * 8 + [{"state": "MERGED", "mergeCommit": {"oid": MERGE}}])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        verbs = [c[3] for c in gh.calls if c[:2] == ["pr", "merge"]]
        self.assertEqual(verbs, ["--auto", "--disable-auto", "--auto"])
        self.assertEqual(self.arms(gh), [HEAD, HEAD])
        self.assertIn(f"auto-merge off and on again (1 of at most {LAND.REARMS})", out)

    def test_never_merged_while_clean_stops_after_the_re_arms(self) -> None:
        clean = {"mergeStateStatus": "CLEAN", "statusCheckRollup": check("COMPLETED", "SUCCESS")}
        gh = FakeGitHub(polls=[clean])
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(len(self.arms(gh)), 1 + LAND.REARMS)
        self.assertIn(f"GitHub has not merged PR #12, clean with `check` passed on {HEAD[:12]}, after "
                      f"{LAND.REARMS} re-arms", out)
        self.assertEqual(gh.calls[-1], ["pr", "merge", "12", "--disable-auto"])

    def test_clean_while_check_runs_is_left_alone(self) -> None:
        merged = {"state": "MERGED", "mergeCommit": {"oid": MERGE}}
        gh = FakeGitHub(polls=[{"mergeStateStatus": "CLEAN"}] * 20 + [merged])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.arms(gh)), 1)

    def test_up_to_date_is_never_updated(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeStateStatus"] = "CLEAN"
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.updates(gh), [])


class MainRun(unittest.TestCase):
    def test_main_green(self) -> None:
        code, out = land(FakeGitHub())
        self.assertEqual(code, 0, out)
        self.assertIn("main's push run 90 passed", out)

    def test_main_red_after_the_merge(self) -> None:
        gh = FakeGitHub(push_runs=[[], [push_run("in_progress")], [push_run("completed", "failure")]])
        code, out = land(gh)
        self.assertEqual(code, LAND.MAIN_RED_EXIT, out)
        self.assertIn("ended failure", out)
        self.assertIn("Main red: give no go", out)
        self.assertIn("--commit", next(c for c in gh.calls if c[:2] == ["run", "list"]))

    def test_a_run_for_another_sha_does_not_count(self) -> None:
        code, out = land(FakeGitHub(push_runs=[[push_run("completed", "failure", sha="e" * 40)]]))
        self.assertEqual(code, LAND.UNWATCHED_EXIT, out)
        self.assertIn("not watched to the end", out)

    def test_ships_line(self) -> None:
        lnd = lander(FakeGitHub())
        self.assertEqual(lnd.ships(["wiki/home.md"]), "ships: nothing")
        line = lnd.ships(["jmri/layouts/hart/output/tables.xml", "www/index.html", "wiki/home.md"])
        self.assertIn("layout hosts (jmri/layouts/hart/output/tables.xml)", line)
        self.assertIn("site (www/index.html)", line)
        self.assertNotIn("wiki/home.md", line)


class Ends(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def run_job(self, gh: Any, **kw: Any) -> tuple[int, str, Path, list[dict[str, Any]]]:
        tmp = self.tmp
        lnd = lander(gh, events=True, events_folder=tmp / "events", **kw)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LAND.run_job(lnd, 12, log_dir=tmp / "land")
        events = [json.loads(line) for f in (tmp / "events").glob("*.jsonl") for line in f.read_text().splitlines()]
        return code, buf.getvalue(), tmp / "land", events

    def test_an_exception_writes_the_result_line(self) -> None:
        def broken(args: list[str]) -> str:
            raise RuntimeError("gh exploded")

        code, out, logs, events = self.run_job(broken)
        self.assertEqual(code, 1, out)
        self.assertIn("STOP: RuntimeError: gh exploded. Nothing was merged.", out)
        self.assertTrue(out.rstrip().splitlines()[-1].startswith("land of #12 ended with exit 1"))
        self.assertEqual(json.loads((logs / "12.result").read_text())["code"], 1)
        self.assertEqual([(e["kind"], e["exit"]) for e in events], [("land", 1)])

    def test_an_exception_after_arming_is_unwatched(self) -> None:
        gh = FakeGitHub()

        def dies(args: list[str]) -> str:
            if args[:2] == ["pr", "view"] and gh.pr["autoMergeRequest"] is not None:
                raise KeyboardInterrupt
            return gh(args)

        code, out, logs, _ = self.run_job(dies)
        self.assertEqual(code, LAND.UNWATCHED_EXIT, out)
        self.assertIn("Auto-merge is armed: check PR #12 on GitHub", out)
        self.assertIn("land of #12 ended with exit 5", out)

    def test_a_signal_ends_with_a_result_line(self) -> None:
        def signalled(args: list[str]) -> str:
            LAND.on_signal(LAND.signal.SIGTERM, None)
            return ""

        code, out, logs, _ = self.run_job(signalled)
        self.assertEqual(code, 1, out)
        self.assertIn("stopped by signal SIGTERM", out)
        self.assertTrue((logs / "12.result").exists())

    def test_a_merge_is_a_merge_event_and_runs_housekeeping(self) -> None:
        got: list[dict[str, str]] = []

        def tidy(root: Path, **kw: str) -> list[str]:
            got.append(kw)
            self.assertFalse((self.tmp / "land/12.result").exists(), "the result comes after housekeeping")
            return ["swept 2"]

        (self.tmp / "land").mkdir()
        (self.tmp / "land/12.pid").write_text("1")
        code, out, logs, events = self.run_job(FakeGitHub(), housekeeping=tidy)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads((logs / "12.result").read_text())["code"], 0)
        self.assertFalse((logs / "12.pid").exists(), "the PID file goes with the result")
        self.assertEqual([(e["kind"], e["commit"]) for e in events], [("merge", MERGE)])
        self.assertIn(f"land of #12 ended with exit 0: merged {MERGE}, main green", out)
        self.assertEqual(got, [{"landed": "agent/x"}])
        self.assertIn("swept 2", out)

    def test_a_housekeeping_failure_leaves_the_exit_code(self) -> None:
        def broken(root: Path, **kw: str) -> list[str]:
            raise RuntimeError("sweep broke")

        code, out, _, _ = self.run_job(FakeGitHub(), housekeeping=broken)
        self.assertEqual(code, 0, out)
        self.assertIn("housekeeping not run (RuntimeError: sweep broke)", out)

    def test_a_refused_land_runs_no_housekeeping(self) -> None:
        gh = FakeGitHub()
        gh.pr["state"] = "CLOSED"
        called: list[Path] = []

        def tidy(root: Path, **kw: str) -> list[str]:
            called.append(root)
            return []

        code, _, _, _ = self.run_job(gh, housekeeping=tidy)
        self.assertEqual((code, called), (1, []))

    def test_the_real_after_land_loads(self) -> None:
        module = LAND.load_tool(ROOT / "tools/agent/housekeeping.py", "housekeeping")
        self.assertTrue(callable(getattr(module, "after_land", None)))


class Job(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))

    def sleeper(self, *argv: str) -> int:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", *argv])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc.pid

    def test_a_live_pid_counts_only_when_it_runs_land(self) -> None:
        (self.dir / "12.pid").write_text(str(self.sleeper("land.py")))
        self.assertIsNotNone(LAND.job_pid(12, self.dir))
        (self.dir / "12.pid").write_text(str(self.sleeper("other.py")))
        self.assertIsNone(LAND.job_pid(12, self.dir), "a reused PID is not the land job")
        (self.dir / "12.pid").write_text("999999")
        self.assertIsNone(LAND.job_pid(12, self.dir))

    def test_detach_starts_one_job_and_wait_reads_its_result(self) -> None:
        spawned: list[list[str]] = []
        job = self.sleeper("land.py")

        def spawn(argv: list[str], **kw: Any) -> SimpleNamespace:
            spawned.append(argv)
            return SimpleNamespace(pid=job)

        a = SimpleNamespace(pr=12, poll=15.0, squash=False, no_watch_main=False)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(LAND.detach(a, self.dir, spawn), 0)
            self.assertEqual(LAND.detach(a, self.dir, spawn), 0)
        self.assertEqual(len(spawned), 1, "a PR whose job runs is not started again")
        self.assertIn("--watch", spawned[0])
        self.assertIn("already has a land job", out.getvalue())
        (self.dir / "12.result").write_text(json.dumps({"code": 4, "at": 1}))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(LAND.wait(12, self.dir, sleep=lambda s: None), 4)

    def test_wait_with_no_job_and_no_result(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(LAND.wait(12, self.dir, sleep=lambda s: None), 2)
        self.assertIn("no result for a land of #12", out.getvalue())


class Runner(unittest.TestCase):
    def test_gh_on_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "gh"
            fake.write_text('#!/bin/sh\nif [ "$1" = fail ]; then echo boom >&2; exit 3; fi\necho "args: $*"\n',
                            encoding="utf-8")
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            with mock.patch.dict(os.environ, {"PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"}):
                self.assertEqual(LAND.run_gh(["pr", "view", "1"]).strip(), "args: pr view 1")
                with self.assertRaisesRegex(LAND.LandError, "exit 3.*boom"):
                    LAND.run_gh(["fail"])

    def test_help_and_bad_call(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(LAND.main(["--help"]), 0)
            self.assertEqual(LAND.main([]), 2)
            self.assertEqual(LAND.main(["twelve"]), 2)


if __name__ == "__main__":
    unittest.main()
