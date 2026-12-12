"""Backdrop clean-up for loco photos: neutral gradient, loco kept, stray wedge dropped."""

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline")

import loco_backdrop  # noqa: E402


def synthetic() -> Image.Image:
    a = np.zeros((1050, 1400, 3))
    a[...] = (185, 178, 160)  # warm backdrop
    a[300:320, :, :] -= 25  # a crease
    a[100:200, 0:60, :] = 30  # dark corner wedge, not touching the loco
    a[500:700, 300:1100, :] = (60, 70, 120)  # the loco
    a[700:760, :, :] = (70, 55, 45)  # track
    return Image.fromarray(np.uint8(a))


class CleanTests(unittest.TestCase):
    def setUp(self):
        self.out = np.asarray(loco_backdrop.clean(synthetic(), (0, 0, 1400, 1050)), float)

    def test_backdrop_is_neutral_and_even(self):
        for y, x in ((20, 20), (250, 700), (310, 700), (950, 1300)):
            r, g, b = self.out[y, x]
            self.assertLess(max(r, g, b) - min(r, g, b), 3, (y, x))
        self.assertLess(abs(self.out[310, 700, 0] - self.out[250, 700, 0]), 8)  # crease gone

    def test_stray_wedge_is_dropped(self):
        self.assertGreater(self.out[150, 30].mean(), 150)

    def test_loco_and_track_are_kept(self):
        self.assertLess(self.out[600, 700, 0], 100)  # loco still dark blue
        self.assertLess(self.out[730, 700].mean(), 110)


class MaskTests(unittest.TestCase):
    def test_mask_returns_named_boolean_masks_of_the_small_size(self):
        small = np.asarray(synthetic().resize((1400 // 3, 1050 // 3)), float)
        bg = np.median(small[:20, 160:300].reshape(-1, 3), 0)
        mask = loco_backdrop.loco_mask(small, bg)
        self.assertIsInstance(mask, loco_backdrop.LocoMask)
        keep, backdrop = mask
        self.assertEqual(keep.shape, small.shape[:2])
        self.assertEqual(backdrop.dtype, bool)
        self.assertTrue(keep[600 // 3, 700 // 3])  # the loco
        self.assertFalse(keep[20 // 3, 700 // 3])  # the backdrop
        self.assertTrue(backdrop[20 // 3, 700 // 3])
        self.assertFalse(keep[150 // 3, 30 // 3])  # the corner wedge is not kept


class AutoBoxTests(unittest.TestCase):
    def test_auto_box_holds_the_loco_and_leaves_out_the_corner_wedge(self):
        x0, y0, x1, y1 = loco_backdrop.auto_box(synthetic())
        self.assertTrue(200 < x0 <= 300 and 1100 <= x1 < 1200, (x0, x1))
        self.assertTrue(400 < y0 <= 500 and 760 <= y1 < 850, (y0, y1))

    def test_auto_box_is_measured_on_the_1400_wide_copy(self):
        big = synthetic().resize((2800, 2100))
        self.assertEqual(
            [round(v / 10) for v in loco_backdrop.auto_box(big)],
            [round(v / 10) for v in loco_backdrop.auto_box(synthetic())],
        )

    def test_no_loco_gives_no_box(self):
        self.assertIsNone(loco_backdrop.auto_box(Image.new("RGB", (1400, 1050), (200, 198, 195))))


class LocoPictureTests(unittest.TestCase):
    def test_picture_is_cut_round_the_loco_and_a_stale_print_copy_is_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            png, final, printed = Path(tmp) / "loco.png", Path(tmp) / "final" / "loco.png", Path(tmp) / "print.png"
            synthetic().save(png)
            printed.write_bytes(b"stale")
            self.assertEqual(loco_backdrop.loco_picture(png, final, printed), "ok")
            w, h = Image.open(final).size
            self.assertFalse(printed.exists())
        self.assertTrue(800 < w < 1000 and 300 < h < 450, (w, h))

    def test_no_loco_gives_the_whole_photo_for_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            png, final = Path(tmp) / "blank.png", Path(tmp) / "final.png"
            Image.new("RGB", (1400, 1050), (200, 198, 195)).save(png)
            self.assertEqual(loco_backdrop.loco_picture(png, final, Path(tmp) / "none.png"), "review")
            self.assertEqual(Image.open(final).size, (1400, 1050))


if __name__ == "__main__":
    unittest.main()
