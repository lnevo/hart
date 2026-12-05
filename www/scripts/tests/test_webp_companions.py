"""The build's WebP step: rotated photos stay upright, an author's WebP is never touched, and lazy or
responsive images keep their own markup."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")

try:
    from PIL import Image
except ImportError:  # the step raises PillowMissing without Pillow
    Image = None

import prepare_github_pages as pgp


def _noisy_jpeg(path: Path, size=(900, 600), orientation=None) -> None:
    im = Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3))
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    im.save(path, "JPEG", quality=95, exif=exif.tobytes())


@unittest.skipIf(Image is None, "Pillow not installed")
class WebpCompanions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def page(self, body: str) -> Path:
        p = self.root / "index.html"
        p.write_text(f"<html><body>{body}</body></html>", encoding="utf-8")
        return p

    def test_wraps_large_jpeg_and_applies_exif_rotation(self):
        _noisy_jpeg(self.root / "a.jpg", orientation=6)  # stored landscape, shown portrait
        page = self.page('<img src="a.jpg" alt="">')
        self.assertGreater(pgp._webp_companions(self.root), 0)
        self.assertIn('<picture><source srcset="a.webp" type="image/webp"><img src="a.jpg"', page.read_text())
        with Image.open(self.root / "a.webp") as w:
            self.assertEqual(w.size, (600, 900))

    def test_png_gets_a_lossless_webp_that_keeps_its_transparency(self):
        im = Image.new("RGBA", (400, 300), (30, 90, 160, 255))
        for x in range(0, 400, 7):
            for y in range(0, 300, 5):
                im.putpixel((x, y), (x % 256, y % 256, 200, 128 if x % 2 else 255))
        im.save(self.root / "d.png")
        page = self.page('<img src="d.png" alt="">')
        with mock.patch.dict(pgp._webp_companions.__globals__, {"_WEBP_MIN_BYTES": 100}):
            pgp._webp_companions(self.root)
        self.assertIn('<picture><source srcset="d.webp" type="image/webp"><img src="d.png"', page.read_text())
        with Image.open(self.root / "d.webp") as w:
            self.assertEqual(w.convert("RGBA").tobytes(), im.tobytes())

    def test_animated_and_16_bit_pngs_get_no_webp(self):
        frames = [Image.frombytes("RGB", (200, 200), os.urandom(120000)) for _ in range(2)]
        frames[0].save(self.root / "f.png", save_all=True, append_images=frames[1:])
        Image.frombytes("I;16", (200, 200), os.urandom(80000)).save(self.root / "g.png")
        page = self.page('<img src="f.png" alt=""><img src="g.png" alt="">')
        with mock.patch.dict(pgp._webp_companions.__globals__, {"_WEBP_MIN_BYTES": 100}):
            self.assertEqual(pgp._webp_companions(self.root), 0)
        self.assertNotIn("<picture>", page.read_text())
        self.assertFalse((self.root / "f.webp").exists() or (self.root / "g.webp").exists())

    def test_existing_webp_is_left_alone(self):
        _noisy_jpeg(self.root / "b.jpg")
        (self.root / "b.webp").write_bytes(b"author's file")
        page = self.page('<img src="b.jpg" alt="">')
        pgp._webp_companions(self.root)
        self.assertEqual((self.root / "b.webp").read_bytes(), b"author's file")
        self.assertNotIn("<picture>", page.read_text())

    def test_lazy_and_responsive_images_are_skipped(self):
        _noisy_jpeg(self.root / "c.jpg")
        body = (
            '<img data-src="c.jpg" src="placeholder.gif" alt="">'
            '<img src="c.jpg" srcset="c.jpg 900w" sizes="100vw" alt="">'
        )
        page = self.page(body)
        pgp._webp_companions(self.root)
        self.assertNotIn("<picture>", page.read_text())
        self.assertFalse((self.root / "c.webp").exists())


if __name__ == "__main__":
    unittest.main()
