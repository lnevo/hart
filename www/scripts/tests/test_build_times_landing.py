"""The landing series and any number of test groups: wiki/projects/rerail.md, W7a."""

import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_feed as feed  # noqa: E402
import build_times_landing as landing  # noqa: E402

DAY = datetime.now(UTC).replace(hour=1, minute=0, second=0, microsecond=0) - timedelta(days=1)


def at(secs: int) -> str:
    return (DAY + timedelta(seconds=secs)).strftime("%Y-%m-%dT%H:%M:%SZ")


def job(name: str, start: int, end: int, result: str = "success") -> list:
    return [name, at(start), at(end), result, []]


def full_jobs(begin: int, groups: int = 3) -> list[list]:
    shards = [job(f"check shard {n}/{groups}: g{n}", begin + 50, begin + 100 + 10 * n) for n in range(1, groups + 1)]
    return [
        job("plan", begin + 5, begin + 25),
        job("schematic-warm", begin + 30, begin + 45),
        job("guards", begin + 30, begin + 60),
        *shards,
        job("check", begin + 150, begin + 160),
    ]


def run(number: int, created: int, sha: str = "h1", event: str = "pull_request", **more: str) -> dict:
    return {
        "id": number,
        "event": event,
        "conclusion": "success",
        "status": "completed",
        "head_sha": sha,
        "head_branch": "main" if event == "push" else "topic",
        "created_at": at(created),
        "run_started_at": at(created),
        "updated_at": at(created + 170),
        **more,
    }


def pull(number: int = 7, opened: int = 0, merged: int = 1000, sha: str = "h1", merge: str = "m1") -> dict:
    return {
        "number": number,
        "created_at": at(opened),
        "merged_at": at(merged),
        "merge_commit_sha": merge,
        "head": {"ref": "topic", "sha": sha},
        "base": {"ref": "main"},
    }


def total(parts: dict) -> int:
    return sum(v for k, v in parts.items() if k not in ("main", "main_tag"))


class Landing(unittest.TestCase):
    def test_the_parts_add_up_to_opened_to_merged_and_main_is_beside_them(self) -> None:
        runs = [
            (run(1, 300), full_jobs(300), "full"),
            (run(2, 1010, "m1", "push", updated_at=at(1100)), [], "ran"),
        ]
        ((stamp, secs, number, parts),) = landing.landing_series([pull()], runs)
        self.assertEqual((stamp, secs, number), (at(1000), 1000, 7))
        self.assertEqual(
            parts,
            {
                "before_push": 300,
                "push": 0,
                "plan": 20,
                "schematic_warm": 15,
                "group": 80,
                "docs": 0,
                "gate": 10,
                "merge": 540,
                "wait": 35,
                "main": 90,
                "main_tag": "ran",
            },
        )
        self.assertEqual(total(parts), secs)

    def test_a_push_after_a_red_run_counts_before_the_last_push(self) -> None:
        red = run(1, 30, "h0", conclusion="failure")
        runs = [(red, full_jobs(30), "full"), (run(2, 500), full_jobs(500), "full")]
        ((_, secs, _, parts),) = landing.landing_series([pull()], runs)
        self.assertEqual((parts["before_push"], total(parts)), (500, secs))

    def test_a_docs_only_run_has_no_group_and_adds_up(self) -> None:
        jobs = [job("plan", 5, 25), job("guards", 30, 40), job("docs-light", 30, 90), job("check", 95, 100)]
        ((_, secs, _, parts),) = landing.landing_series([pull()], [(run(1, 0), jobs, "docs")])
        self.assertEqual((parts["group"], parts["docs"], total(parts)), (0, 60, secs))

    def test_main_is_joined_by_the_merge_commit_and_a_reused_result_says_so(self) -> None:
        runs = [
            (run(1, 0), full_jobs(0), "full"),
            (run(2, 1005, "other", "push", updated_at=at(1400)), [], "ran"),
            (run(3, 1010, "m1", "push", updated_at=at(1025)), [], "reused"),
        ]
        ((_, _, _, parts),) = landing.landing_series([pull()], runs)
        self.assertEqual((parts["main"], parts["main_tag"]), (15, "reused"))

    def test_a_pr_whose_facts_are_missing_gives_no_point(self) -> None:
        good = (run(1, 0), full_jobs(0), "full")
        no_gate = [j for j in full_jobs(0) if j[0] != "check"]
        kept = run(1, 0, run_started_at=at(90))
        for pr, runs in (
            (pull(sha="h2"), [good]),
            (pull(merged=100), [good]),
            ({**pull(), "merged_at": None}, [good]),
            ({**pull(), "base": {"ref": "other"}}, [good]),
            (pull(), [(run(1, 0), no_gate, "full")]),
            (pull(), [(kept, full_jobs(0), "full")]),
            (pull(), []),
        ):
            self.assertEqual(landing.landing_series([pr], runs), [], (pr, runs))


