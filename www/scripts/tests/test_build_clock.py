"""Two builds of one tree write the same bytes: Lane G0 of wiki/projects/repo-trim.md."""

from __future__ import annotations

import os
import shutil
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import files  # noqa: E402

hartlib.root.use("www/scripts", "www/scripts/tests", "docs/wiring/scripts")
import build_wiring_json as BW  # noqa: E402
from search_index_support import _index, _page, _site  # noqa: E402

FIXED = {files.BUILD_TIME_ENV: "1765584000"}  # why: 2025-12-13 00:00 UTC


class BuildTime(unittest.TestCase):
    def test_the_variable_fixes_the_time(self) -> None:
        with mock.patch.dict(os.environ, FIXED):
            self.assertEqual(datetime(2025, 12, 13, tzinfo=UTC), files.build_time())

    def test_without_it_the_time_is_now(self) -> None:
        with mock.patch.dict(os.environ, {files.BUILD_TIME_ENV: ""}):
            self.assertLess(abs(datetime.now(UTC) - files.build_time()), timedelta(seconds=5))

    def test_a_value_that_is_not_seconds_is_refused(self) -> None:
        with mock.patch.dict(os.environ, {files.BUILD_TIME_ENV: "yesterday"}), self.assertRaises(ValueError):
            files.build_time()


class TwoBuildsEqual(unittest.TestCase):
    def test_the_search_index_is_byte_identical(self) -> None:
        written = []
        with mock.patch.dict(os.environ, FIXED):
            for _ in range(2):
                root = _site({"a/index.html": _page()})
                self.addCleanup(shutil.rmtree, root, True)
                index = _index(root)
                written.append((root / "search-index.json").read_bytes())
        self.assertEqual(written[0], written[1])
        self.assertEqual("2025-12-13T00:00:00Z", index["generated"])

    def test_the_wiring_json_is_byte_identical(self) -> None:
        with mock.patch.dict(os.environ, FIXED):
            first, second = BW.view(), BW.view()
            built = BW.build().data["source"]["built"]
        self.assertEqual(first, second)
        self.assertEqual("2025-12-13", built)


if __name__ == "__main__":
    unittest.main()
