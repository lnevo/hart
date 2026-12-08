from __future__ import annotations

import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/promo")
import promo_frames as PF  # noqa: E402

AVENIR = Path("/System/Library/Fonts/Avenir Next Condensed.ttc")


class PromoFramesTest(unittest.TestCase):
    def test_format_stage_centre_and_segment_frames(self) -> None:
        land = PF.FORMATS["landscape"]
        self.assertTrue(land.land)
        self.assertEqual(land.centre(), (1290, 540))
        self.assertEqual(PF.Segment(lambda n: iter(()), 1.5).n, round(1.5 * PF.FPS))

    @unittest.skipUnless(AVENIR.exists(), "no caption font on this machine")
    def test_wrap_keeps_each_line_in_the_width(self) -> None:
        font = PF.Fonts(None).get(40)
        draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        lines = PF.wrap(draw, "one two three four five six seven", font, 120)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(draw.textlength(line, font=font) <= 120 for line in lines if " " in line))

    def test_backdrop_without_a_photo_is_the_brand_colour(self) -> None:
        fmt = PF.FORMATS["vertical"]
        im = PF.backdrop(fmt, None)
        self.assertEqual(im.size, (fmt.w, fmt.h))
        self.assertEqual(im.getpixel((0, 0)), PF.BRAND)


if __name__ == "__main__":
    unittest.main()
