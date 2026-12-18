"""Clean merges on the portal: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

import json
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import merge_flow  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
DAY = date(2026, 12, 8)


def at(hhmm: str, day: str = "2026-12-08") -> str:
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=TZ).isoformat()


def utc(hhmm: str, day: str = "2026-12-08") -> str:
    return datetime.fromisoformat(at(hhmm, day)).astimezone(UTC).isoformat().replace("+00:00", "Z")


def pr(n: int, branch: str, merged: str, title: str = "work", commit: str = "") -> dict:
    return {"number": n, "title": title, "headRefName": branch, "mergedAt": utc(merged), "url": f"u/{n}",
            "mergeCommit": {"oid": commit or f"{n:040x}"}}  # fmt: skip


def run(branch: str, sha: str, conclusion: str, created: str, event: str = "pull_request", attempt: int = 1) -> dict:
    return {"databaseId": hash((branch, sha, created, attempt)), "conclusion": conclusion, "status": "completed",
            "attempt": attempt, "event": event, "headBranch": branch, "headSha": sha, "createdAt": utc(created), "url": "r"}  # fmt: skip


def land(n: int, text: str, hhmm: str) -> dict:
    return {"at": at(hhmm), "kind": "land", "text": text, "pr": n, "exit": 1}


def block(session: str, rule: str, hhmm: str) -> dict:
    return {"at": at(hhmm), "hook": "main_guard", "rule": rule, "session": session}


def kinds(evs=(), blocks=(), merged=(), runs=()) -> list[str]:
    _, f = merge_flow.build(list(evs), list(blocks), list(merged), list(runs), DAY, 14)
    return sorted(b["kind"] for b in f["breaks"])


class Breaks(unittest.TestCase):
    def test_land_stops_by_cause(self) -> None:
        evs = [
            land(1, "STOP: PR #1 conflicts with main: merge origin/main into agent/claude/a and push", "10:00"),
            land(2, "STOP: gh pr view failed (exit 1): GraphQL: Something went wrong", "10:05"),
            land(3, "STOP: no `check` check on 4d014d151f26 registered after 600 s. Nothing was merged.", "10:06"),
            land(4, "STOP: `check` on 6a6e2ec6e7f8 ended failure: not merged", "10:07"),
            land(5, "STOP: stopped by signal SIGTERM. Nothing was merged.", "10:08"),
        ]
        self.assertEqual(kinds(evs), ["collision", "tooling", "tooling", "tooling"])

    def test_a_repeated_conflict_stop_on_one_head_is_one_break(self) -> None:
        text = "STOP: PR #1954 conflicts with main: merge origin/main into agent/claude/c and push"
        a, b = "a" * 40, "b" * 40
        same = [land(1954, text, "17:44") | {"head": a}, land(1954, text, "19:46") | {"head": a}]
        self.assertEqual(kinds(same), ["collision"])
        moved = [land(1954, text, "17:44") | {"head": a}, land(1954, text, "17:46") | {"head": b}]
        self.assertEqual(kinds(moved), ["collision", "collision"])
        other = [land(1954, text, "17:44") | {"head": a}, land(1958, text, "17:44") | {"head": a}]
        self.assertEqual(kinds(other), ["collision", "collision"])

    def test_headless_conflict_stops_minutes_apart_are_one_break(self) -> None:
        text = "STOP: PR #1737 conflicts with main: merge origin/main into agent/claude/p and push"
        self.assertEqual(kinds([land(1954, text, "17:44"), land(1954, text, "17:46")]), ["collision"])
        self.assertEqual(kinds([land(1737, text, "00:29"), land(1737, text, "01:36")]), ["collision", "collision"])

    def test_headless_stops_every_ten_minutes_for_an_hour_are_several_breaks(self) -> None:
        text = "STOP: PR #7 conflicts with main: merge origin/main into agent/claude/p and push"
        evs = [land(7, text, f"{10 + m // 60:02d}:{m % 60:02d}") for m in range(0, 61, 10)]
        self.assertEqual(kinds(evs), ["collision"] * 4)

    def test_routine_stops_are_not_breaks(self) -> None:
        evs = [
            land(1, "STOP: PR #1 changes wiki/rulings.toml and its description has no review line", "10:00"),
            land(2, "STOP: ux-eight U-L3 ETA 10:00 has passed, and the dashboard's ETAs are always current", "10:01"),
            {"at": at("10:02"), "kind": "land", "text": "merged abc, main green", "pr": 3, "exit": 0},
        ]
        self.assertEqual(kinds(evs), [])

    def test_one_failed_commit_is_one_failure(self) -> None:
        sha = "6a6e2ec6e7f8" + "0" * 28
        evs = [land(4, "STOP: `check` on 6a6e2ec6e7f8 ended failure: not merged", "10:30")]
        merged = [pr(4, "agent/claude/x", "11:00")]
        runs = [run("agent/claude/x", sha, "failure", "10:20"), run("agent/claude/x", "9" * 40, "failure", "10:40")]
        self.assertEqual(kinds(evs, merged=merged, runs=runs), ["repeat"])

    def test_a_prs_first_failed_check_is_routine(self) -> None:
        merged = [pr(4, "x", "11:00")]
        self.assertEqual(kinds(merged=merged, runs=[run("x", "a" * 40, "failure", "10:00")]), [])
        evs = [{"at": at("10:30"), "kind": "remote", "text": "make remote exit 1", "branch": "x", "exit": 1}]
        self.assertEqual(kinds(evs, merged=merged, runs=[run("x", "a" * 40, "failure", "10:00")]), ["repeat"])

    def test_first_failures_are_counted_per_pr(self) -> None:
        merged = [pr(1, "a", "11:00"), pr(2, "b", "11:00")]
        runs = [run("a", "a" * 40, "failure", "10:00"), run("b", "b" * 40, "failure", "10:00")]
        self.assertEqual(kinds(merged=merged, runs=runs), [])

    def test_cancelled_runs_are_routine_and_reruns_count(self) -> None:
        runs = [run("b", "a" * 40, "cancelled", "09:00"), run("b", "b" * 40, "success", "09:10", attempt=2)]
        self.assertEqual(kinds(runs=runs), ["repeat"])

    def test_main_red_names_the_pr_that_merged(self) -> None:
        merged = [pr(7, "agent/claude/m", "11:00", commit="c" * 40)]
        _, f = merge_flow.build([], [], merged, [run("main", "c" * 40, "failure", "11:01", event="push")], DAY, 14)
        self.assertEqual([(b["kind"], b["pr"]) for b in f["breaks"]], [("main", 7)])
        self.assertEqual(f["days"][-1]["clean"], 0)

    def test_revert_is_main_broken(self) -> None:
        self.assertEqual(kinds(merged=[pr(8, "revert-7", "12:00", title='Revert "x"')]), ["main"])

    def test_a_second_failed_remote_is_a_repeated_check(self) -> None:
        evs = [{"at": at("08:00"), "kind": "remote", "text": "make remote exit 1", "branch": "b", "exit": 1},
               {"at": at("09:00"), "kind": "remote", "text": "make remote exit 1", "branch": "b", "exit": 1},
               {"at": at("09:30"), "kind": "remote", "text": "make remote exit 0", "branch": "b", "exit": 0}]  # fmt: skip
        self.assertEqual(kinds(evs), ["repeat"])

    def test_a_remote_run_that_never_reached_windows_is_no_break(self) -> None:
        evs = [{"at": at("08:00"), "kind": "remote", "text": "make remote exit 3", "branch": "b", "exit": 3},
               {"at": at("09:00"), "kind": "remote", "text": "make remote exit 3", "branch": "b", "exit": 3}]  # fmt: skip
        self.assertEqual(kinds(evs), [])
        self.assertEqual(merge_flow.remote_breaks(evs), [])

    def test_stuck_needs_three_in_a_row(self) -> None:
        blocks = [
            block("s1", "r", "10:00"),
            block("s1", "r", "10:01"),
            block("s1", "other", "10:02"),
            block("s1", "r", "10:03"),
        ]
        self.assertEqual(kinds(blocks=blocks), [])
        blocks = [block("s1", "r", "10:00"), block("s2", "r", "10:00"), block("s1", "r", "10:01"), block("s1", "r", "10:02"),
                  block("s1", "r", "10:03")]  # fmt: skip
        self.assertEqual(kinds(blocks=blocks), ["stuck"])

    def test_stuck_runs_are_counted_by_rule(self) -> None:
        blocks = [
            block(s, r, t) for s, r in (("s1", "r"), ("s2", "r"), ("s3", "q")) for t in ("10:00", "10:01", "10:02")
        ]
        _, f = merge_flow.build([], blocks, [], [], DAY, 14)
        self.assertEqual(f["stuck_rules"], [{"rule": "main_guard r", "n": 2}, {"rule": "main_guard q", "n": 1}])

    def test_a_long_pause_ends_a_run(self) -> None:
        blocks = [block("s1", "r", "10:00"), block("s1", "r", "10:01"), block("s1", "r", "11:00")]
        self.assertEqual(kinds(blocks=blocks), [])


class BlockLog(unittest.TestCase):
    def test_test_sessions_in_the_log_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "blocks.jsonl"
            rows = [block("s1", "r", "10:00"), block("ff77bba7-c768-40d8-9aa9-fc4caa746e4f", "r", "10:01")]
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            got = merge_flow.read_blocks(path, datetime.fromisoformat(at("09:00")))
            self.assertEqual([b["session"][:8] for b in got], ["ff77bba7"])


class Rate(unittest.TestCase):
    def test_a_branch_break_marks_the_pr_merged_after_it(self) -> None:
        merged = [pr(1, "a", "10:00"), pr(2, "b", "10:30"), pr(3, "c", "11:00"), pr(4, "d", "11:30")]
        runs = [run("b", "f" * 40, "failure", "10:05"), run("b", "c" * 40, "failure", "10:10"),
                run("d", "e" * 40, "failure", "11:35"), run("d", "d" * 40, "failure", "11:40")]  # fmt: skip
        _, f = merge_flow.build([], [], merged, runs, DAY, 14)
        today = f["days"][-1]
        self.assertEqual((today["merges"], today["clean"], f["rate_today"]), (4, 3, 75))
        self.assertEqual(sorted(b["pr"] or 0 for b in f["breaks"]), [0, 2])

    def test_days_oldest_first_and_week_rate(self) -> None:
        merged = [pr(1, "a", "10:00"), {**pr(2, "b", "10:00"), "mergedAt": utc("10:00", "2026-12-07")}]
        _, f = merge_flow.build([land(2, "STOP: PR #2 conflicts with main", "09:00")], [], merged, [], DAY, 14)
        self.assertEqual(len(f["days"]), 14)
        self.assertEqual(f["days"][-1]["day"], "2026-12-08")
        self.assertEqual((f["rate_today"], f["rate_week"]), (100, 50))

    def test_no_merges_today_has_no_rate(self) -> None:
        _, f = merge_flow.build([], [], [], [], DAY, 14)
        self.assertIsNone(f["rate_today"])
        self.assertIsNone(f["rate_week"])


class MergeCounts(unittest.TestCase):
    def friction(self, hhmm: str, day: str = "2026-12-08") -> dict:
        return {"at": at(hhmm, day), "kind": "friction", "sub": "conflict"}

    def test_an_empty_day_counts_zero(self) -> None:
        f = merge_flow.build([], [], [], [], DAY, 14)[1]
        t = f["days"][-1]
        self.assertEqual((t["merges"], t["clean"], t["broken"], t["friction"]), (0, 0, 0, 0))
        for k in ("merges", "broken", "repeat", "main", "friction"):
            self.assertEqual((f[f"{k}_today"], f[f"{k}_week"]), (0, 0))

    def test_a_day_of_only_broken_merges(self) -> None:
        merged = [pr(1, "a", "10:00"), pr(2, "b", "11:00")]
        runs = [run("a", "a" * 40, "failure", "09:00"), run("a", "b" * 40, "failure", "09:10"),
                run("b", "c" * 40, "failure", "10:00"), run("b", "d" * 40, "failure", "10:10")]  # fmt: skip
        f = merge_flow.build([], [], merged, runs, DAY, 14)[1]
        t = f["days"][-1]
        self.assertEqual((t["merges"], t["clean"], t["broken"]), (2, 0, 2))
        self.assertEqual((f["rate_today"], f["broken_today"], f["repeat_today"]), (0, 2, 2))

    def test_each_broken_merge_is_counted_once_under_its_first_break(self) -> None:
        merged = [pr(1, "a", "10:00"), pr(2, "b", "11:00"), pr(3, "c", "12:00")]
        evs = [land(1, "STOP: PR #1 conflicts with main", "09:00"), land(1, "STOP: gh pr merge failed", "09:30")]
        runs = [run("a", "a" * 40, "failure", "09:10"), run("a", "b" * 40, "failure", "09:20")]
        f = merge_flow.build(evs, [], merged, runs, DAY, 14)[1]
        t = f["days"][-1]
        self.assertEqual((t["merges"], t["clean"], t["broken"]), (3, 2, 1))
        self.assertEqual(t["broken_by"]["collision"], 1)
        self.assertEqual(sum(t["broken_by"].values()), t["broken"])
        self.assertGreater(sum(t["breaks"].values()), t["broken"])  # why: events outnumber the merges they touched

    def test_week_totals_cover_seven_days_and_friction_is_counted(self) -> None:
        old = {**pr(1, "a", "10:00"), "mergedAt": utc("10:00", "2026-12-01")}
        edge = {**pr(2, "b", "10:00"), "mergedAt": utc("10:00", "2026-12-02")}
        today = pr(3, "c", "10:00")
        evs = [self.friction("09:00", "2026-12-01"), self.friction("09:00", "2026-12-02"), self.friction("09:00")]
        f = merge_flow.build([], [], [old, edge, today], [], DAY, 14, friction=evs)[1]
        self.assertEqual((f["merges_today"], f["merges_week"]), (1, 2))
        self.assertEqual((f["friction_today"], f["friction_week"]), (1, 2))
        self.assertEqual((f["rate_today"], f["rate_week"]), (100, 100))


class TimeToMerge(unittest.TestCase):
    def start(self, hhmm: str, day: str = "2026-12-08") -> datetime:
        return datetime.fromisoformat(at(hhmm, day))

    def flow(self, merged, starts):
        return merge_flow.build([], [], merged, [], DAY, 14, starts)[1]

    def test_median_is_minutes_from_make_land_to_merge(self) -> None:
        merged = [pr(1, "a", "10:30"), pr(2, "b", "11:00"), pr(3, "c", "12:00")]
        starts = {1: [self.start("10:00")], 2: [self.start("10:40")], 3: [self.start("11:30")]}
        f = self.flow(merged, starts)
        self.assertEqual((f["median_today"], f["median_week"]), (30, 30))
        self.assertEqual(f["days"][-1]["median_min"], 30)

    def test_the_last_start_before_the_merge_counts(self) -> None:
        f = self.flow([pr(1, "a", "10:30")], {1: [self.start("09:00"), self.start("10:20"), self.start("11:00")]})
        self.assertEqual(f["median_today"], 10)

    def test_an_empty_day_has_no_median_and_no_crash(self) -> None:
        f = self.flow([], {})
        self.assertIsNone(f["median_today"])
        self.assertIsNone(f["median_week"])
        self.assertTrue(all(d["median_min"] is None for d in f["days"]))

    def test_a_pr_merged_without_make_land_is_left_out(self) -> None:
        merged = [pr(1, "a", "10:30"), pr(2, "b", "10:45")]
        f = self.flow(merged, {1: [self.start("10:00")]})
        self.assertEqual(f["median_today"], 30)
        self.assertEqual((f["days"][-1]["merges"], f["days"][-1]["clean"]), (2, 2))
        self.assertIsNone(self.flow([pr(2, "b", "10:45")], {1: [self.start("10:00")]})["median_today"])

    def test_a_land_across_midnight_counts_on_the_merge_day(self) -> None:
        merged = [pr(1, "a", "00:10", commit="a1" * 20)]
        merged[0]["mergedAt"] = utc("00:10", "2026-12-08")
        f = self.flow(merged, {1: [self.start("23:50", "2026-12-07")]})
        self.assertEqual(f["median_today"], 20)
        self.assertIsNone(f["days"][-2]["median_min"])

    def test_week_window_is_the_last_seven_days(self) -> None:
        old = {**pr(1, "a", "10:30"), "mergedAt": utc("10:30", "2026-12-01")}
        edge = {**pr(2, "b", "10:30"), "mergedAt": utc("10:30", "2026-12-02")}
        today = pr(3, "c", "10:30")
        starts = {
            1: [self.start("09:30", "2026-12-01")],
            2: [self.start("09:30", "2026-12-02")],
            3: [self.start("10:10")],
        }
        f = self.flow([old, edge, today], starts)
        self.assertEqual((f["median_today"], f["median_week"]), (20, 40))

    def test_the_clean_count_ignores_timing(self) -> None:
        merged = [pr(1, "a", "10:00"), pr(2, "b", "10:30")]
        runs = [run("b", "f" * 40, "failure", "10:05"), run("b", "c" * 40, "failure", "10:10")]
        base = merge_flow.build([], [], merged, runs, DAY, 14)[1]
        timed = merge_flow.build([], [], merged, runs, DAY, 14, {1: [self.start("09:00")]})[1]
        for k in ("rate_today", "rate_week"):
            self.assertEqual(base[k], timed[k])
        self.assertEqual(
            [(d["merges"], d["clean"]) for d in base["days"]], [(d["merges"], d["clean"]) for d in timed["days"]]
        )

    def test_land_logs_give_the_start_times(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "7.log").write_text(
                "2026-12-08 10:00:00 make land PR=7\n10:01 #7 waiting\n2026-12-08 10:20:00 make land PR=7\n"
            )
            (Path(d) / "8.log").write_text("not a start line\n")
            got = merge_flow.read_land_starts(Path(d), datetime.fromisoformat(at("00:00", "2026-12-01")))
            self.assertEqual(sorted(got), [7])
            self.assertEqual(len(got[7]), 2)
            self.assertEqual(merge_flow.read_land_starts(Path(d) / "none", datetime.now().astimezone()), {})


class GitHubCache(unittest.TestCase):
    def fake(self, calls: list[list[str]], fail: bool = False):
        def run_(cmd, **_kw):
            calls.append(cmd)
            if fail:
                raise subprocess.CalledProcessError(1, cmd)
            day = cmd[cmd.index("--search") + 1].split(":")[1] if "--search" in cmd else cmd[cmd.index("--created") + 1]
            if cmd[1] == "pr":
                out = [{**pr(int(day[-2:]), "b", "10:00"), "mergedAt": f"{day}T15:00:00Z"}]
            else:
                out = [
                    {
                        **run("b", "a" * 40, "success", "10:00"),
                        "databaseId": int(day[-2:]),
                        "createdAt": f"{day}T15:00:00Z",
                    }
                ]
            return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

        return run_

    def test_cold_reads_every_day_then_warm_reads_two(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            calls: list[list[str]] = []
            merged, runs, ok = merge_flow.github(self.fake(calls), DAY, 3, path)
            self.assertTrue(ok)
            self.assertEqual((len(calls), len(merged), len(runs)), (8, 4, 4))
            calls.clear()
            merged, runs, ok = merge_flow.github(self.fake(calls), DAY, 3, path, now=time.time() + merge_flow.TTL)
            self.assertEqual((len(calls), len(merged)), (4, 4))

    def test_within_the_ttl_the_cache_answers_without_gh(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            first = merge_flow.github(self.fake([]), DAY, 3, path, now=1000.0)
            calls: list[list[str]] = []
            again = merge_flow.github(self.fake(calls), DAY, 3, path, now=1000.0 + merge_flow.TTL - 1)
            self.assertEqual((calls, again), ([], first))
            merge_flow.github(self.fake(calls), DAY, 3, path, now=1000.0 + merge_flow.TTL)
            self.assertEqual(len(calls), 4)

    def test_a_new_day_reads_github_even_within_the_ttl(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            merge_flow.github(self.fake([]), DAY, 3, path, now=1000.0)
            calls: list[list[str]] = []
            merge_flow.github(self.fake(calls), DAY + timedelta(days=1), 3, path, now=1001.0)
            self.assertEqual(len(calls), 4)

    def test_a_failed_read_is_not_cached_as_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            merge_flow.github(self.fake([]), DAY, 3, path, now=1000.0)
            merge_flow.github(self.fake([], fail=True), DAY, 3, path, now=1000.0 + merge_flow.TTL)
            calls: list[list[str]] = []
            merge_flow.github(self.fake(calls), DAY, 3, path, now=1000.0 + merge_flow.TTL + 1)
            self.assertEqual(len(calls), 4)

    def test_a_failed_read_keeps_the_cache(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            merge_flow.github(self.fake([]), DAY, 3, path)
            before = path.read_text()
            _m, _r, ok = merge_flow.github(self.fake([], fail=True), DAY, 3, path, now=time.time() + merge_flow.TTL)
            self.assertFalse(ok)
            self.assertEqual(path.read_text(), before)


class WorkJson(unittest.TestCase):
    def test_merged_comes_from_the_flow_not_the_newest_prs(self) -> None:
        now = datetime.fromisoformat(at("15:00"))
        merged = [pr(n, f"b{n}", "10:00") for n in range(1, 151)]
        logs = work.Logs([], [], {}, [], flow=work.Flow(merged, [], [], {}))
        data = work.build(logs, now, name_check=lambda _t: None)
        self.assertEqual((data["merged_today"], len(data["merged"]), data["friction"]["rate_today"]), (150, 150, 100))

    def test_without_the_flow_the_prs_still_give_merges(self) -> None:
        now = datetime.fromisoformat(at("15:00"))
        prs = [{**pr(1, "b", "10:00"), "state": "MERGED", "createdAt": utc("09:00"), "closedAt": utc("10:00")}]
        data = work.build(work.Logs([], prs, {}, []), now, name_check=lambda _t: None)
        self.assertEqual((data["merged_today"], data["friction"]), (1, None))


if __name__ == "__main__":
    unittest.main()
