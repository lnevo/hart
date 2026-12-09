#!/usr/bin/env python3
"""Host load samples on the status portal's project pages (tools/status/work.py)."""

import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/status", "tools/agent")
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))


def at(hhmm: str) -> str:
    return datetime.fromisoformat(f"2026-11-30T{hhmm}:00").replace(tzinfo=TZ).isoformat()


class ProjectSamplesTest(unittest.TestCase):
    def test_thinning_keeps_every_windows_sample(self):
        # why: 2026-12-09: a project page showed only Mac load; Windows comes every fifth minute and thinning dropped it
        p = work.Project(
            "p",
            "P",
            "done",
            "wiki/projects/p.md",
            timeline=[{"at": at("12:00"), "kind": "note"}, {"at": at("13:00"), "kind": "note"}],
            ended=at("13:00"),
        )
        samples = [
            {"at": at(f"12:{i:02d}"), "kind": "sample", **({"win_load1": 1.0} if i % 5 == 1 else {})} for i in range(60)
        ]
        with unittest.mock.patch.object(work, "SAMPLES_SHOWN", 10):
            got = work.project_samples(p, samples, datetime(2026, 11, 30, 14, 0, tzinfo=TZ))
        self.assertEqual(sum("win_load1" in s for s in got), 12)


if __name__ == "__main__":
    unittest.main()
