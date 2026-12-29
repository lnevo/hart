import functools
import io
import json
import os
import random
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
import portal_photos as photos  # noqa: E402
import portal_thumb_webp as thumb_webp  # noqa: E402

try:
    from PIL import Image
except ImportError:
    Image = None


@functools.cache
def photo_like(size=(720, 240), seed=1) -> bytes:
    rnd = random.Random(seed)
    im = Image.new("RGB", size)
    px = im.load()
    for y in range(size[1]):
        for x in range(size[0]):
            n = rnd.randint(-6, 6)
            px[x, y] = (
                max(0, min(255, x * 255 // size[0] + n)),
                max(0, min(255, y * 255 // size[1] + n)),
                max(0, min(255, (x + y) * 127 // (size[0] + size[1]) + 60 + n)),
            )
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


@unittest.skipIf(Image is None, "Pillow is not installed")
class ThumbWebp(unittest.TestCase):
    def setUp(self):
        photos._jpeg_cache_at.cache_clear()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.cache = self.tmp / "cache"
        self.env = mock.patch.dict(os.environ, {photos.JPEG_CACHE_ENV: str(self.cache)})
        self.env.start()
        self.dest = self.tmp / "out"
        (self.dest / "assets/gallery/night").mkdir(parents=True)
        (self.dest / "assets/gallery/night/p1.jpg").write_bytes(photo_like())
        Image.new("RGB", (900, 600), (10, 20, 30)).save(self.dest / "assets/gallery/night/flat.jpg", quality=82)
        self.path = self.dest / "gallery.json"
        self.path.write_text(
            json.dumps(
                {
                    "items": [
                        {"id": "p1", "album": "night", "src": "assets/gallery/night/p1.jpg"},
                        {"id": "flat", "album": "night", "src": "assets/gallery/night/flat.jpg"},
                    ]
                }
            )
        )

    def tearDown(self):
        self.env.stop()
        photos._jpeg_cache_at.cache_clear()
        self._tmp.cleanup()

    def run_thumbs(self):
        photos._gallery_thumbs(self.path, self.dest, "gallery")
        return {i["id"]: i for i in json.loads(self.path.read_text())["items"]}

    def test_webp_is_written_beside_the_thumb_at_its_size_and_recorded(self):
        p1 = self.run_thumbs()["p1"]
        self.assertEqual(p1["thumb_webp"], "assets/gallery/thumbs/night/p1.webp")
        jpg, webp = self.dest / p1["thumb"], self.dest / p1["thumb_webp"]
        self.assertLessEqual(webp.stat().st_size, jpg.stat().st_size * 0.85)
        with Image.open(jpg) as a, Image.open(webp) as b:
            self.assertEqual(a.size, b.size)
            self.assertEqual(b.format, "WEBP")
        print(f"\nthumb saving: jpeg {jpg.stat().st_size} B, webp {webp.stat().st_size} B")

    def test_a_webp_that_does_not_pay_is_not_kept_or_recorded(self):
        with mock.patch.object(thumb_webp, "THUMB_WEBP_MIN_GAIN", 0.99):
            items = self.run_thumbs()
        self.assertNotIn("thumb_webp", items["p1"])
        self.assertFalse((self.dest / "assets/gallery/thumbs/night/p1.webp").exists())

    def test_a_second_build_reads_the_webp_from_the_cache(self):
        self.run_thumbs()
        (self.dest / "assets/gallery/thumbs/night/p1.webp").unlink()
        with mock.patch.object(thumb_webp, "_render") as spy:
            items = self.run_thumbs()
        spy.assert_not_called()
        self.assertTrue((self.dest / items["p1"]["thumb_webp"]).is_file())

    def test_a_stale_webp_is_dropped_when_the_thumb_no_longer_needs_one(self):
        self.run_thumbs()
        stale = self.dest / "assets/gallery/thumbs/night/p1.webp"
        with mock.patch.object(thumb_webp, "THUMB_WEBP_MIN_GAIN", 0.99):
            items = self.run_thumbs()
        self.assertNotIn("thumb_webp", items["p1"])
        self.assertFalse(stale.exists())


if __name__ == "__main__":
    unittest.main()
