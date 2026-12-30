import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts/tests")
from prepare_pages_support import Image, _png, _Repo, _write, build, photos  # noqa: E402


@unittest.skipIf(Image is None, "Pillow is not installed")
class PhotoStages(_Repo):
    def test_logo_is_vendored_into_assets_and_the_original_path_is_rewritten(self):
        _write(self.repo, "external/logos/a.png", "logo-bytes")
        dest = Path(self._tmp.name) / "out"
        path = _write(
            dest,
            "data/industries.json",
            json.dumps(
                {
                    "industries": [
                        {"id": "i", "logo": "../external/logos/a.png"},
                        {"id": "j", "logo": "../external/logos/none.png"},
                    ]
                }
            ),
        )
        build._vendor_json_logos(path, dest)
        logos = [i["logo"] for i in json.loads(path.read_text())["industries"]]
        self.assertEqual(logos, ["assets/logos/a.png", ""])
        self.assertEqual((dest / "assets/logos/a.png").read_text(), "logo-bytes")

    def test_a_second_logo_of_the_same_name_from_another_folder_is_kept_apart(self):
        _write(self.repo, "external/one/a.png", "one")
        _write(self.repo, "external/two/a.png", "two")
        dest = Path(self._tmp.name) / "out"
        self.assertEqual(build._vendor_logo("../external/one/a.png", dest), "assets/logos/a.png")
        self.assertEqual(build._vendor_logo("../external/two/a.png", dest), "assets/logos/two-a.png")

    def gallery(self):
        _png(self.repo / "media/p1.png")
        dest = Path(self._tmp.name) / "out"
        path = _write(
            dest,
            "data/gallery.json",
            json.dumps(
                {
                    "albums": [{"id": "night", "label": "Night"}, {"id": "empty", "label": "Empty"}],
                    "items": [
                        {"id": "p1", "album": "night", "src": "../media/p1.png"},
                        {"id": "p2", "album": "night", "src": "../media/missing.png"},
                        {"id": "p3", "album": "empty", "src": "assets/not-there.jpg"},
                        {"id": "p4", "album": "night", "src": "https://example.invalid/p.jpg"},
                    ],
                }
            ),
        )
        return dest, path

    def run_gallery(self, dest, path):
        build._vendor_fleet_images(path, dest, subdir="gallery")
        build._filter_gallery(path, dest)
        build._gallery_thumbs(path, dest, "gallery")
        return json.loads(path.read_text())

    def test_vendor_filter_and_thumbs_keep_only_photos_that_exist(self):
        dest, path = self.gallery()
        data = self.run_gallery(dest, path)
        self.assertEqual([i["id"] for i in data["items"]], ["p1", "p4"])
        first = data["items"][0]
        self.assertEqual(first["src"], "assets/gallery/night/p1.jpg")
        self.assertEqual(first["thumb"], "assets/gallery/thumbs/night/p1.jpg")
        self.assertEqual((first["width"], first["height"]), (300, 200))
        self.assertEqual(data["albums"], [{"id": "night", "label": "Night", "count": 2}])
        self.assertTrue((dest / first["thumb"]).is_file())

    def test_a_second_build_copies_from_the_cache_and_resizes_nothing(self):
        dest, path = self.gallery()
        with mock.patch.object(photos, "_render_jpeg", wraps=build._render_jpeg) as spy:
            self.run_gallery(dest, path)
            first = spy.call_count
        self.assertEqual(first, 2)  # the 1600 px copy and the 640 px thumb
        dest2 = Path(self._tmp.name) / "out2"
        path2 = _write(
            dest2,
            "data/gallery.json",
            json.dumps({"items": [{"id": "p1", "album": "night", "src": "../media/p1.png"}]}),
        )
        with mock.patch.object(photos, "_render_jpeg", wraps=build._render_jpeg) as spy:
            self.run_gallery(dest2, path2)
            self.assertEqual(spy.call_count, 0)
        self.assertTrue((dest2 / "assets/gallery/night/p1.jpg").is_file())

    def test_a_changed_original_misses_the_cache(self):
        dest, path = self.gallery()
        self.run_gallery(dest, path)
        _png(self.repo / "media/p1.png", colour=(1, 2, 3))
        dest2 = Path(self._tmp.name) / "out2"
        path2 = _write(
            dest2,
            "data/gallery.json",
            json.dumps({"items": [{"id": "p1", "album": "night", "src": "../media/p1.png"}]}),
        )
        with mock.patch.object(photos, "_render_jpeg", wraps=build._render_jpeg) as spy:
            self.run_gallery(dest2, path2)
            self.assertEqual(spy.call_count, 2)

    def test_archive_drops_private_and_review_items_and_strips_local_fields(self):
        _png(self.repo / "media/h1.png")
        _png(self.repo / "media/h2.png")
        dest = Path(self._tmp.name) / "out"
        path = _write(
            dest,
            "data/archive.json",
            json.dumps(
                {
                    "items": [
                        {
                            "id": "h1",
                            "bucket": "curated",
                            "src": "../media/h1.png",
                            "pdf": "../media/h1.pdf",
                            "origin": "found at home",
                        },
                        {"id": "h2", "bucket": "curated", "public": False, "src": "../media/h2.png"},
                        {"id": "h3", "bucket": "review", "src": "../media/h2.png"},
                        {"id": "h4", "bucket": "curated", "src": "../media/none.png"},
                    ]
                }
            ),
        )
        build._vendor_archive_images(path, dest)
        items = json.loads(path.read_text())["items"]
        thumbs = {"thumb": "assets/archive/thumbs/h1.jpg", "thumb_webp": "assets/archive/thumbs/h1.webp"}
        first = {"id": "h1", "bucket": "curated", "src": "assets/archive/h1.jpg", "width": 300, "height": 200}
        self.assertEqual(items, [first | thumbs])
        self.assertTrue((dest / "assets/archive/h1.jpg").is_file())
        self.assertFalse((dest / "assets/archive/h2.jpg").exists())


