"""No hard-coded build time on the admin pages: wiki/projects/gm-pages.md, lane L5."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import check_admin_timings as guard  # noqa: E402


class AdminTimings(unittest.TestCase):
    def test_the_pages_hold_no_literal_build_time(self) -> None:
        self.assertEqual(guard.scan(), [])

    def test_a_pasted_build_row_is_caught(self) -> None:
        self.assertTrue(guard.problems("x.html", '  ["build-ready", "MAKE READY", 189],'))

    def test_a_timing_in_build_text_is_caught(self) -> None:
        self.assertTrue(guard.problems("x.html", "<b>make ready takes 3.2 min</b>"))
        self.assertTrue(guard.problems("x.html", 'sub: "Unit suite 1167 s"'))

    def test_a_label_and_figure_on_two_lines_are_caught(self) -> None:
        self.assertTrue(guard.problems("x.html", "<dt>Make ready</dt>\n<dd>3.2 min</dd>"))

    def test_other_numbers_pass(self) -> None:
        self.assertEqual(guard.problems("x.html", "const DEFAULT_STALE_MS = 15 * 60 * 1000;"), [])
        self.assertEqual(guard.problems("x.html", "Wall clock · median"), [])


if __name__ == "__main__":
    unittest.main()
