"""hartlib.layout.head_lamps: the lamps JMRI can show on a head."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import head_lamps as H  # noqa: E402


class Lamps(unittest.TestCase):
    def test_aspects_follow_the_basic_rule(self):
        self.assertEqual(H.aspects(False, False), ("Clear", "Approach"))
        self.assertEqual(H.aspects(True, False), ("Diverging Clear", "Diverging Approach"))
        self.assertEqual(H.aspects(False, True), (None, "Approach"))  # toward a bumper: never Clear
        self.assertEqual(H.aspects(None, False), (None, None))  # no clear case in the twin

    def test_diverging_comes_from_the_twins_clear_aspect_on_two_head_masts_only(self):
        self.assertIs(H.diverging(False, "Diverging Clear"), False)
        self.assertIs(H.diverging(True, "Diverging Clear"), True)
        self.assertIs(H.diverging(True, "Clear"), False)
        self.assertIsNone(H.diverging(True, None))

    def test_a_heads_lamps_come_from_its_place_in_the_appearance(self):
        self.assertEqual(H.lamps("two-searchlight", 0, ["Clear", "Diverging Approach"]), {"red", "green"})
        self.assertEqual(H.lamps("two-searchlight", 1, ["Clear", "Diverging Approach"]), {"red", "yellow"})
        self.assertEqual(H.lamps("one-low", 0, [None]), {"red"})


if __name__ == "__main__":
    unittest.main()
