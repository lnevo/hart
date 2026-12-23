"""The build-times feed builder: wiki/projects/gm-pages.md, lane L5."""

import json
import sys
import tempfile
import unittest
from datetime import datetime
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

    def test_a_panels_run_is_the_steps_from_hands_summed(self) -> None:
        steps = ["hands"] + [f"s{i}" for i in range(16)]
        rows = [["2026-12-19T01:00:%02dZ" % i, "panels", s, "2", "ok", "warm"] for i, s in enumerate(steps)]
        self.assertEqual(feed.panels_series(rows)["panels-warm"], [["2026-12-19T01:00:16Z", 34]])
        self.assertEqual(feed.panels_series(rows[:5])["panels-warm"], [])

    def test_a_run_is_tagged_full_docs_or_light_from_its_jobs_and_full_runs_cold_or_warm(self) -> None:
        def shard(warm: str | None, state: str = "success") -> list:
            steps = [] if warm is None else [["Warm the schematic cache when its exact key missed", warm]]
            return ["check shard 1/3: a", "s", "e", state, steps]

        self.assertEqual(feed.tag_run([shard("skipped"), shard("skipped")]), ("full", "warm"))
        self.assertEqual(feed.tag_run([shard("skipped"), shard("success")]), ("full", "cold"))
        self.assertEqual(feed.tag_run([["schematic-warm", "s", "e", "success"], shard("skipped")]), ("full", "cold"))
        self.assertEqual(feed.tag_run([shard(None, "failure")]), ("full", None))
        docs = ["docs-light", "s", "e", "success", [["Quick docs checks", "success"], ["Light checks", "skipped"]]]
        light = ["docs-light", "s", "e", "success", [["Quick docs checks", "skipped"], ["Light checks", "success"]]]
        self.assertEqual(feed.tag_run([docs]), ("docs", None))
        self.assertEqual(feed.tag_run([light]), ("light", None))
        self.assertEqual(feed.tag_run([["plan", "s", "e", "success"]]), (None, None))
        self.assertEqual(feed.tag_run([["docs-light", "s", "e", "success"]]), (None, None))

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

    def test_panels_runs_and_steps_carry_cpu_and_the_cold_side_has_no_steps(self) -> None:
        names = [f"s{n}" for n in range(15)]
        names[0] = feed.PANELS_FIRST
        rows = [
            ["2026-12-20T01:%02d:00Z" % n, "panels", name, "4", "ok", "warm", "wt", "", "", "", "", "1.5"]
            for n, name in enumerate(names)
        ]
        self.assertEqual(feed.cpu_series(rows)["panels-warm"], [["2026-12-20T01:14:00Z", 22.5]])
        steps = feed.panel_steps(rows)["steps"]
        self.assertEqual((steps[0]["warm"]["cpu_median"], steps[0]["warm"]["cpu_n"]), (1.5, 1))
        self.assertNotIn("cold", steps[0])

    def cpu_rows(self) -> list[list[str]]:
        def r(stamp: str, step: str, cpu: str, result: str = "ok", runner: str = "ready", mode: str = "") -> list[str]:
            return [stamp, runner, step, "10", result, mode, "wt", "", "", "", "", cpu][: 12 if cpu != "-" else 7]

        steps = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        rows = [r(f"2026-12-20T01:0{i}:00Z", name, "2.0") for i, name in enumerate(steps)]
        rows += [r("2026-12-20T02:00:00Z", "run", "30.5", runner="static", mode="warm")]
        rows += [r("2026-12-20T03:00:00Z", "run", "-", runner="static", mode="cold")]
        return rows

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
