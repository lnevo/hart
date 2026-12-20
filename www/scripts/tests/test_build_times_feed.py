"""The build-times feed builder: wiki/projects/gm-pages.md, lane L5."""

import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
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

    def test_failed_runs_are_kept_for_attempts_and_out_of_the_medians(self) -> None:
        def run(conclusion: str) -> dict:
            return {
                "event": "pull_request",
                "head_branch": "x",
                "conclusion": conclusion,
                "created_at": "2026-12-19T00:59:00Z",
                "run_started_at": "2026-12-19T01:00:00Z",
                "updated_at": "2026-12-19T01:04:00Z",
            }

        got = feed.run_points([run("success"), run("failure"), run("cancelled")])
        self.assertEqual(len(got["ci-pr"]), 1)
        self.assertEqual([p[2] for p in got["ci-pr-runs"]], ["success", "failure"])

    def test_pr_checks_from_run_created_with_slowest_shard_and_queue_wait(self) -> None:
        run = {
            "event": "pull_request",
            "created_at": "2026-12-19T01:00:00Z",
            "updated_at": "2026-12-19T01:10:00Z",
        }
        jobs = [["check shard 1/3: a", "2026-12-19T01:00:30Z", "2026-12-19T01:06:30Z", "success"]]
        got = feed.pr_measures(run, jobs)
        self.assertEqual(got["ci-pr-wall"], [["2026-12-19T01:10:00Z", 600]])
        self.assertEqual(got["ci-pr-slowest-shard"], [["2026-12-19T01:10:00Z", 360]])
        self.assertEqual(got["ci-pr-queue-wait"], [["2026-12-19T01:10:00Z", 30]])
        self.assertEqual(feed.pr_measures({**run, "event": "push"}, jobs), {})

    def test_a_re_run_is_measured_from_its_own_start(self) -> None:
        run = {
            "event": "pull_request",
            "created_at": "2026-12-19T01:00:00Z",
            "run_started_at": "2026-12-19T01:06:00Z",
            "updated_at": "2026-12-19T01:08:00Z",
        }
        jobs = [["plan", "2026-12-19T01:06:10Z", "2026-12-19T01:06:20Z", "success"]]
        got = feed.pr_measures(run, jobs)
        self.assertEqual(got["ci-pr-wall"], [["2026-12-19T01:08:00Z", 120]])
        self.assertEqual(got["ci-pr-queue-wait"], [["2026-12-19T01:08:00Z", 10]])

    def test_attempts_leave_out_refused_starts_and_keep_failed_runs(self) -> None:
        def r(stamp: str, step: str, result: str = "ok", mode: str = "", detail: str = "") -> list[str]:
            return [stamp, "ready", step, "10", result, mode, "wt", "", "", "", detail][: 11 if detail else 7]

        rows = [
            r("2026-12-19T01:00:00Z", "start", "failed", "refused"),
            r("2026-12-19T01:01:00Z", "start", "ok", "ran"),
            r("2026-12-19T01:02:00Z", "commit", "failed"),
            r("2026-12-19T01:03:00Z", "start", "ok", "ran"),
            r("2026-12-19T01:04:00Z", "gate", "ok", "built", "secs=95"),
            r("2026-12-19T01:04:30Z", "gate", "ok", "hit"),
            r("2026-12-19T01:05:00Z", "pr", "ok", "", "pr=12 attempt=2 first=2026-12-19T01:00:50Z"),
        ]
        got = feed.attempt_series(rows)
        self.assertEqual(
            got["ready-attempts"],
            [["2026-12-19T01:02:00Z", 20, "failed", None, None], ["2026-12-19T01:05:00Z", 40, "ok", 12, 2]],
        )
        # why: the gate row's own seconds are 10; the golden build's 95 come from the detail, and none gives null
        self.assertEqual(
            got["ready-golden-build"],
            [["2026-12-19T01:04:00Z", 95, "built"], ["2026-12-19T01:04:30Z", None, "hit"]],
        )

    def test_a_landed_row_is_a_point_with_its_pr_seconds_and_cause(self) -> None:
        rows = [
            [
                "2026-12-19T02:00:00Z",
                "land",
                "landed",
                "900",
                "ok",
                "",
                "wt",
                "",
                "",
                "",
                "pr=12 start=2026-12-19T01:45:00Z",
            ],
            ["2026-12-19T03:00:00Z", "land", "landed", "0", "failed", "", "wt", "", "", "", "pr=13 cause=conflict"],
        ]
        self.assertEqual(
            feed.land_series(rows)["land-time"],
            [["2026-12-19T02:00:00Z", 900, "ok", 12, ""], ["2026-12-19T03:00:00Z", None, "failed", 13, "conflict"]],
        )
        self.assertTrue({"land-time", "ready-attempts", "ci-pr-wall"} <= set(feed.SERIES_IDS))
        self.assertEqual(feed.describe("land-time")[1], "local log")

    def cpu_rows(self) -> list[list[str]]:
        def r(stamp: str, step: str, cpu: str, result: str = "ok", runner: str = "ready", mode: str = "") -> list[str]:
            return [stamp, runner, step, "10", result, mode, "wt", "", "", "", "", cpu][: 12 if cpu != "-" else 7]

        steps = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        rows = [r(f"2026-12-20T01:0{i}:00Z", name, "2.0") for i, name in enumerate(steps)]
        rows += [r("2026-12-20T02:00:00Z", "run", "30.5", runner="static", mode="warm")]
        rows += [r("2026-12-20T03:00:00Z", "run", "-", runner="static", mode="cold")]
        return rows

    def test_cpu_seconds_come_from_column_12_and_rows_without_it_add_none(self) -> None:
        got = feed.cpu_series(self.cpu_rows())
        self.assertEqual(got["ready-total"], [["2026-12-20T01:07:00Z", 16.0]])
        self.assertEqual(got["ready-checks"], [["2026-12-20T01:03:00Z", 2.0]])
        self.assertEqual(got["static-warm"], [["2026-12-20T02:00:00Z", 30.5]])
        self.assertNotIn("static-cold", got)
        old = [row("2026-12-19T01:0%d:00Z" % i, n, 5) for i, n in enumerate(("start", "tests", "pr"))]
        self.assertEqual(feed.cpu_series(old), {})

    def test_a_ready_run_missing_one_steps_cpu_is_left_out_of_the_total_not_summed_short(self) -> None:
        rows = self.cpu_rows()
        rows[1] = rows[1][:7]
        self.assertNotIn("ready-total", feed.cpu_series(rows))

    def test_old_cpu_points_are_kept_and_a_new_point_wins_a_tie(self) -> None:
        old = [["2026-12-20T01:00:00Z", 1.0], ["2026-12-20T02:00:00Z", 2.0]]
        new = [["2026-12-20T02:00:00Z", 9.0], ["2026-12-20T03:00:00Z", 3.0]]
        self.assertEqual(
            feed.merge_cpu(old, new),
            [["2026-12-20T01:00:00Z", 1.0], ["2026-12-20T02:00:00Z", 9.0], ["2026-12-20T03:00:00Z", 3.0]],
        )

    def test_the_feed_carries_a_cpu_list_per_series_and_keeps_it_on_the_next_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log, out = Path(tmp) / "log.tsv", Path(tmp) / "feed.json"
            log.write_text("\n".join("\t".join(r) for r in self.cpu_rows()) + "\n", encoding="utf-8")
            first = feed.build(out, 30, False, log)
            out.write_text(json.dumps(first), encoding="utf-8")
            log.write_text("", encoding="utf-8")
            second = feed.build(out, 30, False, log)
        by = {s["id"]: s for s in first["series"]}
        self.assertEqual(by["ready-total"]["cpu"], [["2026-12-20T01:07:00Z", 16.0]])
        self.assertEqual(by["static-warm"]["cpu"], [["2026-12-20T02:00:00Z", 30.5]])
        # why: the first build's points stay on the page when the log has been cleared, cpu with them
        self.assertEqual({s["id"]: s.get("cpu") for s in second["series"]}.get("ready-total"), by["ready-total"]["cpu"])

    def test_the_test_summary_is_per_test_medians_slowest_first_and_capped(self) -> None:
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

        def t(stamp: str, name: str, wall: str, cpu: str, outcome: str = "pass") -> list[str]:
            return [stamp, "ready", name, wall, cpu, outcome, "wt"]

        rows = [
            t("2026-12-20T01:00:00Z", "a.py::A.slow", "4.000", "1.000"),
            t("2026-12-20T02:00:00Z", "a.py::A.slow", "6.000", "3.000", "fail"),
            t("2026-12-20T02:00:00Z", "a.py::A.fast", "0.100", ""),
            t("2026-10-01T02:00:00Z", "a.py::A.old", "99.000", "99.000"),
        ]
        got = feed.tests_summary(rows, now)
        self.assertEqual(
            got["tests"],
            [
                ["a.py::A.slow", 2, 5.0, 2.0, 1, "2026-12-20T02:00:00Z"],
                ["a.py::A.fast", 1, 0.1, None, 0, "2026-12-20T02:00:00Z"],
            ],
        )
        self.assertEqual((got["tests_seen"], got["rows_read"], got["wall_s_total"]), (2, 3, 10.1))
        self.assertEqual([x[0] for x in feed.tests_summary(rows, now, cap=1)["tests"]], ["a.py::A.slow"])
        self.assertEqual(feed.tests_summary([], now)["tests"], [])

    def test_a_github_failure_leaves_the_ci_series_empty(self) -> None:
        def broken(args: list[str]) -> object:
            raise RuntimeError("no network")

        real = feed.gh
        feed.gh = broken  # type: ignore[assignment]
        try:
            self.assertEqual(feed.safe_ci_series(30, True), {})
        finally:
            feed.gh = real


