"""factory/agent/land.py keeps a PR up to date with main before it merges (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from land_case import (  # noqa: E402
    BEHIND,
    CLEAN,
    HEAD,
    LAND,
    MERGE,
    MERGED,
    NEW_HEAD,
    THIRD_HEAD,
    TIMEOUT,
    FakeGitHub,
    check,
    land,
    new_head,
)

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule


class UpToDate(unittest.TestCase):
    def updates(self, gh: FakeGitHub) -> list[list[str]]:
        return [c for c in gh.calls if c[:2] == ["pr", "update-branch"]]

    def arms(self, gh: FakeGitHub) -> list[str]:
        return [c[-1] for c in gh.calls if c[:2] == ["pr", "merge"] and "--match-head-commit" in c]

    def test_behind_is_updated_and_merged_only_once_up_to_date_and_passed(self) -> None:
        gh = FakeGitHub(polls=[BEHIND, new_head(NEW_HEAD), CLEAN, MERGED], updates=[{}])
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.updates(gh), [["pr", "update-branch", "12"]])
        self.assertEqual(self.arms(gh), [HEAD], "armed once; update-branch keeps auto-merge on")
        self.assertNotIn("--disable-auto", sum(gh.calls, []))
        self.assertIn("gh pr update-branch (auto-merge stays on)", out)
        self.assertIn(f"head moved to {NEW_HEAD[:12]} (update-branch)", out)
        self.assertIn(f"Merged #12: {MERGE}", out)
        self.assertIn("main's push run 90 passed", out)

    def test_behind_twice_is_updated_twice(self) -> None:
        gh = FakeGitHub(
            polls=[BEHIND, new_head(NEW_HEAD), {**BEHIND, "headRefOid": NEW_HEAD}, new_head(THIRD_HEAD), CLEAN, MERGED],
            updates=[{}, {}],
        )
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.updates(gh)), 2)
        self.assertEqual(self.arms(gh), [HEAD])

    def test_behind_on_the_same_head_is_updated_once(self) -> None:
        gh = FakeGitHub(polls=[BEHIND] * 4 + [MERGED], updates=[{}])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.updates(gh)), 1, "GitHub may say BEHIND for a while after an update")

    def test_an_update_conflict_stops_with_the_local_merge(self) -> None:
        gh = FakeGitHub(
            polls=[BEHIND],
            updates=[{"error": "gh pr update-branch failed (exit 1): merge conflict between base and head"}],
        )
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn(
            "merge conflict between base and head. PR #12 conflicts with main: merge origin/main into "
            "agent/x and push (make sync-main",
            out,
        )
        self.assertIn(["pr", "merge", "12", "--disable-auto"], gh.calls)

    def test_a_network_error_on_update_tries_again_at_the_next_poll(self) -> None:
        gh = FakeGitHub(
            polls=[BEHIND, BEHIND, BEHIND, MERGED],
            updates=[{"error": "gh pr update-branch failed (exit 1): dial tcp: i/o timeout"}, {}],
        )
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.updates(gh)), 2)
        self.assertIn("i/o timeout; trying again at the next poll", out)

    def test_another_update_error_is_said_alone(self) -> None:
        gh = FakeGitHub(
            polls=[BEHIND],
            updates=[{"error": "gh pr update-branch failed (exit 1): HTTP 403: Resource not accessible"}],
        )
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("HTTP 403: Resource not accessible; auto-merge turned off. Nothing was merged", out)
        self.assertNotIn("make sync-main", out)

    def test_dirty_is_a_conflict_before_arming(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeStateStatus"] = "DIRTY"
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("conflicts with main: merge origin/main into agent/x", out)
        self.assertEqual(self.arms(gh), [])

    def test_a_failing_conclusion_stops(self) -> None:
        for conclusion in LAND.STOPPING:
            with self.subTest(conclusion=conclusion):
                gh = FakeGitHub(polls=[new_head(NEW_HEAD), {"statusCheckRollup": check("COMPLETED", conclusion)}])
                code, out = land(gh)
                self.assertEqual(code, LAND.REFUSED_EXIT, out)
                self.assertIn(
                    f"`check` on {NEW_HEAD[:12]} ended {conclusion.lower()}: not merged; auto-merge turned off", out
                )

    def test_a_cancelled_or_stale_check_waits_for_the_rerun(self) -> None:
        for conclusion in ("CANCELLED", "STALE"):
            with self.subTest(conclusion=conclusion):
                gh = FakeGitHub(
                    polls=[{"statusCheckRollup": check("COMPLETED", conclusion)}, new_head(NEW_HEAD), MERGED]
                )
                code, out = land(gh, watch_main=False)
                self.assertEqual(code, 0, out)
                self.assertNotIn("--disable-auto", sum(gh.calls, []))

    def test_skipped_or_neutral_counts_as_passed(self) -> None:
        for conclusion in ("SKIPPED", "NEUTRAL"):
            with self.subTest(conclusion=conclusion):
                gh = FakeGitHub(polls=[{**CLEAN, "statusCheckRollup": check("COMPLETED", conclusion)}])
                code, out = land(gh, watch_main=False)
                self.assertEqual(code, 0, out)
                self.assertIn("merging it directly (1 of at most 3)", out)

    def test_a_failed_check_stops_before_a_behind_pr_is_updated(self) -> None:
        gh = FakeGitHub(polls=[{**BEHIND, "statusCheckRollup": check("COMPLETED", "FAILURE")}])
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(self.updates(gh), [])

    def test_main_red_refuses_before_arming_or_updating(self) -> None:
        gh = FakeGitHub(main_conclusion="failure")
        gh.pr["mergeStateStatus"] = "BEHIND"
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("main is red", out)
        self.assertEqual((self.updates(gh), self.arms(gh)), ([], []))

    def test_an_arm_network_error_with_auto_merge_on_counts_as_armed(self) -> None:
        gh = FakeGitHub(arm_errors=[(TIMEOUT, {"autoMergeRequest": {"enabledAt": "now"}})], polls=[{}, {}, MERGED])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.arms(gh), [HEAD])
        self.assertIn("auto-merge on #12 is on", out)

    def test_an_arm_network_error_with_auto_merge_off_arms_at_the_next_poll(self) -> None:
        gh = FakeGitHub(arm_errors=[(TIMEOUT, {})])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.arms(gh), [HEAD, HEAD])

    def test_a_draft_is_read_again_after_ready_and_that_head_armed(self) -> None:
        gh = FakeGitHub(before=[{}, {"headRefOid": NEW_HEAD}])
        gh.pr["isDraft"] = True
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.arms(gh), [NEW_HEAD])

    def test_unreadable_pr_stops_and_leaves_auto_merge_as_it_is(self) -> None:
        gh = FakeGitHub()

        def down(args: list[str]) -> str:
            if args[:2] == ["pr", "view"] and gh.armed:
                raise LAND.LandError(TIMEOUT)
            return gh(args)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LAND.Lander(gh=down, sleep=lambda s: None, clock=lambda: 0.0).land(12, watch_main=False)
        self.assertEqual(code, LAND.UNWATCHED_EXIT, buf.getvalue())
        self.assertIn(
            f"{LAND.READ_FAILS} failed gh calls in a row; auto-merge is left as it is (armed)", buf.getvalue()
        )
        self.assertNotIn("--disable-auto", sum(gh.calls, []))

    def test_check_slow_to_start_is_waited_for(self) -> None:
        gh = FakeGitHub(polls=[{"statusCheckRollup": []}] * 50 + [MERGED])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)

    def test_clean_and_passed_but_not_merged_is_merged_directly(self) -> None:
        gh = FakeGitHub(polls=[CLEAN])
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        merges = [c for c in gh.calls if c[:2] == ["pr", "merge"]]
        self.assertEqual(merges[1:], [["pr", "merge", "12", "--merge", "--match-head-commit", HEAD]])
        self.assertIn(f"merging it directly (1 of at most {LAND.MERGE_TRIES})", out)
        self.assertIn("main's push run 90 passed", out)

    def test_the_direct_merge_uses_the_head_the_check_passed_on(self) -> None:
        gh = FakeGitHub(polls=[{"headRefOid": NEW_HEAD}, CLEAN])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"head moved to {NEW_HEAD[:12]} (pushed by someone else)", out)
        self.assertIn(["pr", "merge", "12", "--merge", "--match-head-commit", NEW_HEAD], gh.calls)

    def test_never_merged_while_clean_stops_after_the_direct_merges(self) -> None:
        gh = FakeGitHub(polls=[CLEAN], direct_error="gh pr merge failed (exit 1): Base branch was modified")
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        direct = [c for c in gh.calls if c[:2] == ["pr", "merge"] and "--auto" not in c and "--disable-auto" not in c]
        self.assertEqual(len(direct), LAND.MERGE_TRIES)
        self.assertIn(
            f"GitHub has not merged PR #12, clean with `check` passed on {HEAD[:12]}, after "
            f"{LAND.MERGE_TRIES} direct merges",
            out,
        )
        self.assertEqual(gh.calls[-1], ["pr", "merge", "12", "--disable-auto"])

    def test_an_update_error_on_a_merged_pr_is_a_merge(self) -> None:
        gh = FakeGitHub(polls=[BEHIND, MERGED], updates=[{"error": "gh pr update-branch failed (exit 1): HTTP 422"}])
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        self.assertIn("HTTP 422; PR #12 is merged", out)
        self.assertIn("main's push run 90 passed", out)

    def test_auto_merge_that_cannot_be_turned_off_is_said_and_exits_5(self) -> None:
        gh = FakeGitHub(
            polls=[{"statusCheckRollup": check("COMPLETED", "FAILURE")}],
            disable_error="gh pr merge failed (exit 1): HTTP 500",
        )
        code, out = land(gh)
        self.assertEqual(code, LAND.UNWATCHED_EXIT, out)
        self.assertIn(
            "ended failure: not merged; auto-merge could NOT be turned off (gh pr merge failed (exit 1): HTTP 500)", out
        )

    def test_auto_merge_already_off_counts_as_turned_off(self) -> None:
        gh = FakeGitHub(
            polls=[{"statusCheckRollup": check("COMPLETED", "FAILURE")}],
            disable_error="gh pr merge failed (exit 1): auto-merge is not enabled for this pull request",
        )
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("ended failure: not merged; auto-merge turned off", out)

    def test_no_change_for_too_long_stops_and_leaves_auto_merge(self) -> None:
        gh = FakeGitHub(polls=[{}])
        code, out = land(gh)
        self.assertEqual(code, LAND.UNWATCHED_EXIT, out)
        self.assertIn(f"no change, {LAND.STALL} s; auto-merge is left as it is (armed)", out)
        self.assertNotIn("--disable-auto", sum(gh.calls, []))

    def test_arm_network_errors_count_like_failed_reads(self) -> None:
        gh = FakeGitHub(arm_errors=[(TIMEOUT, {})] * (LAND.READ_FAILS + 5))
        code, out = land(gh)
        self.assertEqual(code, LAND.UNWATCHED_EXIT, out)
        self.assertEqual(len(self.arms(gh)), LAND.READ_FAILS)
        self.assertIn("auto-merge is left as it is (not armed)", out)

    def test_strict_on_is_a_warning_and_the_land_goes_on(self) -> None:
        code, out = land(FakeGitHub(strict=True), watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn("WARNING: main's required_status_checks.strict is True", out)
        self.assertIn("-F strict=false", out)
        self.assertNotIn("WARNING", land(FakeGitHub(), watch_main=False)[1])

    def test_unreadable_strict_is_a_warning_and_the_land_goes_on(self) -> None:
        class NoProtection(FakeGitHub):
            def __call__(self, args: list[str]) -> str:
                if args and args[-1].endswith("/protection/required_status_checks"):
                    self.calls.append(args)
                    raise LAND.LandError("HTTP 403")
                return super().__call__(args)

        code, out = land(NoProtection(), watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn("WARNING: could not read main's strict setting (HTTP 403)", out)
        self.assertNotIn("strict is True", out)

    def test_clean_while_check_runs_is_left_alone(self) -> None:
        gh = FakeGitHub(polls=[{"mergeStateStatus": "CLEAN"}] * 20 + [MERGED])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.arms(gh)), 1)

    def test_up_to_date_is_never_updated(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeStateStatus"] = "CLEAN"
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.updates(gh), [])
