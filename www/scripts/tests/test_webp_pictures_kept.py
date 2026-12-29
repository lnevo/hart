# why: JOB 32 step 5: what a picture file yields (its width, its WebP, its WebP at a width) is kept by the file's bytes,
# why: and a build from kept products is the same tree as a build that decodes every picture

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
except ImportError:
    Image = None

import portal_photos as photos  # noqa: E402
import portal_webp  # noqa: E402
import prepare_site as pgp  # noqa: E402


def noisy(path: Path, size: tuple[int, int], seed: int) -> None:
    Image.frombytes("RGB", size, bytes((i * seed) % 251 for i in range(size[0] * size[1] * 3))).save(
        path, "JPEG", quality=95
    )


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@unittest.skipIf(Image is None, "Pillow not installed")
class PicturesKept(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        patch = mock.patch.dict(os.environ, {photos.JPEG_CACHE_ENV: str(self.tmp / "cache")})
        patch.start()
        self.addCleanup(patch.stop)
        photos._jpeg_cache_at.cache_clear()
        self.addCleanup(photos._jpeg_cache_at.cache_clear)
        self.src = self.tmp / "src"
        (self.src / "a").mkdir(parents=True)
        noisy(self.src / "w.jpg", (600, 400), 3)
        noisy(self.src / "p.jpg", (400, 300), 5)
        noisy(self.src / "author.jpg", (400, 300), 7)
        (self.src / "author.webp").write_bytes(b"the author's own")
        Image.frombytes("RGBA", (100, 70), os.urandom(100 * 70 * 4)).save(self.src / "t.png")
        (self.src / "index.html").write_text(
            '<img src="w.jpg" alt=""><img src="p.jpg" alt=""><img src="t.png" alt=""><img src="author.jpg" alt="">'
            '<video poster="p.jpg"></video>',
            encoding="utf-8",
        )
        (self.src / "a" / "index.html").write_text(
            '<img src="../w.jpg" data-webp-widths="300,500" data-sizes="50vw" alt="">'
            '<img src="../author.jpg" data-webp-widths="300" alt="">',
            encoding="utf-8",
        )

    def build(self) -> dict[str, bytes]:
        out = self.tmp / f"out{len(list(self.tmp.glob('out*')))}"
        out.mkdir()
        for p in self.src.rglob("*"):
            if p.is_file():
                (out / p.relative_to(self.src)).parent.mkdir(parents=True, exist_ok=True)
                (out / p.relative_to(self.src)).write_bytes(p.read_bytes())
        pgp._webp_companions(out)
        return tree(out)

    def decodes(self, build):
        with mock.patch.object(Image, "open", wraps=Image.open) as opened:
            return build(), opened.call_count

    def test_a_second_build_decodes_no_picture_and_makes_the_same_tree(self):
        first, opened = self.decodes(self.build)
        self.assertGreater(opened, 0)
        second, opened = self.decodes(self.build)
        self.assertEqual(0, opened)
        self.assertEqual(first, second)

    def test_the_kept_products_make_the_tree_a_build_with_no_cache_makes(self):
        kept = self.build()
        self.build()  # why: the second build is the one made from kept products
        again = self.build()
        photos._jpeg_cache_at.cache_clear()
        with mock.patch.dict(os.environ, {photos.JPEG_CACHE_ENV: " "}):
            photos._jpeg_cache_at.cache_clear()
            plain = self.build()
        self.assertEqual(plain, kept)
        self.assertEqual(plain, again)
        self.assertEqual(b"the author's own", kept["author.webp"])  # why: an author's WebP is still left alone

    def test_a_picture_whose_bytes_change_is_decoded_again_and_its_webp_changes(self):
        first = self.build()
        noisy(self.src / "p.jpg", (400, 300), 11)
        second, opened = self.decodes(self.build)
        self.assertGreater(opened, 0)
        self.assertNotEqual(first["p.webp"], second["p.webp"])
        self.assertEqual(first["w.webp"], second["w.webp"])

    def test_an_edit_to_the_module_drops_every_kept_product(self):
        self.build()
        portal_webp._code_key.cache_clear()
        self.addCleanup(portal_webp._code_key.cache_clear)
        with mock.patch.object(portal_webp, "_code_key", return_value="another"):
            _, opened = self.decodes(self.build)
        self.assertGreater(opened, 0)


if __name__ == "__main__":
    unittest.main()
