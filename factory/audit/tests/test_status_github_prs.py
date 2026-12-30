"""Portal PRs by date: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import github_prs  # noqa: E402
import work  # noqa: E402

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
OPEN_PR = {"number": 7, "title": "PR 7", "state": "OPEN", "updatedAt": "2026-12-10T10:00:00Z", "statusCheckRollup": []}


class ByDate(unittest.TestCase):
    def setUp(self) -> None:
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory())) / "prs-cache.json"

    def read(self, gh: Callable[..., Any], now: datetime = NOW) -> list[dict[str, Any]] | None:
        return github_prs.read(gh, now, work.DAYS, "/repo", self.cache)

    def test_an_open_pr_no_longer_open_leaves_the_cache_until_a_search_reads_it(self) -> None:
        def none_open(argv: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")

        self.cache.write_text(
            json.dumps({"since": "2026-11-26T00:00:00Z", "at": NOW.isoformat(), "prs": [OPEN_PR]}), encoding="utf-8"
        )
        self.assertEqual(self.read(none_open, NOW + timedelta(minutes=1)), [])

    def test_a_gh_failure_returns_none_says_why_and_keeps_the_cache(self) -> None:
        def fails(argv: list[str], **_kw: Any) -> Any:
            raise subprocess.CalledProcessError(1, argv, stderr="HTTP 502")

        err = io.StringIO()
        with unittest.mock.patch.object(sys, "stderr", err):
            self.assertIsNone(self.read(fails))
        self.assertIn("work: gh pr list exit 1: HTTP 502", err.getvalue())
        self.assertFalse(self.cache.exists())


if __name__ == "__main__":
    unittest.main()
