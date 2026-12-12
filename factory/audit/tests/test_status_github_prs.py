"""Portal PRs by date: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import github_prs  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)


def pr(number: int, updated: str, state: str = "MERGED", body: str = "") -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": f"agent/claude/b{number}",
        "createdAt": updated,
        "updatedAt": updated,
        "mergedAt": updated if state == "MERGED" else None,
        "closedAt": updated if state != "OPEN" else None,
        "url": f"https://example.invalid/{number}",
        "isDraft": False,
        "body": body,
        "statusCheckRollup": [],
    }


class FakeGh:
    # why: answers `gh pr list` as GitHub does: --state open, or a search on updated: (a day or >= a time)
    def __init__(self, prs: list[dict[str, Any]], fail: bool = False) -> None:
        self.prs, self.fail = prs, fail
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        if self.fail:
            raise subprocess.CalledProcessError(1, argv, stderr="HTTP 502")
        limit = int(argv[argv.index("--limit") + 1])
        if "--search" in argv:
            term = argv[argv.index("--search") + 1].removeprefix("updated:")
            if term.startswith(">="):
                found = [p for p in self.prs if p["updatedAt"] >= term[2:]]
            else:
                found = [p for p in self.prs if p["updatedAt"][:10] == term]
        else:
            found = [p for p in self.prs if p["state"] == "OPEN"]
        found = sorted(found, key=lambda p: p["number"], reverse=True)[:limit]
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(found), stderr="")


def busy_day() -> list[dict[str, Any]]:
    # why: #2018 merged on 2026-12-09; the 100 PRs after it fill the old `--limit 100` window
    lane = pr(2018, "2026-12-09T16:10:00Z", body="Lane U-lane-ids of wiki/projects/unowned.md\n\nx")
    newer = [pr(2020 + i, f"2026-12-10T{10 + i // 60:02d}:{i % 60:02d}:00Z") for i in range(100)]
    return [lane, *newer, pr(1500, "2026-11-01T09:00:00Z")]


class ByDate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "prs-cache.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def read(self, gh: FakeGh, now: datetime = NOW) -> list[dict[str, Any]] | None:
        return github_prs.read(gh, now, work.DAYS, "/repo", self.cache)

    def test_a_merged_pr_older_than_the_newest_100_keeps_its_unowned_lane_merged(self) -> None:
        prs = self.read(FakeGh(busy_day()))
        assert prs is not None
        self.assertIn(2018, [p["number"] for p in prs])
        self.assertNotIn(1500, [p["number"] for p in prs], "updated before the window")
        self.assertEqual([p["number"] for p in prs], sorted((p["number"] for p in prs), reverse=True))
        evs = [
            {"at": "2026-12-09T10:49:16-05:00", "kind": "note", "project": "unowned", "lane": "U-lane-ids",
             "eta": "11:06", "text": "build started"},
            {"at": "2026-12-09T11:20:00-05:00", "kind": "project", "project": "unowned", "status": "done",
             "source": "reconcile"},
        ]  # fmt: skip
        same_day = datetime(2026, 12, 9, 13, 0, tzinfo=TZ)
        data = work.build(work.Logs(evs, prs, {}, [], trees=[]), same_day, name_check=lambda _t: None)
        got = {
            ln["id"]: (ln["status"], ln["prs"])
            for p in data["projects"]
            if p.get("wave") == unowned.ID
            for ln in p["lanes"]
        }
        self.assertEqual(got["U-lane-ids"], ("merged", [2018]))
        newest_100 = sorted(prs, key=lambda p: p["number"], reverse=True)[:100]
        # why: with #2018 unread the lane keeps its ETA note open, so reconcile never closed the project
        old = work.build(work.Logs(evs[:1], newest_100, {}, [], trees=[]), same_day, name_check=lambda _t: None)
        lane = [
            ln for p in old["projects"] if p.get("wave") == unowned.ID for ln in p["lanes"] if ln["id"] == "U-lane-ids"
        ]
        self.assertEqual([ln["status"] for ln in lane], ["queued"], "the old window lost #2018")

    def test_a_cold_cache_reads_each_day_of_the_window_and_the_open_prs(self) -> None:
        gh = FakeGh(busy_day())
        self.read(gh)
        terms = [c[c.index("--search") + 1] for c in gh.calls if "--search" in c]
        self.assertEqual((terms[0], terms[-1], len(terms)), ("updated:2026-11-26", "updated:2026-12-10", 15))
        self.assertIn(["--state", "open"], [c[5:7] for c in gh.calls])

    def test_a_warm_cache_searches_only_since_the_last_run_and_keeps_older_merges(self) -> None:
        self.read(FakeGh(busy_day()))
        later = busy_day()[:1] + [pr(2200, "2026-12-10T17:30:00Z", "OPEN")]
        gh = FakeGh(later)
        prs = self.read(gh, NOW + timedelta(minutes=1))
        assert prs is not None
        terms = [c[c.index("--search") + 1] for c in gh.calls if "--search" in c]
        self.assertEqual(terms, ["updated:>=2026-12-10T16:00:00Z"], "the last run less an hour, in UTC")
        numbers = [p["number"] for p in prs]
        self.assertEqual((numbers[0], 2018 in numbers, 2119 in numbers), (2200, True, True))

    def test_an_open_pr_no_longer_open_leaves_the_cache_until_a_search_reads_it(self) -> None:
        self.cache.write_text(
            json.dumps(
                {"since": "2026-11-26T00:00:00Z", "at": NOW.isoformat(), "prs": [pr(7, "2026-12-10T10:00:00Z", "OPEN")]}
            )
        )
        prs = self.read(FakeGh([]), NOW + timedelta(minutes=1))
        self.assertEqual(prs, [])

    def test_a_gh_failure_returns_none_says_why_and_keeps_the_cache(self) -> None:
        err = io.StringIO()
        with unittest.mock.patch.object(sys, "stderr", err):
            self.assertIsNone(self.read(FakeGh(busy_day(), fail=True)))
        self.assertIn("work: gh pr list exit 1: HTTP 502", err.getvalue())
        self.assertFalse(self.cache.exists())

    def test_empty_gh_output_returns_none_and_says_why(self) -> None:
        def empty(argv: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        err = io.StringIO()
        with unittest.mock.patch.object(sys, "stderr", err):
            self.assertIsNone(github_prs.gh_list(empty, ["--state", "open"], "/repo"))
            self.assertIsNone(github_prs.read(empty, NOW, work.DAYS, "/repo", self.cache))
        self.assertIn("work: gh pr list gave no output", err.getvalue())
        self.assertFalse(self.cache.exists())

    def test_a_search_that_hits_the_cap_is_named_on_stderr(self) -> None:
        many = [pr(3000 + i, "2026-12-10T10:00:00Z") for i in range(github_prs.SEARCH_CAP)]
        err = io.StringIO()
        with unittest.mock.patch.object(sys, "stderr", err):
            prs = self.read(FakeGh(many))
        self.assertEqual(len(prs or []), github_prs.SEARCH_CAP)
        self.assertIn("'updated:2026-12-10' hit 1000 results", err.getvalue())

    def test_the_search_terms_stay_in_utc(self) -> None:
        start = datetime(2026, 12, 9, 22, 0, tzinfo=TZ)
        self.assertEqual(github_prs.searches(start, start + timedelta(hours=2)), ["updated:>=2026-12-10T03:00:00Z"])
        self.assertEqual(
            github_prs.searches(start, start + timedelta(days=2)),
            ["updated:2026-12-10", "updated:2026-12-11", "updated:2026-12-12"],
        )
        self.assertEqual(github_prs.stamp(datetime(2026, 12, 10, tzinfo=UTC)), "2026-12-10T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
