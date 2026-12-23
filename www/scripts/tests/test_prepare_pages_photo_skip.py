"""prepare_site.py: the photo group is reused from the last full run when its inputs are unchanged.

A skipped build must give the same files and bytes as a full one, read no original, and fall back to a full run
(saying so in one line) whenever the stamp is missing, unreadable, or no longer fits.
"""

import contextlib
import io
import json
import os
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts/tests")
import test_prepare_pages_stages as base  # noqa: E402

build = base.build
photos = base.photos
Image = base.Image
real_open = Image.open if Image else None


def _large_photo(seed: int):
    """Blurred coloured dots: over 200 KB as a JPEG and more than 15% smaller as WebP, so the WebP stage has work."""
    from PIL import ImageDraw, ImageFilter

    rng = random.Random(seed)
    im = Image.new("RGB", (1400, 1400), (90, 120, 160))
    draw = ImageDraw.Draw(im)
    for _ in range(6000):
        x, y, r = rng.randint(0, 1400), rng.randint(0, 1400), rng.randint(4, 40)
        draw.ellipse((x, y, x + r, y + r), fill=tuple(rng.randint(0, 255) for _ in range(3)))
    return im.filter(ImageFilter.GaussianBlur(1.2))


_PHOTO_PNG: dict[int, bytes] = {}


def _write_large_photo(seed: int, path: Path) -> None:
    # why: drawing and saving the photo takes 0.2 s and every test wrote the same bytes; it is made once per seed
    if seed not in _PHOTO_PNG:
        buf = io.BytesIO()
        _large_photo(seed).save(buf, format="PNG")
        _PHOTO_PNG[seed] = buf.getvalue()
    path.write_bytes(_PHOTO_PNG[seed])