# why: every photo step raises PillowMissing, naming the step, instead of returning quietly
class WithoutPillow(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dest = Path(self._tmp.name)
        patcher = mock.patch.dict(sys.modules, {"PIL": None, "PIL.Image": None, "PIL.ImageOps": None})
        patcher.start()
        self.addCleanup(patcher.stop)

    def assert_missing(self, step: str, call) -> None:
        with self.assertRaises(build.PillowMissing) as ctx:
            call()
        self.assertIsInstance(ctx.exception, build.PortalBuildError)
        self.assertIn(step, str(ctx.exception))
        self.assertIn("python3 -m pip install Pillow", str(ctx.exception))

    def test_each_step_names_itself(self):
        gallery = _write(self.dest, "data/gallery.json", json.dumps({"items": []}))
        self.assert_missing("resizing a.png", lambda: build._web_jpeg(self.dest / "a.png", self.dest / "a.jpg", 100))
        self.assert_missing("thumbnails for gallery.json", lambda: build._gallery_thumbs(gallery, self.dest, "gallery"))
        self.assert_missing("card thumbnails", lambda: build._card_thumbs(self.dest))
        self.assert_missing("WebP companions", lambda: build._webp_companions(self.dest))

    def test_archive_without_resizing_drops_mirror_items_and_gives_no_thumbs(self):
        _write(self.dest, "assets/archive/local.png")
        _write(self.dest, "media/m.png")
        path = _write(
            self.dest,
            "data/archive.json",
            json.dumps(
                {
                    "items": [
                        {"id": "m", "src": "../media/m.png"},
                        {"id": "l", "src": "assets/archive/local.png", "origin": "x"},
                    ]
                }
            ),
        )
        with mock.patch.object(photos, "_source", side_effect=lambda rel: self.dest / rel.removeprefix("../")):
            build._vendor_archive_images(path, self.dest, resize=False)
        self.assertEqual(json.loads(path.read_text())["items"], [{"id": "l", "src": "assets/archive/local.png"}])

    def test_the_photo_stages_warn_once_each_and_drop_mirror_photos(self):
        _write(
            self.dest, "data/gallery.json", json.dumps({"items": [{"id": "m", "album": "a", "src": "../media/m.png"}]})
        )
        err, out = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(photos, "_jpeg_cache", return_value=None),
            contextlib.redirect_stderr(err),
            contextlib.redirect_stdout(out),
        ):
            stamp, _, reused = build._photo_early(self.dest, full=False)
            build._photo_late(self.dest, stamp, set(), full=False)
        self.assertFalse(reused)
        self.assertEqual(err.getvalue().count("WARNING: Pillow is not installed"), 2)
        self.assertIn("photo stages: full run (Pillow is missing)", out.getvalue())
        self.assertEqual(json.loads((self.dest / "data/gallery.json").read_text())["items"], [])


