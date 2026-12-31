"""The build-times feed builder: wiki/projects/gm-pages.md, lane L5."""

import contextlib
import io
import json
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_feed as feed  # noqa: E402
import build_times_util  # noqa: E402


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
        self.assertEqual(got["ci-pr"], [["2026-12-19T01:04:00Z", 240, None, None, None, None, "x"]])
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
        self.assertEqual(
            feed.describe("ready-tests")[0], "make ready tests step (changed tests, repeat-red, golden gate; Mac)"
        )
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
        # panels-cold holds a cache-on run (2026-12-20), so no label says cache off
        self.assertEqual(feed.describe("panels-cold"), ("Make panels, cold", "local log"))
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
            [
                ["2026-12-19T01:02:00Z", 20, "failed", None, None, None],
                [
                    "2026-12-19T01:05:00Z",
                    40,
                    "ok",
                    12,
                    2,
                    "2026-12-19T01:00:50Z",
                ],  # why: first= reaches back over the failed try
            ],
        )
        # why: the gate row's own seconds are 10; the golden build's 95 come from the detail, and none gives null
        self.assertEqual(
            got["ready-golden-build"],
            [["2026-12-19T01:04:00Z", 95, "built"], ["2026-12-19T01:04:30Z", None, "hit"]],
        )

    def test_land_time_is_gone_from_the_feed_and_ci_time_replaces_it(self) -> None:
        self.assertFalse(hasattr(feed, "land_series"))
        self.assertNotIn("land-time", feed.SERIES_IDS)
        self.assertTrue({"ci-time", "ready-attempts", "ci-pr-wall"} <= set(feed.SERIES_IDS))
        self.assertEqual(feed.describe("ci-time")[1], "CI and local log")

    def test_a_run_is_tagged_full_docs_or_light_from_its_jobs_and_full_runs_cold_or_warm(self) -> None:
        def shard(warm: str | None, state: str = "success") -> list:
            steps = [] if warm is None else [["Warm the schematic cache when its exact key missed", warm]]
            return ["check shard 1/3: a", "s", "e", state, steps]

        self.assertEqual(feed.tag_run([shard("skipped"), shard("skipped")]), ("full", "warm"))
        self.assertEqual(feed.tag_run([shard("skipped"), shard("success")]), ("full", "cold"))
        self.assertEqual(feed.tag_run([["schematic-warm", "s", "e", "success"], shard("skipped")]), ("full", "cold"))
        self.assertEqual(feed.tag_run([shard(None, "failure")]), ("full", None))
        self.assertEqual(feed.tag_run([["checks", "s", "e", "success", []]]), ("full", None))
        docs = ["docs-light", "s", "e", "success", [["Quick docs checks", "success"], ["Light checks", "skipped"]]]
        light = ["docs-light", "s", "e", "success", [["Quick docs checks", "skipped"], ["Light checks", "success"]]]
        self.assertEqual(feed.tag_run([docs]), ("docs", None))
        self.assertEqual(feed.tag_run([light]), ("light", None))
        self.assertEqual(feed.tag_run([["plan", "s", "e", "success"]]), (None, None))
        self.assertEqual(feed.tag_run([["docs-light", "s", "e", "success"]]), (None, None))

    def test_run_points_carry_the_tags_pr_and_sha_and_failed_runs_are_tagged_too(self) -> None:
        def run(rid: int, conclusion: str) -> dict:
            return {
                "id": rid,
                "event": "pull_request",
                "conclusion": conclusion,
                "head_sha": "abcdef0123456789",
                "head_branch": "agent/x/topic",
                "pull_requests": [{"number": 12}],
                "run_started_at": "2026-12-19T01:00:00Z",
                "updated_at": "2026-12-19T01:05:00Z",
            }

        got = feed.run_points([run(1, "success"), run(2, "failure")], {1: ("full", "warm"), 2: ("docs", None)})
        self.assertEqual(
            got["ci-pr"], [["2026-12-19T01:05:00Z", 300, "full", "warm", 12, "abcdef012", "agent/x/topic"]]
        )
        self.assertEqual(
            got["ci-pr-runs"],
            [
                ["2026-12-19T01:05:00Z", 300, "success", "full", "warm", 12],
                ["2026-12-19T01:05:00Z", 300, "failure", "docs", None, 12],
            ],
        )

    def test_ci_time_is_the_final_ready_run_plus_the_last_green_github_run_of_a_landed_pr(self) -> None:
        def ready(stamp: str, pr: int, path: str, gate: str) -> list[list[str]]:
            out = [
                row(stamp, s, 10, via="t")
                for s in ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
            ]
            out[6][5] = gate
            out[7] += ["", "", "", f"pr={pr} path={path}"]
            return out

        rows = ready("2026-12-19T01:00:00Z", 12, "full", "built") + ready("2026-12-19T02:00:00Z", 12, "full", "hit")
        rows += ready("2026-12-19T03:00:00Z", 13, "docs", "hit")
        landed = ["2026-12-19T04:00:00Z", "land", "landed", "5", "ok", "", "wt", "", "", "", "pr=12"]
        rows.append(landed)
        ci = {
            "ci-pr": [
                ["2026-12-19T01:30:00Z", 500, "full", "cold", 12, "aaa"],
                ["2026-12-19T02:30:00Z", 330, "full", "warm", 12, "bbb"],
                ["2026-12-19T03:30:00Z", 95, "docs", None, 13, "ccc"],
            ]
        }
        # why: PR 13 never landed (no land row) so it is not a point; PR 12 uses its last ready run (80 s) and last green run (330 s)
        self.assertEqual(
            feed.ci_time_series(rows, ci), [["2026-12-19T02:30:00Z", 410, "full", "warm", 80, 330, 12, "hit", "full"]]
        )
        self.assertEqual(feed.ci_time_series(rows, {"ci-pr": [["2026-12-19T02:30:00Z", 330]]}), [])

    def test_ci_time_joins_a_merged_pr_run_whose_pull_requests_is_empty_by_branch_or_sha(self) -> None:
        rows = [
            row("2026-12-19T01:00:00Z", s, 10, via="t")
            for s in ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        ]
        rows[7] += ["", "", "", "pr=12 path=full"]
        rows.append(["2026-12-19T04:00:00Z", "land", "landed", "5", "ok", "", "wt", "", "", "", "pr=12"])
        # why: GitHub empties pull_requests once the PR merges, so the point has no PR number, only the branch and sha
        ci = {"ci-pr": [["2026-12-19T02:30:00Z", 330, "full", "warm", None, "bbb", "agent/x/topic"]]}
        self.assertEqual(feed.ci_time_series(rows, ci), [])
        by_branch = feed.ci_time_series(rows, ci, {12: ("agent/x/topic", "zzz")})
        by_sha = feed.ci_time_series(rows, ci, {12: ("other", "bbb")})
        self.assertEqual(by_branch, by_sha)
        self.assertEqual(len(by_branch), 1)
        self.assertEqual(by_branch[0][5], 330)
        # why: a run still naming a different PR is not this PR's even on the same branch
        other = {"ci-pr": [["2026-12-19T02:30:00Z", 330, "full", "warm", 99, "bbb", "agent/x/topic"]]}
        self.assertEqual(feed.ci_time_series(rows, other, {12: ("agent/x/topic", "bbb")}), [])

    def test_ci_time_gives_each_landed_pr_on_a_reused_branch_its_own_run(self) -> None:
        steps = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        rows = []
        for when, pr in (("2026-12-10T01:00:00Z", 100), ("2026-12-15T01:00:00Z", 200)):
            group = [row(when, s, 10, via="t") for s in steps]
            group[7] += ["", "", "", f"pr={pr} path=full"]
            rows += group + [[when, "land", "landed", "5", "ok", "", "wt", "", "", "", f"pr={pr}"]]
        # why: both runs are emptied of their PR number after the merge and carry the same branch; only the sha tells them apart
        ci = {
            "ci-pr": [
                ["2026-12-10T02:00:00Z", 300, "full", "warm", None, "aaa", "agent/x"],
                ["2026-12-15T02:00:00Z", 400, "full", "warm", None, "bbb", "agent/x"],
            ]
        }
        heads = {100: ("agent/x", "aaa"), 200: ("agent/x", "bbb")}
        points = {p[6]: (p[0], p[5]) for p in feed.ci_time_series(rows, ci, heads)}
        self.assertEqual(points, {100: ("2026-12-10T02:00:00Z", 300), 200: ("2026-12-15T02:00:00Z", 400)})
        # why: with no sha match the branch is the fallback, newest run
        self.assertEqual(feed.ci_time_series(rows[:9], ci, {100: ("agent/x", "zzz")})[0][5], 400)

    def test_tag_counts_say_tagged_against_untagged_per_tag(self) -> None:
        series = [
            {
                "id": "ci-pr",
                "points": [
                    ["t1", 1, "full", "cold", 1, "a"],
                    ["t2", 1, "full", "warm", 1, "b"],
                    ["t3", 1, "docs", None, 2, "c"],
                    ["t4", 1],
                ],
            },
            {"id": "ci-pr-runs", "points": [["t1", 1, "failure", None, None, None]]},
        ]
        got = feed.tag_counts(series, [])
        self.assertEqual(got["ci_pr_path"], {"full": 2, "docs": 1, "light": 0, "untagged": 1})
        self.assertEqual(got["ci_pr_cache_full"], {"cold": 1, "warm": 1, "untagged": 0})
        self.assertEqual(got["ci_pr_runs_path"], {"full": 0, "docs": 0, "light": 0, "untagged": 1})

    def test_panels_runs_and_steps_carry_cpu_and_the_cold_side_has_no_steps(self) -> None:
        names = [f"s{n}" for n in range(15)]
        names[0] = feed.PANELS_FIRST[0]
        rows = [
            ["2026-12-20T01:%02d:00Z" % n, "panels", name, "4", "ok", "warm", "wt", "", "", "", "", "1.5"]
            for n, name in enumerate(names)
        ]
        self.assertEqual(feed.cpu_series(rows)["panels-warm"], [["2026-12-20T01:14:00Z", 22.5]])
        steps = feed.panel_steps(rows)["steps"]
        self.assertEqual((steps[0]["warm"]["cpu_median"], steps[0]["warm"]["cpu_n"]), (1.5, 1))
        self.assertNotIn("cold", steps[0])

    def test_a_panels_run_starts_at_its_first_step_and_replaces_the_wrongly_dated_points(self) -> None:
        def run(hour: int, *first: str) -> list[list[str]]:
            names = [*first, *(f"s{n}" for n in range(15))]
            return [
                ["2026-12-30T%02d:%02d:00Z" % (hour, n), "panels", name, "2", "ok", "warm", "wt"]
                for n, name in enumerate(names)
            ]

        new, old = feed.PANELS_FIRST
        failed = ["2026-12-30T04:00:00Z", "panels", new, "1", "failed", "warm", "wt"]
        rows = [*run(2, old), *run(3, old), failed, *run(5, new, old), *run(6, new, old)]
        fresh = feed.panels_series(rows)["panels-warm"]
        right = [
            ["2026-12-30T02:15:00Z", 32],
            ["2026-12-30T03:15:00Z", 32],
            ["2026-12-30T05:16:00Z", 34],
            ["2026-12-30T06:16:00Z", 34],
        ]
        self.assertEqual(fresh, right)
        before, wrong = ["2026-11-01T00:00:00Z", 50], ["2026-12-30T06:00:00Z", 34]
        entry = feed.series_entry(
            "panels-warm",
            ({"panels-warm": [before, wrong]}, {"panels-warm": [before, wrong]}),
            ({"panels-warm": fresh}, {"panels-warm": fresh}),
            {},
            rows[0][0],
        )
        self.assertEqual([p[:2] for p in entry["points"]], [before, *right])
        self.assertEqual(entry["cpu"], [before, *right])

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

    def test_the_runs_are_asked_for_one_day_at_a_time_newest_first_and_stop_at_the_start(self) -> None:
        asked: list[str] = []

        def fake(args: list[str]) -> dict:
            asked.append(args[0].split("created=")[1] + " p" + args[0].split("&page=")[1].split("&")[0])
            full = [{"created_at": "2026-12-19T00:00:00Z"}] * 100 if asked[-1] == "2026-12-19 p1" else []
            return {"workflow_runs": full}

        real, real_now = feed.gh, feed.datetime
        feed.gh = fake  # type: ignore[assignment]

        class Now(datetime):
            @classmethod
            def now(cls, tz: object = None) -> "Now":
                return cls(2026, 12, 19, 12, 0, tzinfo=UTC)

        feed.datetime = Now  # type: ignore[misc]
        try:
            got = feed.fetch_runs(datetime(2026, 12, 18, 0, 0, tzinfo=UTC))
        finally:
            feed.gh, feed.datetime = real, real_now  # type: ignore[assignment]
        self.assertEqual(asked, ["2026-12-19 p1", "2026-12-19 p2", "2026-12-18 p1"])
        self.assertEqual(len(got), 100)

    def test_the_time_and_number_helpers_read_what_the_log_holds(self) -> None:
        self.assertEqual(build_times_util.seconds_between("2026-12-19T01:00:00Z", "2026-12-19T01:01:30Z"), 90)
        self.assertIsNone(build_times_util.seconds_between("2026-12-19T01:01:30Z", "2026-12-19T01:00:00Z"))
        self.assertIsNone(build_times_util.seconds_between(None, "2026-12-19T01:00:00Z"))
        when = build_times_util.parse("2026-12-19T01:00:00Z")
        self.assertEqual(build_times_util.iso(when), "2026-12-19T01:00:00Z")
        self.assertEqual(build_times_util.number(["a", "2.5", ""], 1), 2.5)
        self.assertIsNone(build_times_util.number(["a", "x", ""], 1))
        self.assertIsNone(build_times_util.number(["a", "x", ""], 2))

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


