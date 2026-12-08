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

    def test_video_poster_gets_its_own_webp(self):
        _noisy_jpeg(self.root / "p.jpg")
        page = self.page('<video controls poster="p.jpg"><source src="v.mp4"></video>')
        pgp._webp_companions(self.root)
        self.assertIn('poster="p.webp"', page.read_text())

    def test_video_poster_stays_when_no_webp_was_made(self):
        Image.new("RGB", (40, 40)).save(self.root / "s.jpg")  # why: under the size floor, no WebP
        page = self.page('<video poster="s.jpg"></video>')
        pgp._webp_companions(self.root)
        self.assertIn('poster="s.jpg"', page.read_text())

    def test_two_pages_ask_for_different_widths_of_one_picture(self):
        _noisy_jpeg(self.root / "w.jpg", size=(1200, 800))
        (self.root / "a").mkdir()
        (self.root / "a" / "index.html").write_text(
            '<img src="../w.jpg" data-webp-widths="300" data-sizes="300px" alt="">', encoding="utf-8"
        )
        self.page('<img src="w.jpg" data-webp-widths="500" data-sizes="500px" alt="">')
        pgp._webp_companions(self.root)
        self.assertTrue((self.root / "w-300.webp").is_file())
        self.assertTrue((self.root / "w-500.webp").is_file())

    def test_crew_data_names_the_webp_of_a_map_picture(self):
        import json

        (self.root / "data").mkdir()
        _noisy_jpeg(self.root / "m.jpg")
        (self.root / "data" / "crew.json").write_text(
            json.dumps({"maps": [{"img": "m.jpg"}, {"img": "gone.png"}]}), encoding="utf-8"
        )
        self.page('<img src="m.jpg" alt="">')
        pgp._webp_companions(self.root)
        maps = json.loads((self.root / "data" / "crew.json").read_text())["maps"]
        self.assertEqual(maps[0]["img_webp"], "m.webp")
        self.assertNotIn("img_webp", maps[1])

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

    def test_listed_widths_become_a_srcset_of_smaller_copies(self):
        _noisy_jpeg(self.root / "e.jpg", size=(1000, 500))
        tag = '<img width="1000" height="500" data-webp-widths="360, 640, 1000" data-sizes="50vw" src="e.jpg" alt="">'
        page = self.page(tag + tag)
        pgp._webp_companions(self.root)
        text = page.read_text()
        want = '<source type="image/webp" srcset="e-360.webp 360w, e-640.webp 640w, e.webp 1000w" sizes="50vw">'
        self.assertEqual(text.count(want), 2)
        self.assertNotIn("data-webp-widths", text)
        self.assertNotIn("data-sizes", text)
        with Image.open(self.root / "e-640.webp") as w:
            self.assertEqual(w.size, (640, 320))
        self.assertFalse((self.root / "e-1000.webp").exists())

    def test_listed_widths_all_near_full_size_fall_back_to_the_plain_step(self):
        _noisy_jpeg(self.root / "f.jpg", size=(500, 400))
        page = self.page('<img data-webp-widths="480,640" data-sizes="50vw" src="f.jpg" alt="">')
        pgp._webp_companions(self.root)
        text = page.read_text()
        self.assertIn('<picture><source srcset="f.webp" type="image/webp"><img src="f.jpg"', text)
        self.assertNotIn("data-", text)


if __name__ == "__main__":
    unittest.main()
