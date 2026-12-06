"""Logos get a WebP companion and a size in the built data; page photos are sized to their largest display at 2x."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "www/scripts"
hartlib.root.use("www/scripts")
import portal_photos as photos  # noqa: E402
import resize_page_photos as resize  # noqa: E402

try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipIf(Image is None, "Pillow missing")
class LogoExtras(unittest.TestCase):
    def test_big_flat_logo_gets_webp_and_its_png_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets/logos").mkdir(parents=True)
            Image.new("RGBA", (960, 400), (200, 30, 30, 255)).save(root / "assets/logos/a.png")
            got = photos._logo_extras("assets/logos/a.png", root)
            self.assertEqual((got["logo_w"], got["logo_h"]), (960, 400))
            self.assertEqual(got["logo_webp"], "assets/logos/a.webp")
            with Image.open(root / got["logo_webp"]) as im:
                self.assertLessEqual(im.width, photos.LOGO_WEBP_BOX[0])

    def test_unreadable_png_has_no_extras(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets/logos").mkdir(parents=True)
            (root / "assets/logos/a.png").write_bytes(b"not an image")
            self.assertEqual(photos._logo_extras("assets/logos/a.png", root), {})
            self.assertFalse((root / "assets/logos/a.webp").exists())

    def test_non_png_has_no_extras(self):
        self.assertEqual(photos._logo_extras("assets/logos/a.svg", Path("/nowhere")), {})


class PageSizes(unittest.TestCase):
    def test_layout_docs_photo_fits_the_box_and_is_never_enlarged(self):
        self.assertEqual(resize.target("behind/layout-docs/photos/x.jpg", (1400, 1050)), (1088, 816))
        self.assertEqual(resize.target("behind/layout-docs/photos/x.jpg", (500, 400)), (500, 400))

    def test_clinic_photo_covers_its_box(self):
        w, h = resize.target("ai/clinic/lap-template.jpg", (768, 1024))
        self.assertGreaterEqual(w, round(460 * resize.CLINIC_SCALE))
        self.assertGreaterEqual(h, round(330 * resize.CLINIC_SCALE))
        self.assertLess(w, 768)


class WithoutPillow(unittest.TestCase):
    def test_sizes_and_the_skip_run_with_pillow_blocked(self):
        code = (
            "import sys; sys.modules['PIL'] = None; sys.path.insert(0, %r)\n"
            "import resize_page_photos as r\n"
            "assert r.target('behind/layout-docs/photos/x.jpg', (500, 400)) == (500, 400)\n"
            "assert r.main() == 0\n" % str(SCRIPTS)
        )
        done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_missing_media_skips_with_a_message(self):
        env = {**os.environ, "HART_MEDIA": "/nonexistent-media"}
        done = subprocess.run(
            [sys.executable, str(SCRIPTS / "resize_page_photos.py"), "--check"],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0)
        self.assertIn("skipped: no originals", done.stdout)


if __name__ == "__main__":
    unittest.main()