def api_run(run_id: int, created: str, status: str = "completed", conclusion: str | None = "success") -> dict:
    return {
        "id": run_id,
        "created_at": created,
        "run_started_at": created,
        "updated_at": created,
        "status": status,
        "conclusion": conclusion,
        "event": "push",
        "head_branch": "main",
        "head_sha": "a" * 40,
        "run_attempt": 1,
        "pull_requests": [{"number": 7, "head": {"ref": "x"}}],
        "jobs_url": "dropped",
    }


class IncrementalRuns(unittest.TestCase):
    # why: refresh_runs asks GitHub only for what is new; no network here, gh is a fake

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        mock.patch.object(feed, "CACHE", Path(self.tmp.name)).start()
        mock.patch.object(feed, "gh", self.fake).start()
        self.addCleanup(mock.patch.stopall)
        self.asked: list[str] = []
        self.by_day: dict[str, list[dict]] = {}
        self.by_id: dict[int, dict] = {}

    def fake(self, args: list[str]) -> dict:
        self.asked.append(args[0])
        if "/actions/runs/" in args[0]:
            got = self.by_id.get(int(args[0].rsplit("/", 1)[1]))
            if got is None:
                raise RuntimeError("gh: Not Found (HTTP 404)")
            return got
        day = args[0].split("created=")[1]
        return {"workflow_runs": self.by_day.get(day, [])}

    def refresh(self, today: str, since: str) -> list[dict]:
        class Now(datetime):
            @classmethod
            def now(cls, tz: object = None) -> "Now":
                return cls.fromisoformat(today + "T12:00:00+00:00")

        with mock.patch.object(feed, "datetime", Now):
            return feed.refresh_runs(build_times_util.parse(since))

    def test_a_cold_cache_reads_every_day_and_a_warm_one_only_the_newest_day_on(self) -> None:
        self.by_day = {
            "2026-12-18": [api_run(1, "2026-12-18T01:00:00Z")],
            "2026-12-19": [api_run(2, "2026-12-19T01:00:00Z")],
        }
        cold = self.refresh("2026-12-19", "2026-12-17T00:00:00Z")
        self.assertEqual([r["id"] for r in cold], [2, 1])
        self.assertEqual(len(self.asked), 3)
        self.asked.clear()
        self.by_day["2026-12-19"].insert(0, api_run(3, "2026-12-19T05:00:00Z"))
        warm = self.refresh("2026-12-19", "2026-12-17T00:00:00Z")
        self.assertEqual([r["id"] for r in warm], [3, 2, 1])
        self.assertEqual(len(self.asked), 1)
        self.assertIn("created=2026-12-19", self.asked[0])

    def test_the_cache_keeps_only_the_fields_the_feed_reads(self) -> None:
        self.by_day = {"2026-12-19": [api_run(2, "2026-12-19T01:00:00Z")]}
        self.refresh("2026-12-19", "2026-12-19T00:00:00Z")
        kept = feed.load_runs()[2]
        self.assertNotIn("jobs_url", kept)
        self.assertEqual(kept["pull_requests"], [{"number": 7}])

    def test_a_run_in_progress_is_read_by_id_until_it_completes_and_then_never_again(self) -> None:
        self.by_day = {"2026-12-19": [api_run(5, "2026-12-19T01:00:00Z", "in_progress", None)]}
        self.assertEqual(self.refresh("2026-12-19", "2026-12-19T00:00:00Z"), [])
        self.asked.clear()
        self.by_day = {"2026-12-19": []}
        self.by_id = {5: api_run(5, "2026-12-19T01:00:00Z")}
        self.assertEqual([r["id"] for r in self.refresh("2026-12-19", "2026-12-19T00:00:00Z")], [5])
        self.assertTrue(any(a.endswith("/runs/5") for a in self.asked))
        self.asked.clear()
        self.refresh("2026-12-19", "2026-12-19T00:00:00Z")
        self.assertFalse(any("/runs/5" in a for a in self.asked))

    def test_a_run_github_no_longer_has_is_dropped(self) -> None:
        self.by_day = {"2026-12-19": [api_run(5, "2026-12-19T01:00:00Z", "queued", None)]}
        self.refresh("2026-12-19", "2026-12-19T00:00:00Z")
        self.by_day = {"2026-12-19": []}
        self.assertEqual(self.refresh("2026-12-19", "2026-12-19T00:00:00Z"), [])
        self.assertNotIn(5, feed.load_runs())

    def test_a_failed_read_keeps_the_old_cache(self) -> None:
        self.by_day = {"2026-12-19": [api_run(2, "2026-12-19T01:00:00Z")]}
        self.refresh("2026-12-19", "2026-12-19T00:00:00Z")

        def broken(args: list[str]) -> dict:
            raise RuntimeError("no network")

        with mock.patch.object(feed, "gh", broken), self.assertRaises(RuntimeError):
            feed.refresh_runs(build_times_util.parse("2026-12-19T00:00:00Z"))
        self.assertIn(2, feed.load_runs())

    def test_runs_older_than_the_window_leave_the_cache(self) -> None:
        self.by_day = {
            "2026-12-10": [api_run(1, "2026-12-10T01:00:00Z")],
            "2026-12-19": [api_run(2, "2026-12-19T01:00:00Z")],
        }
        self.refresh("2026-12-19", "2026-12-09T00:00:00Z")
        self.refresh("2026-12-19", "2026-12-15T00:00:00Z")
        self.assertEqual(list(feed.load_runs()), [2])

    def test_flow_rows_make_review_deploy_land_and_golden_series(self) -> None:
        rows = [
            [
                "2026-12-21T20:00:00Z",
                "review",
                "end",
                "300",
                "ok",
                "",
                "hart",
                "",
                "",
                "",
                "project=u lane=L next=fix start=x",
            ],
            [
                "2026-12-21T20:10:00Z",
                "deploy",
                "site",
                "17",
                "ok",
                "",
                "hart",
                "",
                "",
                "",
                "host=website exit=0 what=site",
            ],
            ["2026-12-21T20:11:00Z", "deploy", "pi", "50", "failed", "", "hart", "", "", "", "host=pi exit=1"],
            ["2026-12-21T20:12:00Z", "golden-warm", "build", "90", "ok", "built", "hart"],
            ["2026-12-21T20:13:00Z", "land", "merged-tree", "40", "ok", "hit", "hart", "", "", "", "pr=1"],
        ]
        got = feed.flow_series(rows)
        self.assertEqual(got["review-time"], [["2026-12-21T20:00:00Z", 300, "fix"]])
        self.assertEqual(got["deploy-site"], [["2026-12-21T20:10:00Z", 17, "site"]])
        self.assertEqual(got["deploy-pi"], [])  # a failed deploy is not a time
        self.assertEqual(got["golden-warm"], [["2026-12-21T20:12:00Z", 90, "built"]])
        self.assertEqual(got["land-merged-tree"], [["2026-12-21T20:13:00Z", 40, "hit"]])

    def test_site_check_parts_are_series_and_empty_without_rows(self) -> None:
        rows = [
            ["2026-12-22T10:00:00Z", "site-check", "photo-early", "4", "ok", "", "hart", "", "", "", "run=r1 host=mac"],
            ["2026-12-22T10:00:09Z", "site-check", "build-pages", "30", "ok", "", "hart"],
            ["2026-12-22T10:00:20Z", "site-check", "search", "9", "failed", "", "hart"],
            ["2026-12-22T10:00:30Z", "site-check", "build-total", "60", "ok", "", "hart"],
        ]
        got = feed.flow_series(rows)
        self.assertEqual(got["site-photo-early"], [["2026-12-22T10:00:00Z", 4]])
        self.assertEqual(got["site-build-pages"], [["2026-12-22T10:00:09Z", 30]])
        self.assertEqual(got["site-photo-late"], [])
        self.assertEqual(got["site-search"], [])  # a failed part is not a time
        self.assertEqual(feed.describe("site-search"), ("Site check, search index", "local log"))
        self.assertEqual(feed.flow_series([])["site-photo-late"], [])

    def test_main_push_is_ran_or_reused_by_its_shard_jobs(self) -> None:
        shard = lambda c: ["check shard 1/3", None, None, c, []]  # noqa: E731
        self.assertEqual(feed.main_tag([shard("success"), shard("success")]), "ran")
        # real shape of a reused main run: guards skipped, the skipped matrix job keeps its unexpanded name
        unexpanded = "matrix.label && format('check shard {0}/3: {1}', matrix.shard, matrix.label) || format('check shard {0}/3', matrix.shard)"
        reused = [
            ["plan", None, None, "success"],
            ["guards", None, None, "skipped"],
            ["docs-light", None, None, "skipped"],
            ["schematic-warm", None, None, "skipped"],
            ["check", None, None, "success"],
            [unexpanded, None, None, "skipped"],
        ]
        self.assertEqual(feed.main_tag(reused), "reused")
        self.assertEqual(feed.main_tag([["guards", None, None, "skipped"], shard("success")]), "ran")
        self.assertIsNone(feed.main_tag([["guards", None, None, "success"]]))
        self.assertEqual(feed.main_tag([["check", None, None, "success"]]), "reused")

    def test_the_one_check_job_keeps_the_name_of_the_job_that_ran_its_path_before(self) -> None:
        for ran, name in (("Run ./factory/check.sh", "checks"), ("Quick docs checks", "docs-light"), ("", "check")):
            steps = [
                {"name": n, "conclusion": "success" if n == ran else "skipped"}
                for n in ("Run ./factory/check.sh", "Quick docs checks")
            ]
            self.assertEqual(feed.job_name({"name": "check", "steps": steps}), name)
        self.assertEqual(feed.job_name({"name": "guards"}), "guards")
        self.assertIsNone(feed.main_tag([["plan", None, None, "success"]]))


