"""evolution: the site film's page text follows the committed versions (no ffmpeg, no rendering)."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")

import evolution  # noqa: E402

PAGE = (
    '<video aria-label="Thirty-eight versions of the system schematic in order, from the first proof">'
    '<figcaption>The system schematic, <span data-film="count">38</span> committed versions from the first '
    'proof of staging on <span data-film="first">13 November</span> to the sheet of '
    '<span data-film="last">14 November 2026</span>.</figcaption>'
    '<img loading="lazy" width="1400" height="1080" src="../assets/x/schematic-poster.jpg" alt="a">'
)
SIZE = (1400, 1126)


def versions(n, first="2026-11-13 11:14", last="2026-11-21 09:00"):
    return [("h%d" % i, first if i == 0 else last if i == n - 1 else "2026-11-15 10:00", "s", "f") for i in range(n)]


class PageTest(unittest.TestCase):
    def test_caption_and_aria_follow_the_versions(self):
        values = evolution.page_values(versions(70))
        text = evolution.page_text(PAGE, values, SIZE)
        self.assertIn('aria-label="Seventy versions of the system schematic', text)
        self.assertIn('<span data-film="count">70</span>', text)
        self.assertIn('<span data-film="last">21 November 2026</span>', text)
        self.assertEqual(evolution.page_drift(text, values, SIZE), [])
        self.assertEqual(evolution.page_text(text, values, SIZE), text)


if __name__ == "__main__":
    unittest.main()
