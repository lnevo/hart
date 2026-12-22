"""build_layout_le's le_gaps on made-up drawings: see the module text of build_layout_le.py."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_layout_le as B  # noqa: E402


class Drawer:
    def __init__(self, want):
        self.drawn = []
        self.want = want

    def draw(self, gaps):
        self.drawn.append(list(gaps))
        return {"gaps": list(gaps)}

    def wanted(self, P):
        return self.want(P["gaps"])


class Settle(unittest.TestCase):
    def test_gaps_that_hold_are_drawn_once(self) -> None:
        d = Drawer(lambda g: [133, 67])
        P = B.settle(d.draw, d.wanted, [133, 67], [96, 96])
        self.assertEqual(P, {"gaps": [133, 67]})
        self.assertEqual(d.drawn, [[133, 67]])

    def test_stale_gaps_stop_naming_the_gaps_that_hold(self) -> None:
        # why: the lower gap follows the upper one, as a band under a gap that moved
        d = Drawer(lambda g: [140, 67 if g[0] == 140 else 60])
        with self.assertRaisesRegex(B.BuildError, r"le_gaps is \[133, 67\]; the panel now settles at \[140, 67\]"):
            B.settle(d.draw, d.wanted, [133, 67], [96, 96])
        self.assertEqual(d.drawn, [[133, 67], [140, 60], [140, 67]])

    def test_no_le_gaps_stops_naming_them(self) -> None:
        d = Drawer(lambda g: [133, 67])
        with self.assertRaisesRegex(B.BuildError, r'le_gaps is not set; .*Set "le_gaps": \[133, 67\]'):
            B.settle(d.draw, d.wanted, None, [96, 96])
        self.assertEqual(d.drawn, [[96, 96], [133, 67]])

    def test_gaps_that_never_settle_stop(self) -> None:
        d = Drawer(lambda g: [g[0] + 1, 67])
        with self.assertRaisesRegex(B.BuildError, "do not settle in 6 drawings"):
            B.settle(d.draw, d.wanted, [133, 67], [96, 96])
        self.assertEqual(len(d.drawn), B.GAP_ROUNDS)


class PinnedGaps(unittest.TestCase):
    def test_read_from_the_page(self) -> None:
        self.assertEqual(B.pinned_gaps({"le_gaps": [133, 67]}, 3, 8), [133, 67])
        self.assertIsNone(B.pinned_gaps({}, 3, 8))

    def test_bad_values_stop(self) -> None:
        for bad in ([133], [133, 67.5], [133, -1], [133, True], "133, 67"):
            with self.subTest(bad=bad), self.assertRaisesRegex(B.BuildError, "must be 2 whole numbers of px"):
                B.pinned_gaps({"le_gaps": bad}, 3, 8)

    def test_le_title_clear_is_needed(self) -> None:
        with self.assertRaisesRegex(B.BuildError, "le_gaps is set and le_title_clear is not"):
            B.pinned_gaps({"le_gaps": [133, 67]}, 3, None)
        with self.assertRaisesRegex(B.BuildError, "no le_title_clear"):
            B.pinned_gaps({}, 3, None)

    def test_a_bad_le_title_clear_stops(self) -> None:
        for bad in ("8", -10, True, float("nan")):
            with self.subTest(bad=bad), self.assertRaisesRegex(B.BuildError, "le_title_clear must be a number"):
                B.pinned_gaps({"le_gaps": [133, 67]}, 3, bad)

    def test_the_live_page_pins_two_gaps(self) -> None:
        import json

        page = json.loads((hartlib.root.REPO_ROOT / "jmri/layouts/hart/data/schematic/preferences.json").read_text())
        self.assertEqual(len(B.pinned_gaps(page["main_upper"], 3, page["main_upper"]["le_title_clear"])), 2)


if __name__ == "__main__":
    unittest.main()
