from __future__ import annotations

import datetime
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status")
import github_prs  # noqa: E402

NOW = datetime.datetime(2026, 12, 21, 12, 0, tzinfo=datetime.UTC)


def pr(number: int, state: str) -> dict[str, Any]:
    return {"number": number, "title": "t", "state": state, "isDraft": False, "body": "", "headRefName": "h",
            "createdAt": "", "updatedAt": "2026-12-21T11:00:00Z", "mergedAt": "", "url": "u"}  # fmt: skip


class LatestFromCache(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "prs-cache.json"
        self.calls: list[list[str]] = []

    def write(self, minutes: int) -> None:
        at = (NOW - datetime.timedelta(minutes=minutes)).isoformat()
        data = {"since": "2000-01-01T00:00:00Z", "at": at, "open_at": at}
        self.path.write_text(json.dumps(data | {"prs": [pr(1, "MERGED")], "open": [pr(9000, "OPEN")]}))

    def fake_gh(self, cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps([pr(9001, "OPEN")]), "")

    def numbers(self) -> list[int]:
        found = github_prs.latest(NOW, 14, self.tmp.name, self.fake_gh, self.path)
        assert found is not None
        return sorted(p["number"] for p in found)

    def test_a_fresh_cache_reads_no_github(self) -> None:
        self.write(1)
        self.assertEqual(self.numbers(), [1, 9000])
        self.assertEqual(self.calls, [])

    def test_a_stale_cache_reads_only_what_is_new(self) -> None:
        self.write(10)
        self.assertIsNone(github_prs.cached(NOW, self.path))
        self.assertIn(9001, self.numbers())
        self.assertTrue(any("--search" in c for c in self.calls))
        self.assertFalse(any("open" in c for c in self.calls), "the open list is not read in full")

    def test_no_cache_or_a_broken_one_reads_in_full(self) -> None:
        for text in ("", "[]", '{"at": 5}', json.dumps({"at": NOW.isoformat()})):
            self.path.write_text(text)
            self.calls.clear()
            self.assertIsNone(github_prs.cached(NOW, self.path), text)
            self.assertEqual(self.numbers(), [9001])
            self.assertTrue(any("open" in c for c in self.calls), text)
            self.path.unlink()


if __name__ == "__main__":
    unittest.main()
