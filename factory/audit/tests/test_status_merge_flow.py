"""Merged PRs on the portal: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone, UTC
from pathlib import Path
from unittest import mock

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


class GitHubCache(unittest.TestCase):
    def fake(self, calls: list[list[str]], fail: bool = False):
        def run_(cmd, **_kw):
            calls.append(cmd)
            if fail:
                raise subprocess.CalledProcessError(1, cmd)
            day = cmd[cmd.index("--search") + 1].split(":")[1]
            out = [{**pr(int(day[-2:]), "b", "10:00"), "mergedAt": f"{day}T15:00:00Z"}]
            return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

        return run_

    def test_cold_reads_every_day_then_warm_reads_two(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            calls: list[list[str]] = []
            merged, ok = merge_flow.github(self.fake(calls), DAY, 3, path)
            self.assertTrue(ok)
            self.assertEqual((len(calls), len(merged)), (4, 4))
            calls.clear()
            merged, ok = merge_flow.github(self.fake(calls), DAY, 3, path, now=time.time() + merge_flow.TTL)
            self.assertEqual((len(calls), len(merged)), (2, 4))

    def test_within_the_ttl_the_cache_answers_without_gh(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            first = merge_flow.github(self.fake([]), DAY, 3, path, now=1000.0)
            calls: list[list[str]] = []
            again = merge_flow.github(self.fake(calls), DAY, 3, path, now=1000.0 + merge_flow.TTL - 1)
            self.assertEqual((calls, again), ([], first))
            merge_flow.github(self.fake(calls), DAY, 3, path, now=1000.0 + merge_flow.TTL)
            self.assertEqual(len(calls), 2)

    def test_a_new_day_reads_github_even_within_the_ttl(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            merge_flow.github(self.fake([]), DAY, 3, path, now=1000.0)
            calls: list[list[str]] = []
            merge_flow.github(self.fake(calls), DAY + timedelta(days=1), 3, path, now=1001.0)
            self.assertEqual(len(calls), 2)

    def test_a_failed_read_is_not_cached_as_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            merge_flow.github(self.fake([]), DAY, 3, path, now=1000.0)
            merge_flow.github(self.fake([], fail=True), DAY, 3, path, now=1000.0 + merge_flow.TTL)
            calls: list[list[str]] = []
            merge_flow.github(self.fake(calls), DAY, 3, path, now=1000.0 + merge_flow.TTL + 1)
            self.assertEqual(len(calls), 2)

    def test_a_failed_read_keeps_the_cache(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            merge_flow.github(self.fake([]), DAY, 3, path)
            before = path.read_text()
            _m, ok = merge_flow.github(self.fake([], fail=True), DAY, 3, path, now=time.time() + merge_flow.TTL)
            self.assertFalse(ok)
            self.assertEqual(path.read_text(), before)


class WorkJson(unittest.TestCase):
    def test_merged_comes_from_the_flow_not_the_newest_prs(self) -> None:
        now = datetime.fromisoformat(at("15:00"))
        merged = [pr(n, f"b{n}", "10:00") for n in range(1, 151)]
        logs = work.Logs([], [], {}, [], flow=merged)
        data = work.build(logs, now, name_check=lambda _t: None)
        self.assertEqual((data["merged_today"], len(data["merged"])), (150, 150))

    def test_without_the_flow_the_prs_still_give_merges(self) -> None:
        now = datetime.fromisoformat(at("15:00"))
        prs = [{**pr(1, "b", "10:00"), "state": "MERGED", "createdAt": utc("09:00"), "closedAt": utc("10:00")}]
        data = work.build(work.Logs([], prs, {}, []), now, name_check=lambda _t: None)
        self.assertEqual(data["merged_today"], 1)

    def test_a_github_answer_gives_the_merges_git_found_their_own_titles(self) -> None:
        answer = pr(1, "b", "10:00", "GitHub's title") | {"state": "MERGED", "createdAt": utc("09:00")}
        from_git = [pr(1, "b", "10:00", "git's title"), pr(2, "b2", "09:30", "only in git")]
        late = pr(2, "b2", "09:30", "late answer") | {"body": "Lane: A1 of wiki/projects/demo.md"}
        gh = mock.Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps([late]), ""))
        with (
            tempfile.TemporaryDirectory() as d,
            contextlib.redirect_stderr(io.StringIO()),
            mock.patch.object(work.events, "now", return_value=datetime.fromisoformat(at("15:00"))),
            mock.patch.object(work.events, "read", return_value=[]),
            mock.patch.object(work, "wiki_pages", return_value={}),
            mock.patch.object(work, "pull_requests", return_value=[answer]),
            mock.patch.object(work, "main_ci", return_value=None),
            mock.patch.object(work, "hook_blocks", return_value=[]),
            mock.patch.object(work.engineer, "read", return_value=[]),
            mock.patch.object(work.job_lanes, "read", return_value=work.job_lanes.Jobs([])),
            mock.patch.object(work.owners, "merged_files", return_value=lambda _n: []),
            mock.patch.object(work.sessions, "build", return_value=[]),
            mock.patch.object(work.decisions, "name_check", return_value=lambda _t: None),
            mock.patch.object(work.merge_flow, "CACHE", Path(d, "cache.json")),
            mock.patch.object(work.merge_local, "merged", return_value=from_git),
            mock.patch.object(work.gh_gate, "run", gh),  # why: no test may reach GitHub
        ):
            self.assertEqual(work.main([str(Path(d, "work.json")), "--no-sample"]), 0)
            data = json.loads(Path(d, "work.json").read_text(encoding="utf-8"))
        got = [(m["number"], m["title"]) for m in data["merged"]]
        self.assertEqual(got, [(1, "GitHub's title"), (2, "only in git")])
        # why: merge 2 is only in git, so its project comes from the search for late bodies
        self.assertEqual([m.get("project") for m in data["merged"]][1], "one-off-late-answer")


if __name__ == "__main__":
    unittest.main()
