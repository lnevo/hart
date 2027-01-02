"""The landing and CI time of a landed PR: archive/history/wiki/projects/rerail.md, W7a."""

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
hartlib.root.use("www/scripts/tests")
import build_times_feed as feed  # noqa: E402
import build_times_github as github  # noqa: E402
import build_times_landing as landing  # noqa: E402
from build_times_support import log_of, ready_of  # noqa: E402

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


def row(stamp: str, step: str, secs: int, via: str) -> list[str]:
    return [stamp, "ready", step, str(secs), "ok", "", via]


class CiTime(unittest.TestCase):
    def ci_time(self, lines: list[list[str]], checks: list[list], heads: dict | None = None) -> list[list]:
        return landing.ci_time_series(ready_of(lines), landing.landed_prs(log_of(lines)), checks, heads or {})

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
        ci = [
            ["2026-12-19T01:30:00Z", 500, "full", "cold", 12, "aaa", "b"],
            ["2026-12-19T02:30:00Z", 330, "full", "warm", 12, "bbb", "b"],
            ["2026-12-19T03:30:00Z", 95, "docs", None, 13, "ccc", "b"],
        ]
        # why: PR 13 never landed (no land row) so it is not a point; PR 12 uses its last ready run (80 s) and last green run (330 s)
        self.assertEqual(
            self.ci_time(rows, ci), [["2026-12-19T02:30:00Z", 410, "full", "warm", 80, 330, 12, "hit", "full"]]
        )

    def test_ci_time_joins_a_merged_pr_run_whose_pull_requests_is_empty_by_branch_or_sha(self) -> None:
        rows = [
            row("2026-12-19T01:00:00Z", s, 10, via="t")
            for s in ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        ]
        rows[7] += ["", "", "", "pr=12 path=full"]
        rows.append(["2026-12-19T04:00:00Z", "land", "landed", "5", "ok", "", "wt", "", "", "", "pr=12"])
        # why: GitHub empties pull_requests once the PR merges, so the point has no PR number, only the branch and sha
        ci = [["2026-12-19T02:30:00Z", 330, "full", "warm", None, "bbb", "agent/x/topic"]]
        self.assertEqual(self.ci_time(rows, ci), [])
        by_branch = self.ci_time(rows, ci, {12: ("agent/x/topic", "zzz")})
        by_sha = self.ci_time(rows, ci, {12: ("other", "bbb")})
        self.assertEqual(by_branch, by_sha)
        self.assertEqual(len(by_branch), 1)
        self.assertEqual(by_branch[0][5], 330)
        # why: a run still naming a different PR is not this PR's even on the same branch
        other = [["2026-12-19T02:30:00Z", 330, "full", "warm", 99, "bbb", "agent/x/topic"]]
        self.assertEqual(self.ci_time(rows, other, {12: ("agent/x/topic", "bbb")}), [])

    def test_ci_time_gives_each_landed_pr_on_a_reused_branch_its_own_run(self) -> None:
        steps = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        rows = []
        for when, pr in (("2026-12-10T01:00:00Z", 100), ("2026-12-15T01:00:00Z", 200)):
            group = [row(when, s, 10, via="t") for s in steps]
            group[7] += ["", "", "", f"pr={pr} path=full"]
            rows += group + [[when, "land", "landed", "5", "ok", "", "wt", "", "", "", f"pr={pr}"]]
        # why: both runs are emptied of their PR number after the merge and carry the same branch; only the sha tells them apart
        ci = [
            ["2026-12-10T02:00:00Z", 300, "full", "warm", None, "aaa", "agent/x"],
            ["2026-12-15T02:00:00Z", 400, "full", "warm", None, "bbb", "agent/x"],
        ]
        heads = {100: ("agent/x", "aaa"), 200: ("agent/x", "bbb")}
        points = {p[6]: (p[0], p[5]) for p in self.ci_time(rows, ci, heads)}
        self.assertEqual(points, {100: ("2026-12-10T02:00:00Z", 300), 200: ("2026-12-15T02:00:00Z", 400)})
        # why: with no sha match the branch is the fallback, newest run
        self.assertEqual(self.ci_time(rows[:9], ci, {100: ("agent/x", "zzz")})[0][5], 400)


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
            log = Path(tmp) / "log.tsv"
            log.write_text(f"{at(900)}\tland\tlanded\t9\tok\t\twt\t\t\t\tpr=7\n", encoding="utf-8")
            asked: list[str] = []
            with (
                mock.patch.object(github, "CACHE", Path(tmp) / "cache"),
                mock.patch.object(github, "gh", self.fake(asked)),
                mock.patch.multiple(feed.build_times_code, code_size=mock.DEFAULT, code_files=mock.DEFAULT),
            ):
                built = feed.build({}, 2, True, log)
                self.assertEqual(sum("/pulls?" in a for a in asked), 1)
                self.assertEqual([a for a in asked if "/pulls/7" in a], [])
                with mock.patch.object(github, "gh", self.fake([], fail=True)):
                    again = feed.build(built, 2, True, log)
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
        found = landing.closed_prs(self.gh, "o/r", {r["id"]: r for r in runs}, self.cache)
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


if __name__ == "__main__":
    unittest.main()