# why: _build_pages (stage 1b) builds pages at deploy instead of committing them (ADR-036)
class BuiltPages(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (
            mock.patch.object(build, "PACKAGE", Path(folder.name)),
            mock.patch.object(build, "TRACKED_PAGES", []),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def run_stage(self, pages, existing=()):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in existing:
                _write(root, rel, "committed copy")
            err = io.StringIO()
            with (
                mock.patch.object(build, "BUILT_PAGES", pages),
                contextlib.redirect_stderr(err),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                ok = build._build_pages(root)
            written = {rel: (root / rel).read_text() for rel in pages if (root / rel).is_file()}
            return ok, err.getvalue(), written

    def test_the_real_views_are_built_into_the_tree(self):
        ok, err, written = self.run_stage(dict(build.BUILT_PAGES))
        self.assertTrue(ok, err)
        self.assertEqual(sorted(written), sorted(build.BUILT_PAGES))
        self.assertNotIn("library/pipeline-map.html", written)

    def test_a_failing_builder_stops_with_its_message(self):
        def broken():
            raise build.build_tables_browser.BrowserDataError("node 'x' has no links")

        ok, err, written = self.run_stage({"library/map.html": broken})
        self.assertFalse(ok)
        self.assertIn("Cannot build library/map.html", err)
        self.assertIn("node 'x' has no links", err)
        self.assertEqual(written, {})

    def test_an_empty_page_stops(self):
        for empty in ("", "  \n", None):
            with self.subTest(page=empty):
                ok, err, written = self.run_stage({"library/map.html": lambda: empty})
                self.assertFalse(ok)
                self.assertIn("its builder returned no page", err)
                self.assertEqual(written, {})

    def test_a_copied_page_stops_and_the_builder_is_not_run(self):
        builder = mock.Mock(return_value="<p>new</p>")
        ok, err, written = self.run_stage({"library/map.html": builder}, existing=("library/map.html",))
        self.assertFalse(ok)
        self.assertIn("git rm --cached www/library/map.html", err)
        builder.assert_not_called()
        self.assertEqual(written, {"library/map.html": "committed copy"})

    def test_a_write_that_fails_stops_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(Path(tmp), "library", "a file where the folder goes")
            err = io.StringIO()
            with (
                mock.patch.object(build, "BUILT_PAGES", {"library/map.html": lambda: "<p>page</p>"}),
                contextlib.redirect_stderr(err),
            ):
                self.assertFalse(build._build_pages(Path(tmp)))
        self.assertIn("cannot write", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


# why: _refresh_tables_page treats some failed refills as warnings and stops the build on others
class RefillFailures(unittest.TestCase):
    PAGES = (build.build_tables_browser.PAGE_REL, build.repo_guide_page.PAGE_REL, build.jmri_additions_page.PAGE_REL)

    def run_refresh(self, **failing):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in self.PAGES:
                _write(root, str(rel))
            targets = {
                "tables": (build.build_tables_browser, "write_page"),
                "guide": (build.repo_guide_page, "write"),
                "jmri": (build.jmri_additions_page, "write"),
            }
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.ExitStack() as stack:
                for name, (mod, fn) in targets.items():
                    stack.enter_context(mock.patch.object(mod, fn, side_effect=failing.get(name)))
                build._refresh_tables_page(root)
            return out.getvalue()

    def test_all_refills_succeeding_prints_nothing(self):
        self.assertEqual(self.run_refresh(), "")

    def test_repo_guide_failures_are_warnings(self):
        for exc in (build.repo_guide_page.PageError("stale"), subprocess.CalledProcessError(1, "git"), OSError("disk")):
            with self.subTest(exc=type(exc).__name__):
                self.assertIn("WARNING: repository guide not refilled", self.run_refresh(guide=exc))

    def test_jmri_additions_failures_are_warnings(self):
        for exc in (build.jmri_additions_page.PageError("stale"), OSError("disk"), ValueError("bad")):
            with self.subTest(exc=type(exc).__name__):
                self.assertIn("WARNING: JMRI additions page not refilled", self.run_refresh(jmri=exc))

    def test_a_tables_browser_failure_stops_the_build(self):
        with self.assertRaises(OSError):
            self.run_refresh(tables=OSError("no tables.xml"))

    def test_a_tables_page_that_disagrees_stops_the_build_with_its_message(self):
        with self.assertRaisesRegex(build.PortalBuildError, "^tables.xml: no <jmriversion>$") as raised:
            self.run_refresh(tables=build.build_tables_browser.BrowserDataError("tables.xml: no <jmriversion>"))
        self.assertIsInstance(raised.exception.__cause__, build.build_tables_browser.BrowserDataError)

    def test_other_errors_in_the_guide_or_additions_stop_the_build(self):
        with self.assertRaises(KeyError):
            self.run_refresh(guide=KeyError("x"))
        with self.assertRaises(KeyError):
            self.run_refresh(jmri=KeyError("x"))


if __name__ == "__main__":
    unittest.main()