class EarlierFeed(unittest.TestCase):
    """A feed file that is there but cannot be read stops the build instead of dropping its older points."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out, self.copy = self.root / "www/build-times.json", self.root / "cache/last-feed.json"

    def main(self, built: dict | None = None) -> tuple[int, str]:
        err = io.StringIO()
        argv = ["build_times_feed.py", "--out", str(self.out), "--no-github"]
        with (
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(feed.build_times_last, "LAST", self.copy),
            mock.patch.object(feed.build_times_last, "seed_from_git", return_value=False),
            mock.patch.object(feed.paths, "timings_log", return_value=None),
            mock.patch.object(feed, "land_dir", return_value=self.root / "runs"),
            mock.patch.object(feed, "build", return_value=built or {"series": []}),
            contextlib.redirect_stderr(err),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return feed.main(), err.getvalue()

    def test_earlier_points_raise_on_a_feed_that_cannot_be_read(self) -> None:
        self.out.parent.mkdir(parents=True)
        for text in ("{trunc", "[]", "{}", '{"series": [{"points": []}]}'):
            with self.subTest(text=text):
                self.out.write_text(text, encoding="utf-8")
                with self.assertRaises(feed.build_times_last.FeedError):
                    feed.earlier_points(self.out)
        self.assertEqual(feed.earlier_points(self.root / "absent.json"), ({}, {}))

    def test_main_stops_when_no_feed_reads_and_git_has_none(self) -> None:
        self.out.parent.mkdir(parents=True)
        self.out.write_text("{trunc", encoding="utf-8")
        code, err = self.main()
        self.assertEqual(code, 1)
        self.assertIn("build-times feed not built: no build-times feed could be read", err)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "{trunc")
        self.assertFalse(self.copy.exists())

    def test_main_writes_the_feed_and_the_copy_whole(self) -> None:
        self.assertEqual(self.main({"series": []})[0], 0)
        self.assertEqual(json.loads(self.out.read_text(encoding="utf-8")), {"series": []})
        self.assertEqual(self.copy.read_text(encoding="utf-8"), self.out.read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in self.out.parent.iterdir()], ["build-times.json"])


if __name__ == "__main__":
    unittest.main()


class WaitsAndStationSteps(unittest.TestCase):
    def test_a_short_wait_is_left_out_and_a_slot_hold_is_a_capacity_wait(self) -> None:
        import build_times_waits as w

        rows = [
            ["2026-12-20T10:00:00Z", "wait", "heavy-slot", "90", "ok", "", "wt"],
            ["2026-12-20T10:01:00Z", "wait", "heavy-slot", "5", "ok", "", "wt"],
            ["2026-12-20T10:02:00Z", "wait", "heavy-load", "40", "ok", "", "wt"],
        ]
        self.assertEqual(
            w.local_wait_points(rows),
            [["2026-12-20T10:00:00Z", 90, "capacity"], ["2026-12-20T10:02:00Z", 40, "load"]],
        )

    def test_check_rows_go_to_the_station_of_their_via_word(self) -> None:
        import build_times_waits as w

        rows = [
            ["2026-12-20T10:00:00Z", "check", "ai-speak", "3", "ok", "warm", "wt", "static"],
            ["2026-12-20T10:00:00Z", "check", "ai-speak", "4", "ok", "warm", "wt", "ready"],
            ["2026-12-20T10:00:00Z", "ready-step", "golden", "9", "ok", "", "wt"],
            ["2026-12-20T10:00:00Z", "check", "x", "4", "failed", "warm", "wt", "ready"],
        ]
        got = w.station_steps(rows)
        self.assertEqual(got["static"]["ai-speak"], [["2026-12-20T10:00:00Z", 3]])
        self.assertEqual(got["checks"]["ai-speak"], [["2026-12-20T10:00:00Z", 4]])
        self.assertEqual(got["unit"]["golden"], [["2026-12-20T10:00:00Z", 9]])
        self.assertNotIn("x", got["checks"])

    def test_a_point_gets_its_host_as_a_trailing_string_only_when_the_detail_names_one(self) -> None:
        def row(t: str, host: str) -> list[str]:
            return [t, "static", "run", "9", "ok", "warm", "wt", "static", "", "", host, ""]

        rows = [
            row("2026-12-20T10:00:00Z", "run=1 host=windows"),
            row("2026-12-20T10:00:01Z", "run=1"),  # why: no host= word: unknown
            row("2026-12-20T10:00:02Z", "host=mac"),
            row("2026-12-20T10:00:02Z", "host=cloud"),  # why: two hosts, one second: unknown
            row("2026-12-20T10:00:03Z", "host=laptop"),  # why: not a host
        ]
        index = feed.host_index(rows)
        self.assertEqual(index, {"2026-12-20T10:00:00Z": "windows"})
        pts = [["2026-12-20T10:00:00Z", 9], ["2026-12-20T10:00:01Z", 9], ["2026-12-20T10:00:00Z", 9, "mac"]]
        got = feed.with_hosts(pts, index)
        self.assertEqual(got, [["2026-12-20T10:00:00Z", 9, "windows"], pts[1], pts[2]])

    def test_a_docs_run_is_its_wall_time_and_a_land_is_read_from_its_log(self) -> None:
        def row(t: str, s: str, wt: str = "a") -> list[str]:
            return [t, "docs", "step" + s, s, "ok", "cold", wt]

        rows = [row("2026-12-20T10:00:05Z", "5"), row("2026-12-20T10:00:15Z", "2"), row("2026-12-20T11:00:00Z", "1")]
        self.assertEqual(
            feed.docs_series(rows)["docs-checks"],
            [["2026-12-20T10:00:15Z", 15, "cold"], ["2026-12-20T11:00:00Z", 1, "cold"]],
        )
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "7.result").write_text('{"code": 0, "at": 1795856604}')
            (Path(tmp) / "7.log").write_text("2026-11-28 03:50:44 make land PR=7: ticket 1\n")
            got = feed.land_total_series(Path(tmp))["land-total"]
        self.assertEqual(got[0][2], 7)
        self.assertGreater(got[0][1], 0)

    def test_back_to_back_docs_runs_and_a_retried_land_are_split_right(self) -> None:
        def row(t: str, step: str) -> list[str]:
            return [t, "docs", step, "1", "ok", "cold", "a"]

        rows = [row("2026-12-20T10:00:00Z", "x"), row("2026-12-20T10:00:02Z", "y"), row("2026-12-20T10:00:20Z", "x")]
        self.assertEqual(len(feed.docs_series(rows)["docs-checks"]), 2)
        with tempfile.TemporaryDirectory() as tmp:
            end = 1795856604
            # why: the log's times are local (make land writes them with the shell's date), so they follow the epoch through the machine's zone
            local = lambda at: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at))  # noqa: E731
            (Path(tmp) / "9.result").write_text(f'{{"code": 0, "at": {end}}}')
            (Path(tmp) / "9.log").write_text(
                f"{local(end - 90000)} make land PR=9\nfailed\n{local(end - 3000)} make land PR=9\nok\n"
            )
            got = feed.land_total_series(Path(tmp))["land-total"]
        self.assertLess(got[0][1], 3600)

    def test_every_series_has_a_plain_label(self) -> None:
        for sid in feed.ATTEMPT_SERIES:
            self.assertNotEqual(feed.describe(sid)[0], sid.replace("-", " ").capitalize())

    def test_a_rebuilt_series_keeps_points_older_than_the_log_and_replaces_the_ones_inside_it(self) -> None:
        old = [["2026-11-01T00:00:00Z", 30, "cold"], ["2026-12-15T00:00:00Z", 999, "cold"]]
        new = [["2026-12-15T00:00:00Z", 20, "cold"]]
        entry = feed.series_entry(
            "docs-checks", ({"docs-checks": old}, {}), ({"docs-checks": new}, {}), {}, "2026-12-01T00:00:00Z"
        )
        self.assertEqual(entry["points"], [old[0], new[0]])

    def test_a_branch_name_holding_localhost_is_dropped_from_a_point_and_the_rest_stays(self) -> None:
        # why: the published tree may not name local hosts; no other test covers scrub()
        points = [
            ["2026-12-15T00:00:00Z", 30, "cold", 7, "abc", "fix-localhost-run"],
            ["2026-12-16T00:00:00Z", 20, "warm"],
        ]
        self.assertEqual(
            feed.scrub(points),
            [["2026-12-15T00:00:00Z", 30, "cold", 7, "abc", None], ["2026-12-16T00:00:00Z", 20, "warm"]],
        )