def detailed(stamp: str, runner: str, step: str, secs: int, words: str, via: str = "wt", mode: str = "") -> list[str]:
    return [stamp, runner, step, str(secs), "ok", mode, via, "", "", "", words]


class ReadyWaits(unittest.TestCase):
    # why: D1220-2b96 A; ready-total and ready-tests leave the waits out, ready-wait shows them
    STEPS = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")

    def test_an_older_run_has_the_waits_of_its_worktree_and_window_taken_off(self) -> None:
        rows = [row(f"2026-12-19T01:0{i}:00Z", s, 100, via="wt") for i, s in enumerate(self.STEPS)]
        rows += [
            row("2026-12-19T01:03:30Z", "heavy-slot", 0, runner="wait", via="wt"),
            row("2026-12-19T01:03:40Z", "heavy-load", 60, runner="wait", via="wt"),
            row("2026-12-19T01:05:30Z", "win-slot", 20, runner="wait", via="wt"),
            row("2026-12-19T01:03:40Z", "heavy-load", 99, runner="wait", via="other"),
            row("2026-12-19T03:00:00Z", "heavy-load", 99, runner="wait", via="wt"),
            row("2026-12-19T01:03:50Z", "land-ci", 99, runner="wait", via="wt"),
        ]
        # why: another run's wait row in the same worktree and window
        rows.append(detailed("2026-12-19T01:03:45Z", "wait", "heavy-slot", 99, "run=r9"))
        got = feed.ready_series(sorted(rows))
        self.assertEqual(got["ready-total"], [["2026-12-19T01:07:00Z", 720]])
        self.assertEqual(got["ready-wait"], [["2026-12-19T01:07:00Z", 80]])
        self.assertEqual(got["ready-tests"], [["2026-12-19T01:04:00Z", 40, None, None]])

    def test_a_run_with_a_run_id_is_net_already_and_its_waits_match_by_id(self) -> None:
        rows = [detailed(f"2026-12-19T01:0{i}:00Z", "ready", s, 50, "run=r1") for i, s in enumerate(self.STEPS)]
        rows += [
            detailed("2026-12-19T01:03:30Z", "wait", "golden-slot", 25, "run=r1"),
            detailed("2026-12-19T01:03:40Z", "wait", "golden-slot", 99, "run=r2"),
        ]
        got = feed.ready_series(sorted(rows))
        self.assertEqual(got["ready-total"], [["2026-12-19T01:07:00Z", 400]])
        self.assertEqual(got["ready-wait"], [["2026-12-19T01:07:00Z", 25]])
        self.assertEqual(got["ready-tests"][0][1], 50)

    def test_the_golden_note_on_the_tests_row_is_a_golden_build_point(self) -> None:
        rows = [detailed("2026-12-19T01:04:00Z", "ready", "tests", 150, "secs=95 run=r1", mode="built")]
        self.assertEqual(feed.attempt_series(rows)["ready-golden-build"], [["2026-12-19T01:04:00Z", 95, "built"]])

    def test_a_rebuilt_net_point_replaces_the_old_one_at_its_time(self) -> None:
        old, new = [["2026-12-19T01:07:00Z", 800]], [["2026-12-19T01:07:00Z", 720]]
        self.assertEqual(feed.merge(old, new, keep_old=True, width=1), new)
        self.assertEqual(len(feed.merge(old, new, keep_old=True)), 2)
        self.assertEqual(feed.describe("ready-wait")[1], "local log")
        self.assertIn("ready-wait", feed.SERIES_IDS)


if __name__ == "__main__":
    unittest.main()
