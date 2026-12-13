"""film_le.py smoke test: a wide screenshot is fitted and centred over the caption band, on a made-up screenshot."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/ctc_history")
import film_common  # noqa: E402
import film_le  # noqa: E402

RED = (200, 0, 0)


class Shot(unittest.TestCase):
    """A made-up screenshot in a temporary folder, and the built-in font."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.font = film_common.load_font(22, files=())

    def shot(self, size: tuple[int, int], colour: tuple[int, int, int] = RED) -> Path:
        path = self.dir / "shot.png"
        Image.new("RGB", size, colour).save(path)
        return path

    def assertCaptionInBand(self, canvas: Image.Image, top: int) -> None:
        """The band from `top` down holds text centred across the canvas, its strongest pixels in CAPTION_INK
        (the font smooths its edges, so only the strongest match exactly or nearly)."""
        band = canvas.crop((0, top, canvas.width, canvas.height))
        ground = band.getpixel((0, band.height - 1))
        ink = [
            (x, band.getpixel((x, y)))
            for y in range(band.height)
            for x in range(band.width)
            if band.getpixel((x, y)) != ground
        ]
        self.assertTrue(ink, "no caption in the band")
        xs = [x for x, _c in ink]
        self.assertLessEqual(abs(min(xs) + max(xs) - canvas.width), 4, "the caption is not centred")
        strongest = max((c for _x, c in ink), key=sum)
        for got, want in zip(strongest, film_common.CAPTION_INK):
            self.assertLessEqual(abs(got - want), 8, strongest)


class LayoutEditor(Shot):
    def test_a_wide_shot_is_fitted_and_centred_over_the_caption_band(self) -> None:
        canvas = film_le.compose(self.shot((100, 50)), "20 May: first panel", self.font)
        self.assertEqual(canvas.size, film_le.CANVAS)
        # inner box 1256 x 656: the shot scales by 12.56 to 1256 x 628, at x 12 and y 8 + 14
        self.assertEqual(canvas.getpixel((12, 22)), RED)
        self.assertEqual(canvas.getpixel((1267, 649)), RED)
        self.assertEqual(canvas.getpixel((11, 22)), film_le.BG)
        self.assertEqual(canvas.getpixel((640, 21)), film_le.BG)
        top = film_le.CANVAS[1] - film_le.CAPTION_H
        self.assertEqual(canvas.getpixel((0, top)), film_le.CAPTION_BG)
        self.assertCaptionInBand(canvas, top)


if __name__ == "__main__":
    unittest.main()
