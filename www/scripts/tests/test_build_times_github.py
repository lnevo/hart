"""GitHub's runs and jobs in the build-times feed (build_times_github.py)."""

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
import build_times_github as github  # noqa: E402
from build_times_util import job_name, parse  # noqa: E402


class Runs(unittest.TestCase):
    def test_run_wall_time_splits_pull_requests_from_main_pushes(self) -> None:
        runs = [
            {
                "id": 1,
                "event": "pull_request",
                "head_branch": "x",
                "run_started_at": "2026-12-19T01:00:00Z",
                "updated_at": "2026-12-19T01:04:00Z",
            },
            {
                "id": 1,
                "event": "push",
                "head_branch": "main",
                "run_started_at": "2026-12-19T02:00:00Z",
                "updated_at": "2026-12-19T02:05:00Z",
            },
            {
                "id": 1,
                "event": "push",
                "head_branch": "other",
                "run_started_at": "2026-12-19T02:00:00Z",
                "updated_at": "2026-12-19T02:05:00Z",
            },
        ]
        got = github.run_points(runs, {})
        self.assertEqual(got["ci-pr"], [["2026-12-19T01:04:00Z", 240, None, None, None, None, "x"]])
        self.assertEqual(got["ci-main"], [["2026-12-19T02:05:00Z", 300]])

    def test_job_durations_use_the_shard_name_without_its_label(self) -> None:
        jobs = [
            ["check shard 2/3: portal tests", "2026-12-19T01:00:00Z", "2026-12-19T01:03:00Z", "success"],
            ["guards", "2026-12-19T01:00:00Z", "2026-12-19T01:00:30Z", "failure"],
        ]
        self.assertEqual(
            github.job_points(jobs, "2026-12-19T01:10:00Z"), {"ci-shard-2": [["2026-12-19T01:03:00Z", 180]]}
        )

    def test_failed_runs_are_kept_for_attempts_and_out_of_the_medians(self) -> None:
        def run(conclusion: str) -> dict:
            return {
                "id": 1,
                "event": "pull_request",
                "head_branch": "x",
                "conclusion": conclusion,
                "created_at": "2026-12-19T00:59:00Z",
                "run_started_at": "2026-12-19T01:00:00Z",
                "updated_at": "2026-12-19T01:04:00Z",
            }

        got = github.run_points([run("success"), run("failure"), run("cancelled")], {})
        self.assertEqual(len(got["ci-pr"]), 1)
        self.assertEqual([p[2] for p in got["ci-pr-runs"]], ["success", "failure"])

    def test_pr_checks_from_run_created_with_slowest_shard_and_queue_wait(self) -> None:
        run = {
            "event": "pull_request",
            "created_at": "2026-12-19T01:00:00Z",
            "updated_at": "2026-12-19T01:10:00Z",
        }
        jobs = [["check shard 1/3: a", "2026-12-19T01:00:30Z", "2026-12-19T01:06:30Z", "success"]]
        got = github.pr_measures(run, jobs)
        self.assertEqual(got["ci-pr-wall"], [["2026-12-19T01:10:00Z", 600]])
        self.assertEqual(got["ci-pr-slowest-shard"], [["2026-12-19T01:10:00Z", 360]])
        self.assertEqual(got["ci-pr-queue-wait"], [["2026-12-19T01:10:00Z", 30]])
        self.assertEqual(github.pr_measures({**run, "event": "push"}, jobs), {})

    def test_a_re_run_is_measured_from_its_own_start(self) -> None:
        run = {
            "event": "pull_request",
            "created_at": "2026-12-19T01:00:00Z",
            "run_started_at": "2026-12-19T01:06:00Z",
            "updated_at": "2026-12-19T01:08:00Z",
        }
        jobs = [["plan", "2026-12-19T01:06:10Z", "2026-12-19T01:06:20Z", "success"]]
        got = github.pr_measures(run, jobs)
        self.assertEqual(got["ci-pr-wall"], [["2026-12-19T01:08:00Z", 120]])
        self.assertEqual(got["ci-pr-queue-wait"], [["2026-12-19T01:08:00Z", 10]])

    def test_a_run_is_tagged_full_docs_or_light_from_its_jobs_and_full_runs_cold_or_warm(self) -> None:
        def shard(warm: str | None, state: str = "success") -> list:
            steps = [] if warm is None else [["Warm the schematic cache when its exact key missed", warm]]
            return ["check shard 1/3: a", "s", "e", state, steps]

        self.assertEqual(github.tag_run([shard("skipped"), shard("skipped")]), ("full", "warm"))
        self.assertEqual(github.tag_run([shard("skipped"), shard("success")]), ("full", "cold"))
        self.assertEqual(github.tag_run([["schematic-warm", "s", "e", "success"], shard("skipped")]), ("full", "cold"))
        self.assertEqual(github.tag_run([shard(None, "failure")]), ("full", None))
        self.assertEqual(github.tag_run([["checks", "s", "e", "success", []]]), ("full", None))
        docs = ["docs-light", "s", "e", "success", [["Quick docs checks", "success"], ["Light checks", "skipped"]]]
        light = ["docs-light", "s", "e", "success", [["Quick docs checks", "skipped"], ["Light checks", "success"]]]
        self.assertEqual(github.tag_run([docs]), ("docs", None))
        self.assertEqual(github.tag_run([light]), ("light", None))
        self.assertEqual(github.tag_run([["plan", "s", "e", "success"]]), (None, None))
        self.assertEqual(github.tag_run([["docs-light", "s", "e", "success"]]), (None, None))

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

        got = github.run_points([run(1, "success"), run(2, "failure")], {1: ("full", "warm"), 2: ("docs", None)})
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

    def test_main_push_is_ran_or_reused_by_its_shard_jobs(self) -> None:
        shard = lambda c: ["check shard 1/3", None, None, c, []]  # noqa: E731
        self.assertEqual(github.main_tag([shard("success"), shard("success")]), "ran")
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
        self.assertEqual(github.main_tag(reused), "reused")
        self.assertEqual(github.main_tag([["guards", None, None, "skipped"], shard("success")]), "ran")
        self.assertIsNone(github.main_tag([["guards", None, None, "success"]]))
        self.assertEqual(github.main_tag([["check", None, None, "success"]]), "reused")

    def test_the_one_check_job_keeps_the_name_of_the_job_that_ran_its_path_before(self) -> None:
        for ran, name in (("Run ./factory/check.sh", "checks"), ("Quick docs checks", "docs-light"), ("", "check")):
            steps = [
                {"name": n, "conclusion": "success" if n == ran else "skipped"}
                for n in ("Run ./factory/check.sh", "Quick docs checks")
            ]
            self.assertEqual(job_name({"name": "check", "steps": steps}), name)
        self.assertEqual(job_name({"name": "guards"}), "guards")
        self.assertIsNone(github.main_tag([["plan", None, None, "success"]]))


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
        mock.patch.object(github, "CACHE", Path(self.tmp.name)).start()
        mock.patch.object(github, "gh", self.fake).start()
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
        page, day = (int(args[0].split("&page=")[1].split("&")[0]), args[0].split("created=")[1])
        return {"workflow_runs": self.by_day.get(day, [])[(page - 1) * 100 : page * 100]}

    def refresh(self, today: str, since: str) -> list[int]:
        class Now(datetime):
            @classmethod
            def now(cls, tz: object = None) -> "Now":
                return cls.fromisoformat(today + "T12:00:00+00:00")

        with mock.patch.object(github, "datetime", Now):
            kept = github.refresh_runs(github.load_runs(), parse(since)).values()
        return sorted((r["id"] for r in kept if r["status"] == "completed"), reverse=True)

    def test_a_cold_cache_reads_every_day_and_a_warm_one_only_the_newest_day_on(self) -> None:
        self.by_day = {
            "2026-12-18": [api_run(1, "2026-12-18T01:00:00Z")],
            "2026-12-19": [api_run(2, "2026-12-19T01:00:00Z")],
        }
        cold = self.refresh("2026-12-19", "2026-12-17T00:00:00Z")
        self.assertEqual(cold, [2, 1])
        self.assertEqual(len(self.asked), 3)
        self.asked.clear()
        self.by_day["2026-12-19"].insert(0, api_run(3, "2026-12-19T05:00:00Z"))
        warm = self.refresh("2026-12-19", "2026-12-17T00:00:00Z")
        self.assertEqual(warm, [3, 2, 1])
        self.assertEqual(len(self.asked), 1)
        self.assertIn("created=2026-12-19", self.asked[0])

    def test_the_cache_keeps_only_the_fields_the_feed_reads(self) -> None:
        self.by_day = {"2026-12-19": [api_run(2, "2026-12-19T01:00:00Z")]}
        self.refresh("2026-12-19", "2026-12-19T00:00:00Z")
        kept = github.load_runs()[2]
        self.assertNotIn("jobs_url", kept)
        self.assertEqual(kept["pull_requests"], [{"number": 7}])

    def test_a_run_in_progress_is_read_by_id_until_it_completes_and_then_never_again(self) -> None:
        self.by_day = {"2026-12-19": [api_run(5, "2026-12-19T01:00:00Z", "in_progress", None)]}
        self.assertEqual(self.refresh("2026-12-19", "2026-12-19T00:00:00Z"), [])
        self.asked.clear()
        self.by_day = {"2026-12-19": []}
        self.by_id = {5: api_run(5, "2026-12-19T01:00:00Z")}
        self.assertEqual(self.refresh("2026-12-19", "2026-12-19T00:00:00Z"), [5])
        self.assertTrue(any(a.endswith("/runs/5") for a in self.asked))
        self.asked.clear()
        self.refresh("2026-12-19", "2026-12-19T00:00:00Z")
        self.assertFalse(any("/runs/5" in a for a in self.asked))

    def test_a_run_github_no_longer_has_is_dropped(self) -> None:
        self.by_day = {"2026-12-19": [api_run(5, "2026-12-19T01:00:00Z", "queued", None)]}
        self.refresh("2026-12-19", "2026-12-19T00:00:00Z")
        self.by_day = {"2026-12-19": []}
        self.assertEqual(self.refresh("2026-12-19", "2026-12-19T00:00:00Z"), [])
        self.assertNotIn(5, github.load_runs())

    def test_a_failed_read_keeps_the_old_cache(self) -> None:
        self.by_day = {"2026-12-19": [api_run(2, "2026-12-19T01:00:00Z")]}
        self.refresh("2026-12-19", "2026-12-19T00:00:00Z")

        def broken(args: list[str]) -> dict:
            raise RuntimeError("no network")

        with mock.patch.object(github, "gh", broken), self.assertRaises(RuntimeError):
            github.refresh_runs(github.load_runs(), parse("2026-12-19T00:00:00Z"))
        self.assertIn(2, github.load_runs())

    def test_runs_older_than_the_window_leave_the_cache(self) -> None:
        self.by_day = {
            "2026-12-10": [api_run(1, "2026-12-10T01:00:00Z")],
            "2026-12-19": [api_run(2, "2026-12-19T01:00:00Z")],
        }
        self.refresh("2026-12-19", "2026-12-09T00:00:00Z")
        self.refresh("2026-12-19", "2026-12-15T00:00:00Z")
        self.assertEqual(list(github.load_runs()), [2])

    def test_a_busy_day_is_read_newest_first_only_down_to_the_newest_held_run(self) -> None:
        listed = [api_run(n, f"2026-12-19T{n // 60:02d}:{n % 60:02d}:00Z") for n in range(250, -1, -1)]
        self.by_day = {"2026-12-19": listed[1:]}
        self.assertEqual(len(self.refresh("2026-12-19", "2026-12-19T00:00:00Z")), 250)
        self.assertEqual(len(self.asked), 3)
        self.asked.clear()
        self.by_day = {"2026-12-19": listed}
        self.assertEqual(len(self.refresh("2026-12-19", "2026-12-19T00:00:00Z")), 251)
        self.assertEqual(len(self.asked), 1)


if __name__ == "__main__":
    unittest.main()
