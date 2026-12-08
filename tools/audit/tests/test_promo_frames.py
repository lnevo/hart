from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None

hartlib.root.use("tools/promo")


@unittest.skipIf(Image is None, "Pillow is not installed")
class PromoFramesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import promo_frames

        cls.PF = promo_frames

    def test_format_stage_centre_and_segment_frames(self) -> None:
        land = self.PF.FORMATS["landscape"]
        self.assertTrue(land.land)
        self.assertEqual(land.centre(), (1290, 540))
        self.assertEqual(self.PF.Segment(lambda n: iter(()), 1.5).n, round(1.5 * self.PF.FPS))

    def test_wrap_keeps_each_line_in_the_width(self) -> None:
        font = self.PF.Fonts(None).get(40) if Path("/System/Library/Fonts/Avenir Next Condensed.ttc").exists() else None
        if font is None:
            self.skipTest("no caption font on this machine")
        draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        lines = self.PF.wrap(draw, "one two three four five six seven", font, 120)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(draw.textlength(line, font=font) <= 120 for line in lines if " " in line))

    def test_backdrop_without_a_photo_is_the_brand_colour(self) -> None:
        fmt = self.PF.FORMATS["vertical"]
        im = self.PF.backdrop(fmt, None)
        self.assertEqual(im.size, (fmt.w, fmt.h))
        self.assertEqual(im.getpixel((0, 0)), self.PF.BRAND)


if __name__ == "__main__":
    unittest.main()
