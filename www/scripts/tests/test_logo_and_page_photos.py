"""Logos get a WebP companion and a size in the built data; page photos are sized to their largest display at 2x."""
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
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


if __name__ == "__main__":
    unittest.main()
