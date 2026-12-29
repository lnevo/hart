"""prepare_site.py: the photo group is reused from the last full run when its inputs are unchanged.

A skipped build must give the same files and bytes as a full one, read no original, and fall back to a full run
(saying so in one line) whenever the stamp is missing, unreadable, or no longer fits.
"""

import contextlib
import functools
import io
import json
import os
import random
import shutil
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


@functools.cache
def _large_photo(seed: int) -> bytes:
    """Blurred coloured dots: wider than a 640 px thumb, over 20 KB as a JPEG and more than 15% smaller as WebP."""
    from PIL import ImageDraw, ImageFilter

    rng = random.Random(seed)
    im = Image.new("RGB", (720, 240), (90, 120, 160))
    draw = ImageDraw.Draw(im)
    for _ in range(530):
        x, y, r = rng.randint(0, 720), rng.randint(0, 240), rng.randint(4, 40)
        draw.ellipse((x, y, x + r, y + r), fill=tuple(rng.randint(0, 255) for _ in range(3)))
    buf = io.BytesIO()
    im.filter(ImageFilter.GaussianBlur(1.2)).save(buf, format="PNG")
    return buf.getvalue()


@unittest.skipIf(Image is None, "Pillow is needed to build photos")
class PhotoSkip(base.FullBuild):
    """The FullBuild fixture, plus a page showing a large photo so the late stage (card thumbs, WebP) has work."""

    def setUp(self):
        super().setUp()
        (self.repo / "media/p1.png").write_bytes(_large_photo(1))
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
        self.assertIn("assets/gallery/night/p1.webp", full, "the fixture must exercise the WebP stage")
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
            "source photo": lambda: (self.repo / "media/p1.png").write_bytes(_large_photo(2)),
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
        base._png(self.portal / "assets/media/shot.png", size=(300, 200))
        cards = Path(self._tmp.name) / "share-cards.json"
        cards.write_text("{}", encoding="utf-8")

        def change(root, rel, old, new):
            text = (root / rel).read_text(encoding="utf-8")
            self.assertIn(old, text)
            (root / rel).write_text(text.replace(old, new), encoding="utf-8")

        # Each edit changes the source (root = www/) or the tree the late stage saw, in the same way.
        edits = {
            "page with a picture": lambda root: change(root, "docs/photo.html", 'alt="p1"', 'alt="c"'),
            "page with a video": lambda root: change(root, "docs/clip.html", "Clip</h1>", "2</h1>"),
            "card grid": lambda root: change(root, "docs/grid.html", 'href="photo.html"', 'href="page.html"'),
            "new page with a picture": lambda root: base._write(
                root, "docs/new.html", base._page("Page — HART", f'<h1>N</h1><img src="{img}" alt="n">')
            ),
            "picture in the tree": lambda root: base._png(
                root / "assets/media/shot.png", colour=(9, 9, 9), size=(310, 200)
            ),
            "crew data": lambda root: change(root, "data/crew.json", '"name": "a"', '"name": "b"'),
            "share cards": lambda root: cards.write_text('{"x": 1}', encoding="utf-8"),
        }
        seen, late, real = Path(self._tmp.name) / "seen", [], photos._late_stamp

        def keep(dest, early_stamp, early_files):
            if not late:
                shutil.copytree(dest, seen)
                late.extend((early_stamp, early_files))
            return real(dest, early_stamp, early_files)

        def saved():
            return json.loads((self.store() / "late/stamp.json").read_text(encoding="utf-8"))["stamp"]

        with mock.patch.object(build.share_cards, "CARDS", cards):
            with mock.patch.object(photos, "_late_stamp", keep):
                self.build()
            self.assertEqual(saved(), real(seen, *late), "the build must save the stamp compared below")
            early = photos._early_stamp(self.portal)
            stamp = real(seen, *late)
            for name, edit in edits.items():
                with self.subTest(name):
                    edit(self.portal)
                    edit(seen)
                    self.assertEqual(photos._early_stamp(self.portal), early, "the photo stages must be reused")
                    before, stamp = stamp, real(seen, *late)
                    self.assertNotEqual(stamp, before, "card thumbs and WebP must run again")
            # One build over the edited sources: the wiring from a changed stamp to a rerun of that stage alone.
            with mock.patch.object(photos, "_render_jpeg", side_effect=AssertionError("rendered")):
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