class Groups(unittest.TestCase):
    def test_one_three_and_four_groups_are_full_runs_each_with_its_own_series(self) -> None:
        for count in (1, 3, 4):
            with self.subTest(count):
                jobs = full_jobs(0, count)
                self.assertEqual(feed.tag_run(jobs)[0], "full")
                self.assertEqual(feed.main_tag(jobs), "ran")
                measures = feed.pr_measures(run(1, 0), jobs)
                self.assertEqual(measures["ci-pr-slowest-shard"], [[at(170), 50 + 10 * count]])
                ids = [f"ci-shard-{n}" for n in range(1, count + 1)]
                self.assertEqual([k for k in feed.job_points(jobs, at(170)) if k.startswith("ci-shard")], ids)
                with mock.patch.object(feed, "safe_ci_series", return_value=feed.job_points(jobs, at(170))):
                    built = feed.build(Path("/nonexistent"), 90, False, None)
                labels = {s["id"]: s["label"] for s in built["series"]}
                self.assertEqual(
                    {k: v for k, v in labels.items() if "shard" in k}, {i: f"CI test group {i[-1]}" for i in ids}
                )


class Build(unittest.TestCase):
    def fake(self, asked: list[str], fail: bool = False):
        def gh(args: list[str]):
            asked.append(args[0])
            if fail:
                raise RuntimeError("HTTP 502")
            if "/pulls?" in args[0]:
                return [pull()]
            if "/pulls/" in args[0]:
                return {"merged_at": None}
            if "/jobs" in args[0]:
                return {
                    "jobs": [
                        {"name": j[0], "started_at": j[1], "completed_at": j[2], "conclusion": j[3]}
                        for j in full_jobs(0)
                    ]
                }
            return {"workflow_runs": [run(1, 0)] if args[0].endswith(f"created={DAY.date()}") else []}

        return gh

    def test_one_list_call_and_an_unreadable_github_keeps_the_points(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out, log = Path(tmp) / "feed.json", Path(tmp) / "log.tsv"
            log.write_text(f"{at(900)}\tland\tlanded\t9\tok\t\twt\t\t\t\tpr=7\n", encoding="utf-8")
            asked: list[str] = []
            with mock.patch.object(feed, "CACHE", Path(tmp) / "cache"), mock.patch.object(feed, "gh", self.fake(asked)):
                built = feed.build(out, 2, True, log)
                self.assertEqual(sum("/pulls?" in a for a in asked), 1)
                self.assertEqual([a for a in asked if "/pulls/7" in a], [])
                out.write_text(feed.json.dumps(built), encoding="utf-8")
                with mock.patch.object(feed, "gh", self.fake([], fail=True)):
                    again = feed.build(out, 2, True, log)
        series = {s["id"]: s for s in built["series"]}
        self.assertEqual(series["landing"]["source"], "CI")
        self.assertEqual(series["landing"]["points"][0][:3], [at(1000), 1000, 7])
        self.assertEqual({s["id"]: s for s in again["series"]}["landing"], series["landing"])


class ListCall(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.now = datetime.now(UTC)
        self.listed: list[dict] = []
        self.calls = 0
        self.down = False

    def gh(self, _args: list[str]) -> list[dict]:
        self.calls += 1
        if self.down:
            raise RuntimeError("HTTP 502")
        return self.listed

    def ask(self, *runs: dict) -> list[int]:
        found = landing.closed_prs(self.gh, "o/r", True, {r["id"]: r for r in runs}, self.cache)
        return [p["number"] for p in found]

    def main_run(self, number: int, sha: str) -> dict:
        return run(number, 0, sha, "push", created_at=self.now.strftime("%Y-%m-%dT%H:%M:%SZ"))

    def test_nothing_new_reuses_the_list_without_a_call(self) -> None:
        self.listed = [pull()]
        seen = [self.main_run(1, "m1"), run(2, 0)]
        self.assertEqual((self.ask(*seen), self.ask(*seen), self.ask(*seen, run(3, 5)), self.calls), ([7], [7], [7], 1))

    def test_a_merge_that_appears_late_or_after_a_failed_call_is_asked_again(self) -> None:
        self.listed = [pull()]
        self.ask()
        late = self.main_run(1, "m2")
        self.assertEqual((self.ask(late), self.calls), ([7], 2))
        self.down = True
        self.assertEqual((self.ask(late), self.calls), ([7], 3))
        self.down, self.listed = False, [pull(8, merge="m2"), pull()]
        self.assertEqual((self.ask(late), self.ask(late), self.calls), ([8, 7], [8, 7], 4))


class Ready(unittest.TestCase):
    def rows(self) -> list[list[str]]:
        def row(secs: int, step: str, took: int, runner: str = "ready") -> list[str]:
            return [at(secs), runner, step, str(took), "ok", "", "wt", "", "", "", "run=r1"]

        steps = ("start", "commit", "merge", "checks", "named-tests")
        return [
            *(row(n, s, 10) for n, s in enumerate(steps)),
            row(20, "golden", 33, "ready-step"),
            row(21, "tests", 40),
            row(22, "push", 10),
            row(23, "pr", 10),
        ]

    def test_ready_total_counts_the_named_tests_and_golden_is_the_ready_step_row(self) -> None:
        got = feed.ready_series(self.rows())
        self.assertEqual(got["ready-total"], [[at(23), 110]])
        self.assertEqual(got["ready-golden"], [[at(20), 33]])


if __name__ == "__main__":
    unittest.main()
