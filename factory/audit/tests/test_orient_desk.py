from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo")
import orient_desk as g  # noqa: E402

NOW = datetime(2026, 12, 11, 3, 0).astimezone()
QUEUE = """# Dispatch launch queue
Holder: hart-70 (Dispatch)
Running: ML-L1 (#2160), PMR-L4 (#2164)

Edit queue:
GIVEN: ML-L2
3. ML-L3 (after ML-L2)
5. UC-L5
"""


class DeskTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "desk-queue.md"

    def write(self, text: str, age: timedelta) -> None:
        self.path.write_text(text, encoding="utf-8")
        at = (NOW - age).timestamp()
        os.utime(self.path, (at, at))

    def test_a_missing_file_means_no_desk(self) -> None:
        self.assertEqual([g.DESK_NONE], g.desk_lines(self.path, NOW))
        self.assertEqual("Desk: none (first-come on make capacity)", g.DESK_NONE)

    def test_a_queue_older_than_90_minutes_means_no_desk(self) -> None:
        self.write(QUEUE, timedelta(minutes=91))
        self.assertEqual([g.DESK_NONE], g.desk_lines(self.path, NOW))

    def test_a_fresh_queue_prints_the_holder_and_the_first_lines(self) -> None:
        self.write(QUEUE, timedelta(minutes=5))
        out = g.desk_lines(self.path, NOW)
        self.assertEqual(
            f"Desk: hart-70 (Dispatch), queue of {NOW - timedelta(minutes=5):%H:%M} (leads ask", out[0][:51]
        )
        self.assertEqual("  Running: ML-L1 (#2160), PMR-L4 (#2164)", out[1])
        self.assertEqual(f"  and 1 more: {self.path}", out[-1])
        self.assertEqual(1 + g.DESK_LINES + 1, len(out))

    def test_no_holder_line_names_dispatch_and_long_lines_are_cut(self) -> None:
        self.write("# q\n" + "x" * 300 + "\n", timedelta(minutes=1))
        out = g.desk_lines(self.path, NOW)
        self.assertTrue(out[0].startswith("Desk: Dispatch, queue of"))
        self.assertEqual(2 + g.DESK_WIDTH, len(out[1]))
        self.assertTrue(out[1].endswith("..."))

    def test_an_empty_or_binary_queue_means_no_desk_and_a_future_time_counts_as_fresh(self) -> None:
        self.write("# only a heading\n\n```\n<!-- a note -->\n", timedelta(minutes=1))
        self.assertEqual([g.DESK_NONE], g.desk_lines(self.path, NOW))
        self.path.write_bytes(b"\xff\xfe queue line\n")
        at = (NOW + timedelta(minutes=10)).timestamp()
        os.utime(self.path, (at, at))
        self.assertEqual(2, len(g.desk_lines(self.path, NOW)))

    def test_the_default_path_is_the_desks_cache_file(self) -> None:
        with mock.patch.dict(os.environ, {g.DESK_ENV: ""}):
            self.assertEqual(Path.home() / ".cache/hart/desk-queue.md", g.desk_path())


if __name__ == "__main__":
    unittest.main()
