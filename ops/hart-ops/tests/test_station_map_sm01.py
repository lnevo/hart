"""Behaviour tests for publications/rebuild_station_map.py (SM-01), station_compass.py and pub_fonts.py.

The Mac system fonts are not on every test host, so the drawing tests load the PIL default
font in their place. Pixel-exact output is checked by rebuilding the PNGs and comparing hashes.
"""

import json
import sys
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

PUB = REPO_ROOT / "ops/hart-ops/publications"
use("ops/hart-ops/publications")

from PIL import ImageFont  # noqa: E402

import pub_fonts  # noqa: E402
import rebuild_station_map as rsm  # noqa: E402
import station_compass  # noqa: E402


def default_font(path, size):
    return ImageFont.load_default()


class Fonts(unittest.TestCase):
    def test_missing_font_raises_a_named_error(self):
        with self.assertRaises(pub_fonts.FontMissing) as ctx:
            pub_fonts.font("/nonexistent/none.ttf", 12)
        self.assertIn("/nonexistent/none.ttf", str(ctx.exception))
        self.assertIsInstance(ctx.exception.__cause__, OSError)


class Compass(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(station_compass, "font", default_font)
        patcher.start()
        self.addCleanup(patcher.stop)

    def gold_side(self, north):
        """Which side of centre the gold needle tip lies on."""
        size = 200
        img = station_compass.compass_rose(size, north).convert("RGB")
        c = size // 2
        probes = {"right": (c + 40, c), "up": (c, c - 40), "down": (c, c + 40), "left": (c - 40, c)}
        gold = (station_compass.COMPASS_GOLD_L, station_compass.COMPASS_GOLD_D)
        return [side for side, xy in probes.items() if img.getpixel(xy) in gold]

    def test_gold_needle_points_down_on_a_south_up_map(self):
        self.assertEqual(self.gold_side("down"), ["down"])

    def test_unknown_north_is_refused(self):
        with self.assertRaises(ValueError) as ctx:
            station_compass.compass_rose(100, "left")
        self.assertIn("'left'", str(ctx.exception))


class MapText(unittest.TestCase):
    def write(self, data):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "sm01.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def good(self):
        return json.loads(rsm.DATA.read_text(encoding="utf-8"))

    def test_missing_top_level_key(self):
        data = self.good()
        del data["labels"]
        with self.assertRaisesRegex(rsm.StationMapDataError, "missing 'labels'"):
            rsm.load_map_text(self.write(data))

    def test_missing_spine_station(self):
        data = self.good()
        del data["spine_y"]["barn"]
        with self.assertRaisesRegex(rsm.StationMapDataError, "spine_y is missing barn"):
            rsm.load_map_text(self.write(data))

    def test_empty_industries(self):
        data = self.good()
        data["industries"] = []
        with self.assertRaisesRegex(rsm.StationMapDataError, "industries is empty"):
            rsm.load_map_text(self.write(data))


class CompassFontLoader(unittest.TestCase):
    def test_paste_compass_uses_the_given_loader(self):
        from PIL import Image

        calls = []

        def loader(path, size):
            calls.append(path)
            return ImageFont.load_default()

        with mock.patch.object(station_compass, "font", side_effect=AssertionError("strict loader used")):
            station_compass.paste_compass(
                Image.new("RGB", (300, 300)), station_compass.RosePlace(150, 150, 200), load_font=loader
            )
        self.assertEqual(calls, [pub_fonts.ARIAL_BOLD])

    def test_local_maps_hand_their_fallback_loader_to_the_compass(self):
        from PIL import Image

        import rebuild_local_station_maps as rlsm

        with (
            mock.patch.object(rlsm, "_font", default_font),
            mock.patch.object(station_compass, "font", side_effect=AssertionError("strict loader used")),
        ):
            rlsm._hooks().paste_compass(Image.new("RGB", (300, 300)), cx=150, cy=150, size=200, north="up")