@unittest.skipIf(Image is None, "Pillow is needed to build photos")
class PhotoSkip(base.FullBuild):
    """The FullBuild fixture, plus a page showing a large photo so the late stage (card thumbs, WebP) has work."""

    def setUp(self):
        super().setUp()
        _write_large_photo(1, self.repo / "media/p1.png")
        self.track(
            "docs/photo.html",
            base._page(
                "Photo — HART",
                '<h1>Photo</h1><p>A large photo on a page, shown in the page body for the build.</p><img src="../assets/gallery/night/p1.jpg" alt="p1">',
            ),
        )

    def build(self, *args):
        err, out = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["prepare", str(self.out), *args]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = build.main()
        self.assertEqual(code, 0, err.getvalue())
        return out.getvalue()

    def snapshot(self):
        return {p.relative_to(self.out).as_posix(): p.read_bytes() for p in self.out.rglob("*") if p.is_file()}

    def store(self):
        return Path(self._tmp.name) / "cache" / build.PHOTO_STORE

    def no_original_read(self, fp, *args, **kwargs):
        """Image.open that refuses the originals in media/ (the search stage may still open its small grid thumbs)."""
        if "media" in Path(str(fp)).parts:
            raise AssertionError(f"original read: {fp}")
        return real_open(fp, *args, **kwargs)

    def test_a_matching_stamp_reuses_the_photos_and_reads_no_original(self):
        self.assertIn("photo stages: full run (no saved run)", self.build())
        with (
            mock.patch.object(photos, "_web_jpeg", side_effect=AssertionError("resized")),
            mock.patch.object(photos, "_render_jpeg", side_effect=AssertionError("rendered")),
            mock.patch.object(Image, "open", side_effect=self.no_original_read),
            mock.patch.object(photos, "_webp_companions", side_effect=AssertionError("webp")),
        ):
            out = self.build()
        self.assertIn("photo stages: reused the saved run", out)
        self.assertIn("WebP companions:", out)

    def differ(self, a, b):
        # assets/search/*.jpg carries the grid thumb's mtime in a JPEG comment, and search-index.json its build
        # time to the second, so two full builds differ there too: compare the index without "generated".
        def index(snap):
            data = json.loads(snap["search-index.json"])
            data.pop("generated", None)
            return data

        self.assertEqual(sorted(a), sorted(b))
        self.assertEqual(index(a), index(b))
        skip = ("assets/search/", "search-index.json")
        return [n for n in b if a[n] != b[n] and not n.startswith(skip)]

    def test_a_skipped_build_in_another_folder_matches_a_full_build_in_files_and_bytes(self):
        self.build()
        full = self.snapshot()
        self.assertTrue(any(name.endswith(".webp") for name in full), "the fixture must exercise the WebP stage")
        self.out = Path(self._tmp.name) / "elsewhere"
        self.assertIn("photo stages: reused", self.build())
        self.assertEqual([], self.differ(self.snapshot(), full))

    def edit_page(self, rel, body):
        self.track(rel, base._page("Page — HART", body))

    def test_an_edit_to_a_page_with_no_picture_reuses_the_late_stage_and_gives_a_full_builds_files(self):
        self.build()
        self.edit_page("docs/plain.html", "<h1>Plain</h1><p>No picture, no video, no card grid here.</p>")
        with mock.patch.object(photos, "_webp_companions", side_effect=AssertionError("webp")):
            self.assertIn("photo stages: reused", self.build())
        self.edit_page("docs/plain.html", "<h1>Plain again</h1><p>Another edit of the same page.</p>")
        self.assertNotIn("card thumbs and WebP: full run", self.build())
        narrow = self.snapshot()
        self.build("--full")
        self.assertEqual([], self.differ(narrow, self.snapshot()))

    def edit_gallery(self, change):
        path = self.portal / "data/gallery.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data["items"])
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_a_change_to_any_input_of_the_photo_stages_misses(self):
        # The key hashes whole files, so a helper the group calls (portal_common._source, _archive_px) counts too.
        self.assertEqual(
            {p.name for p in photos.PHOTO_CODE_FILES},
            {"portal_photos.py", "portal_common.py", "share_cards.py", "portal_thumb_webp.py", "portal_webp.py"},
        )
        copies = []
        for path in photos.PHOTO_CODE_FILES:
            copy = Path(self._tmp.name) / f"code-{path.name}"
            copy.write_bytes(path.read_bytes())
            copies.append(copy)
        self.track("assets/media/local.png", "x")
        local = base._png(self.portal / "assets/media/local.png")
        self.edit_gallery(lambda items: items.append({"id": "loc", "album": "night", "src": "assets/media/local.png"}))

        def edit_code():
            copies[1].write_text(copies[1].read_text(encoding="utf-8") + "\n# an edited helper\n", encoding="utf-8")
            photos._photo_code_key.cache_clear()

        edits = {
            "data file": lambda: self.edit_gallery(lambda items: items[0].update(title="renamed")),
            "source photo": lambda: _write_large_photo(2, self.repo / "media/p1.png"),
            "site-local image": lambda: base._png(local, colour=(1, 2, 3), size=(310, 200)),
            "photo code": edit_code,
        }
        self.addCleanup(photos._photo_code_key.cache_clear)
        with mock.patch.object(photos, "PHOTO_CODE_FILES", tuple(copies)):
            photos._photo_code_key.cache_clear()
            self.build()
            self.assertIn("photo stages: reused", self.build())
            for name, edit in edits.items():
                with self.subTest(name):
                    edit()
                    self.assertIn("photo stages: full run (inputs changed)", self.build())
            self.assertIn("photo stages: reused", self.build())

    def test_a_change_to_any_input_of_the_late_stage_reruns_only_that_stage(self):
        img = "../assets/gallery/night/p1.jpg"
        self.edit_page("docs/clip.html", f'<h1>Clip</h1><video poster="{img}"></video>')
        self.edit_page("docs/grid.html", '<h1>Grid</h1><div data-card-thumbs><a href="photo.html">Photo</a></div>')
        self.track("data/crew.json", json.dumps({"crew": [{"name": "a", "img": "assets/gallery/night/p1.jpg"}]}))
        self.track("assets/media/shot.png", "x")
        shot = base._png(self.portal / "assets/media/shot.png", size=(300, 200))
        cards = Path(self._tmp.name) / "share-cards.json"
        cards.write_text("{}", encoding="utf-8")
        crew = json.dumps({"crew": [{"name": "b", "img": "assets/gallery/night/p1.jpg"}]})
        edits = {
            "page with a picture": lambda: self.edit_page(
                "docs/photo.html", f'<h1>Photo</h1><img src="{img}" alt="b">'
            ),
            "page with a video": lambda: self.edit_page("docs/clip.html", f'<h1>2</h1><video poster="{img}"></video>'),
            "card grid": lambda: self.edit_page(
                "docs/grid.html", '<h1>Grid</h1><div data-card-thumbs><a href="page.html">Page</a></div>'
            ),
            "new page with a picture": lambda: self.edit_page("docs/new.html", f'<h1>N</h1><img src="{img}" alt="n">'),
            "picture in the tree": lambda: base._png(shot, colour=(9, 9, 9), size=(310, 200)),
            "crew data": lambda: (self.portal / "data/crew.json").write_text(crew, encoding="utf-8"),
            "share cards": lambda: cards.write_text('{"x": 1}', encoding="utf-8"),
        }
        with mock.patch.object(build.share_cards, "CARDS", cards):
            self.build()
            self.assertNotIn("card thumbs and WebP: full run", self.build())
            with mock.patch.object(photos, "_render_jpeg", side_effect=AssertionError("rendered")):
                for name, edit in edits.items():
                    with self.subTest(name):
                        edit()
                        out = self.build()
                        self.assertIn("photo stages: reused", out)
                        self.assertIn("card thumbs and WebP: full run (inputs changed)", out)
            self.assertNotIn("card thumbs and WebP: full run", self.build())
        self.assertIn("<picture>", (self.out / "docs/photo.html").read_text(encoding="utf-8"))

    def test_a_damaged_saved_run_is_not_reused(self):
        self.build()
        early = self.store() / "early"
        damage = {
            "no saved run": lambda: (early / "stamp.json").unlink(),
            "saved stamp unreadable": lambda: (early / "stamp.json").write_text("{not json", encoding="utf-8"),
            "saved files incomplete": lambda: next((early / "files").rglob("*.jpg")).unlink(),
        }
        for reason, harm in damage.items():
            with self.subTest(reason):
                harm()
                self.assertIn(f"photo stages: full run ({reason})", self.build())

    def test_without_pillow_the_build_runs_as_before_and_saves_nothing(self):
        build._photo_code_key.cache_clear()
        build._render_key.cache_clear()
        self.addCleanup(build._photo_code_key.cache_clear)
        self.addCleanup(build._render_key.cache_clear)
        with mock.patch.dict(sys.modules, {"PIL": None, "PIL.Image": None, "PIL.ImageOps": None}):
            out = self.build()
        self.assertIn("photo stages: full run (Pillow is missing)", out)
        self.assertFalse(self.store().exists())

    def test_full_ignores_the_stamp_and_prunes_the_resize_cache_which_reuse_leaves(self):
        with mock.patch.object(build, "_prune_jpeg_cache") as prune:
            self.build()
            self.assertEqual(prune.call_count, 1)
            self.assertIn("reused", self.build())
            self.assertEqual(prune.call_count, 1)
            with mock.patch.object(photos, "_web_jpeg", wraps=build._web_jpeg) as spy:
                self.assertIn("photo stages: full run (--full)", self.build("--full"))
            self.assertGreater(spy.call_count, 0)
            self.assertEqual(prune.call_count, 2)
        self.assertIn("reused", self.build())

    def test_no_photo_cache_means_a_full_run_every_time(self):
        with mock.patch.dict(os.environ, {build.JPEG_CACHE_ENV: ""}):
            build._jpeg_cache_at.cache_clear()
            self.build()
            self.assertIn("photo stages: full run (the photo cache is off)", self.build())


# The inherited FullBuild tests are not repeated here.
for _name in [n for n in dir(base.FullBuild) if n.startswith("test_")]:
    setattr(PhotoSkip, _name, None)


if __name__ == "__main__":
    unittest.main()
