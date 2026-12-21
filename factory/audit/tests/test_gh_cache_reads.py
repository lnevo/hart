"""Tests for the cached GitHub reads: work_state.pull_requests and agent_outcomes.main_seen."""

from __future__ import annotations

import datetime
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import agent_outcomes  # noqa: E402
import work_state  # noqa: E402

NOW = datetime.datetime(2026, 12, 21, 12, 0, tzinfo=datetime.UTC)


def pr(number: int, state: str) -> dict[str, Any]:
    return {"number": number, "title": "t", "state": state, "isDraft": False, "body": "", "headRefName": "h",
            "createdAt": "", "updatedAt": "2026-12-21T11:00:00Z", "mergedAt": "", "url": "u"}  # fmt: skip


class PullRequestsFromCache(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "prs-cache.json"
        self.calls: list[list[str]] = []

    def write(self, at: datetime.datetime, merged: int = work_state.MERGED_LIMIT + 5) -> None:
        data = {
            "since": "2000-01-01T00:00:00Z",
            "at": at.isoformat(),
            "prs": [pr(n, "MERGED") for n in range(1, merged + 1)],
            "open": [pr(9000, "OPEN")],
            "open_at": at.isoformat(),
        }
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def fake_gh(self, cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps([pr(9001, "OPEN")]), "")

    def read(self) -> Any:
        with mock.patch.object(work_state.events, "now", return_value=NOW):
            return work_state.pull_requests(self.fake_gh, cache=self.path)

    def test_a_fresh_cache_reads_no_github(self) -> None:
        self.write(NOW - datetime.timedelta(minutes=1))
        found = self.read()
        self.assertEqual(self.calls, [])
        numbers = [p["number"] for p in found]
        self.assertEqual(numbers[0], 9000)
        self.assertEqual(len(numbers), 1 + work_state.MERGED_LIMIT)
        self.assertEqual(numbers[1], work_state.MERGED_LIMIT + 5)
        self.assertNotIn("url", found[0])
        self.assertEqual(work_state.limit_notes(found), [
            f"Lanes: only the newest {work_state.MERGED_LIMIT} merged PRs were read; older merged lanes are not shown"
        ])  # fmt: skip

    def test_a_stale_cache_reads_only_what_is_new(self) -> None:
        self.write(NOW - datetime.timedelta(minutes=30))
        self.read()
        self.assertTrue(self.calls)
        self.assertTrue(any("--search" in c for c in self.calls))
        self.assertFalse(any("merged" in c for c in self.calls))

    def test_a_cache_with_few_merged_reads_in_full(self) -> None:
        self.write(NOW - datetime.timedelta(minutes=1), merged=3)
        self.read()
        states = [c[c.index("--state") + 1] for c in self.calls]
        self.assertEqual(states, ["open", "merged"])


class AttemptCache(unittest.TestCase):
    RUN = {"id": 7, "sha": "abc", "status": "completed", "conclusion": "failure", "attempt": 2, "at": "2026-12-20T10:00:00Z"}

    def chunks(self) -> list[list[dict[str, Any]]]:
        # why: the first chunk of the window holds the failed run; the others are empty
        return [[self.RUN], [], [], []]

    def test_a_finished_attempt_is_read_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kept = Path(tmp) / "attempts.json"
            ended = ("2026-12-20T10:05:00Z", {"step:build/lint": False})
            with (
                mock.patch.object(agent_outcomes, "gh_lines", side_effect=[*self.chunks(), []]) as lines,
                mock.patch.object(agent_outcomes, "attempt_failed", return_value=ended) as failed,
            ):
                first = agent_outcomes.main_seen(Path(tmp), NOW.date(), kept)
                reads = failed.call_count
                second = agent_outcomes.main_seen(Path(tmp), NOW.date(), kept)
            self.assertEqual(reads, 2)
            self.assertEqual(failed.call_count, 2)
            self.assertEqual(lines.call_count, 4 + 1)  # the second scoring reads only the chunk that holds today
            self.assertEqual(first, second)
            self.assertEqual(sorted(json.loads(kept.read_text())["attempts"]), ["7/1", "7/2"])

    def test_a_failed_read_is_not_cached(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kept = Path(tmp) / "attempts.json"
            with (
                mock.patch.object(agent_outcomes, "gh_lines", side_effect=self.chunks()),
                mock.patch.object(agent_outcomes, "attempt_failed", return_value=None),
            ):
                self.assertIsNone(agent_outcomes.main_seen(Path(tmp), NOW.date(), kept))
            self.assertFalse(kept.exists())


if __name__ == "__main__":
    unittest.main()
