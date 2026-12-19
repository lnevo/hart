"""The build-times feed builder: wiki/projects/gm-pages.md, lane L5."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_feed as feed  # noqa: E402


def row(stamp: str, step: str, secs: int, result: str = "ok", runner: str = "ready", via: str = "wf_a") -> list[str]:
    return [stamp, runner, step, str(secs), result, "", via]


class BuildTimesFeed(unittest.TestCase):
    def test_run_wall_time_splits_pull_requests_from_main_pushes(self) -> None:
        runs = [
            {
                "event": "pull_request",
                "head_branch": "x",
                "run_started_at": "2026-12-19T01:00:00Z",
                "updated_at": "2026-12-19T01:04:00Z",
            },
            {
                "event": "push",
                "head_branch": "main",
                "run_started_at": "2026-12-19T02:00:00Z",
                "updated_at": "2026-12-19T02:05:00Z",
            },
            {
                "event": "push",
                "head_branch": "other",
                "run_started_at": "2026-12-19T02:00:00Z",
                "updated_at": "2026-12-19T02:05:00Z",
            },
        ]
        got = feed.run_points(runs)
        self.assertEqual(got["ci-pr"], [["2026-12-19T01:04:00Z", 240]])
        self.assertEqual(got["ci-main"], [["2026-12-19T02:05:00Z", 300]])

    def test_job_durations_use_the_shard_name_without_its_label(self) -> None:
        jobs = [
            ["check shard 2/3: portal tests", "2026-12-19T01:00:00Z", "2026-12-19T01:03:00Z", "success"],
            ["guards", "2026-12-19T01:00:00Z", "2026-12-19T01:00:30Z", "failure"],
        ]
        self.assertEqual(feed.job_points(jobs, "2026-12-19T01:10:00Z"), {"ci-shard-2": [["2026-12-19T01:03:00Z", 180]]})

    def test_make_ready_is_summed_per_run_and_a_stopped_run_is_left_out(self) -> None:
        rows = [
            row("2026-12-19T01:00:00Z", s, 10)
            for s in ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        ]
        rows += [
            row("2026-12-19T02:00:00Z", "start", 5, via="wf_b"),
            row("2026-12-19T02:00:01Z", "commit", 5, "failed", via="wf_b"),
        ]
        got = feed.ready_series(rows)
        self.assertEqual(got["ready-total"], [["2026-12-19T01:00:00Z", 80]])
        self.assertEqual(got["ready-golden"], [["2026-12-19T01:00:00Z", 10]])

    def test_the_tests_step_keeps_what_it_ran_and_the_load_and_any_worktree_counts(self) -> None:
        old = row("2026-12-19T01:00:00Z", "tests", 70, via="topic")
        rows = [row("2026-12-19T01:00:00Z", s, 10, via="topic") for s in ("start", "checks", "push", "gate", "pr")]
        rows += [old[:2] + ["tests"] + old[3:]]
        rows += [
            row("2026-12-19T02:00:00Z", "start", 5, via="topic"),
            row("2026-12-19T02:01:00Z", "tests", 30, via="topic") + ["", "12", "2.50"],
            row("2026-12-19T02:02:00Z", "pr", 5, via="topic"),
        ]
        got = feed.ready_series(rows)["ready-tests"]
        self.assertEqual(got, [["2026-12-19T01:00:00Z", 70, None, None], ["2026-12-19T02:01:00Z", 30, 12, 2.5]])

    def test_the_tests_series_is_labelled_as_affected_tests_and_other_series_have_no_scope(self) -> None:
        self.assertEqual(feed.describe("ready-tests")[0], "make ready tests (affected tests only, Mac)")
        self.assertEqual(feed.scope_of("ready-tests"), "affected")
        self.assertIsNone(feed.scope_of("ci-pr"))

    def test_an_event_names_the_source_it_can_affect(self) -> None:
        events = feed.with_affects([{"ts": "2026-12-18T12:00:00Z", "pr": 2782, "label": "#2782 x"}])
        self.assertEqual(events[0]["affects"], "CI")
        self.assertEqual({d for _s, d in map(feed.describe, ("ci-pr", "ci-shard-1"))}, {"CI"})

    def test_a_panels_run_is_the_steps_from_hands_summed(self) -> None:
        steps = ["hands"] + [f"s{i}" for i in range(16)]
        rows = [["2026-12-19T01:00:%02dZ" % i, "panels", s, "2", "ok", "warm"] for i, s in enumerate(steps)]
        self.assertEqual(feed.panels_series(rows)["panels-warm"], [["2026-12-19T01:00:16Z", 34]])
        self.assertEqual(feed.panels_series(rows[:5])["panels-warm"], [])

    def test_a_static_run_row_is_a_point_of_its_mode_and_a_failed_run_is_none(self) -> None:
        rows = [
            ["2026-12-19T01:00:00Z", "static", "run", "21", "ok", "warm", "wt"],
            ["2026-12-19T02:00:00Z", "static", "run", "300", "ok", "cold", "wt"],
            ["2026-12-19T03:00:00Z", "static", "run", "5", "failed", "warm", "wt"],
            ["2026-12-19T04:00:00Z", "check", "run", "7", "ok", "warm", "wt"],
        ]
        self.assertEqual(
            feed.static_series(rows),
            {"static-warm": [["2026-12-19T01:00:00Z", 21]], "static-cold": [["2026-12-19T02:00:00Z", 300]]},
        )
        self.assertTrue({"static-warm", "static-cold"} <= set(feed.SERIES_IDS))
        self.assertEqual(feed.describe("static-cold"), ("Make static, cold", "local log"))
        self.assertEqual(feed.describe("panels-warm"), ("Make panels, warm", "local log"))

    def test_a_github_failure_leaves_the_ci_series_empty(self) -> None:
        def broken(args: list[str]) -> object:
            raise RuntimeError("no network")

        real = feed.gh
        feed.gh = broken  # type: ignore[assignment]
        try:
            self.assertEqual(feed.safe_ci_series(30, True), {})
        finally:
            feed.gh = real


if __name__ == "__main__":
    unittest.main()
