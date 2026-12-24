"""The Website UX slices are read from the card's wiki section (ux_slices.py)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import ux_slices  # noqa: E402

WIKI = """# Cards

## Website UX

How to measure again:
- Run make ux-measure.
  - Slice 1, front pages (2 pages): /, /about/.
  - Slice 2, library (1 pages): /library/.
- Slice 2 also takes /docs/.

## Next card
"""


class UxSlices(unittest.TestCase):
    def test_slices_and_their_extra_pages_are_read_from_the_section(self) -> None:
        got = ux_slices.slices(ux_slices.measure_lines(WIKI, "Website UX"))
        self.assertEqual([s["n"] for s in got], [1, 2])
        self.assertEqual(got[0]["pages"], "/, /about/")
        self.assertEqual(got[1]["also"], ["/docs/"])

    def test_a_missing_section_is_an_error(self) -> None:
        with self.assertRaises(ux_slices.SliceError):
            ux_slices.measure_lines(WIKI, "No such card")

    def test_the_repo_page_lists_the_three_slices(self) -> None:
        self.assertEqual([s["n"] for s in ux_slices.load(None)], [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
