"""build_wiring_json.py: a cell holding a network detail is dropped before it reaches the public JSON."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_wiring_json as BW  # noqa: E402


class Scrub(unittest.TestCase):
    def test_a_network_detail_is_dropped(self):
        self.assertEqual(BW.clean("node at 10.1.2.3"), "")
        self.assertEqual(BW.clean("Switch 7 N"), "Switch 7 N")


if __name__ == "__main__":
    unittest.main()
