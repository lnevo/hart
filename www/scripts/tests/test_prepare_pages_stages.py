"""prepare_site.py, stage by stage: the behaviour a split of the build could break.

STAGE MAP (functions of prepare_site.py; main() runs 1 to 14 in this order)

 1. Copy         _published_files, _copy_published. Reads: git ls-files of www/,
                 scripts/published-files.json and the files it names outside www/. Skip lists
                 SKIP_DIRS, SKIP_FILES, SKIP_GLOBS. Writes: the whole tree in DEST.
 1b. Built pages _build_pages. Writes each of BUILT_PAGES (the pipeline map, ADR-036) from its builder;
                 a failed, empty or already-copied page stops the build (exit 1).
 2. Fill pages   _refresh_tables_page. Reads tables.xml, the repo's file lists and
                 the JMRI additions (build_tables_browser, repo_guide_page, jmri_additions_page, each
                 with its own tests). Rewrites behind/ pages and data/ in DEST. A failed repo guide or JMRI
                 additions refill is a warning; a failed tables browser write stops the build.
 3. site.json     (inline in main). Sets public, empties engDesk, drops tools.
 4. Logos        _vendor_json_logos. Reads ../external/ logos through
                 _source (manifest first). Writes assets/logos/ and rewrites "logo" in
                 data/industries.json and data/*-lineage.json.
 5. Photos       _vendor_fleet_images, _filter_gallery, _gallery_thumbs,
                 _vendor_archive_images, over gallery.json, fleet-gallery.json
                 and archive.json. Reads ../media/ and ../ops/car-cards/ originals. Writes
                 assets/{gallery,fleet,archive}/ and the thumb, width, height and src fields.
                 Every resize goes through _web_jpeg and its cache in .cache/hart/web-jpeg.
                 Order inside the stage: vendor, then filter, then thumbs.
 6. Scrub data   _strip_external_data. Every data/*.json loses fields still
                 pointing at ../external, ../media, ../ops, ../docs. Must follow stages 4 and 5,
                 which read those paths.
 7. Local-only   _strip_local_only_pages. Drops data-local-only elements, except under admin/.
 7b. No-JS       portal_nojs.nojs_stage. Static header, footer and primer text for visitors without
                 JavaScript; reads data/site.json after stage 3. Tested in test_portal_nojs.py.
 8. Head tags    _add_head_tags. Icon and share tags (share_cards).
 9. Provenance   _add_provenance. JSON-LD in every page, llms.txt, robots.txt,
                 sitemap.xml. A page provenance.json does not classify stops the build (exit 1).
10. Card thumbs  _card_thumbs. Small share pictures for hub cards; _web_jpeg.
11. WebP         _webp_companions. Reads every page and its JPEGs, so it must
                 follow stages 5 and 10.
12. Leak check   _check_leaks. Reads the finished tree; exit 1 on any hit.
13. Search       build_search_index. Reads the built pages and
                 data/*.json after stages 5 to 7, and the grid thumbs; writes search-index.json and
                 assets/search/ (80 px copies). Fails on a leak or the private name.
14. Cache prune  _prune_jpeg_cache.

Dependencies: 1 feeds everything. 4 and 5 read paths that 6 deletes. 7 to 9 are independent of the
photo stages, apart from both editing page text (8 skips a page that already has icons). 11 needs the
JPEGs of 5 and 10. 12 and 13 need the final tree. Stages 3 to 9, 12 and 13 touch no photo; only
5, 10, 11 and the thumbs part of 13 resize or read photos.

Split point noted while writing these tests: stage 3 is inline in main(), so it is tested through
main() on a fixture tree (FullBuild below); the rest are called directly. The .cache/hart/web-jpeg path and SITE_URL are module state, patched here.

The stages 4, 5, 10 and 11 and the photo cache live in portal_photos.py, 8 and 9 in portal_head.py, 13 in
portal_search_index.py, and PORTAL, SITE_URL and the manifest lookups in portal_common.py; prepare_site.py
re-exports them. A patch goes on the module that holds the name (PORTAL on both prepare_site and
portal_common, which each read it).
"""

import contextlib
import io
import json
import sys
import tempfile
import zipfile
import re
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts/tests")
from prepare_pages_support import (  # noqa: E402,F401
    PLANTED,
    SCRIPTS,
    Image,
    _page,
    _png,
    _Repo,
    _write,
    build,
    photos,
    search,
)


class CopyAndSkipLists(_Repo):
    def test_every_skip_list_entry_is_left_out_and_the_rest_is_copied(self):
        kept = ["index.html", "data/site.json", "docs/page.html", "guides/other.html", "assets/media/photo.png"]
        for rel in kept:
            self.track(rel)
        skipped = [str(p) for p in build.SKIP_FILES] + [
            "scripts/build.py",
            "review/a.html",
            "review-data/a.json",
            "tools/t.html",
            "reference/r.md",
            "docs/note.md",
            "stale.pyc",
            "assets/.DS_Store",
        ]
        for rel in skipped:
            self.track(rel)
        self.assertEqual(sorted(p.as_posix() for p in build._published_files()), sorted(kept))

    def test_a_tracked_file_deleted_in_the_working_tree_is_not_published(self):
        gone = self.track("gone.html")
        self.track("here.html")
        gone.unlink()
        self.assertEqual([p.as_posix() for p in build._published_files()], ["here.html"])

    def test_an_untracked_file_is_never_published(self):
        self.track("a.html")
        _write(self.portal, "draft.html")
        self.assertEqual([p.as_posix() for p in build._published_files()], ["a.html"])

    def test_manifest_files_come_from_outside_www_and_a_missing_source_stops(self):
        self.track("index.html")
        _write(self.repo, "docs/shared.json", '{"a": 1}')
        (self.portal / "scripts/published-files.json").write_text(json.dumps({"data/shared.json": "docs/shared.json"}))
        dest = Path(self._tmp.name) / "out"
        build._copy_published(dest)
        self.assertEqual((dest / "data/shared.json").read_text(), '{"a": 1}')
        (self.portal / "scripts/published-files.json").write_text(json.dumps({"data/shared.json": "docs/none.json"}))
        with self.assertRaises(build.PortalBuildError) as raised:
            build._copy_published(Path(self._tmp.name) / "out2")
        self.assertIn("missing source docs/none.json", str(raised.exception))

    def test_a_manifest_entry_on_the_skip_list_is_not_copied(self):
        _write(self.repo, "docs/p.json", "{}")
        (self.portal / "scripts/published-files.json").write_text(json.dumps({"data/invites.json": "docs/p.json"}))
        dest = Path(self._tmp.name) / "out"
        build._copy_published(dest)
        self.assertFalse((dest / "data/invites.json").exists())


class DataScrub(unittest.TestCase):
    def test_fields_pointing_into_the_mirrors_are_removed_at_any_depth(self):
        data = {
            "keep": "assets/a.png",
            "doc": "../external/a.docx",
            "items": [
                {"id": "x", "pdf": "../ops/car-cards/a.pdf", "src": "../media/a.jpg", "title": "T"},
                {"deep": {"note": "../docs/n.md", "ok": "https://example.invalid/"}},
            ],
        }
        build._drop_external_paths(data)
        self.assertEqual(
            data,
            {
                "keep": "assets/a.png",
                "items": [{"id": "x", "title": "T"}, {"deep": {"ok": "https://example.invalid/"}}],
            },
        )

    def test_strip_external_data_rewrites_every_data_file_and_only_data_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "data/a.json", json.dumps({"x": "../external/y", "y": "fine"}))
            _write(root, "data/b.json", json.dumps({"items": [{"src": "../media/p.jpg"}]}))
            _write(root, "other/c.json", json.dumps({"x": "../external/y"}))
            build._strip_external_data(root)
            self.assertEqual(json.loads((root / "data/a.json").read_text()), {"y": "fine"})
            self.assertEqual(json.loads((root / "data/b.json").read_text()), {"items": [{}]})
            self.assertEqual(json.loads((root / "other/c.json").read_text()), {"x": "../external/y"})

    def test_local_only_elements_are_dropped_with_their_contents(self):
        text = '<p>a</p><div data-local-only><div>inner</div>tools</div><p>b</p><a data-local-only href="/x">go</a>'
        self.assertEqual(build._strip_local_only(text), "<p>a</p><p>b</p>")

    def test_admin_pages_keep_local_only_rows_and_public_pages_lose_them(self):
        row = "<tr data-local-only><td>JMRI web server</td></tr>"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "admin/signals/index.html", f"<table>{row}</table>")
            _write(root, "tools/index.html", f"<table>{row}</table>")
            build._strip_local_only_pages(root)
            self.assertIn("JMRI web server", (root / "admin/signals/index.html").read_text())
            self.assertNotIn("JMRI web server", (root / "tools/index.html").read_text())

    def test_signals_quick_links_are_the_seven_kept_rows_in_order(self):
        page = hartlib.root.REPO_ROOT / "www/admin/signals/index.html"
        block = page.read_text().split('id="quicklinks"')[1].split("</table>")[0]
        names = re.findall(r'<a class="gold" href="[^"]+">([^<]+)</a>', block)
        self.assertEqual(
            names,
            [
                "JMRI web server (home)",
                "LCOS Mimic",
                "Speed-match live",
                "STS",
                "Orbi admin",
                "MT3000 admin",
                "Pocket ID admin",
            ],
        )
        for gone in ("webThrottle", "JSON Console", "Simple Console", "Panels", "Operations"):
            self.assertNotIn(gone, block)


class LeakCheck(unittest.TestCase):
    def test_hits_name_the_file_and_line_and_other_suffixes_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "a/index.html", "fine\nopen http://localhost:8760 now\n")
            _write(root, "b.css", "/* /Users/someone/x */")
            _write(root, "c.png", "localhost")
            _write(root, "data/d.json", '{"p": "../external/x"}')
            _write(root, "e.html", '<a href="../external/x">kept in a page: scripts test for this prefix</a>')
            hits = build._check_leaks(root)
            self.assertEqual(sorted(h.rsplit(":", 1)[0] for h in hits), ["a/index.html:2", "b.css:1", "data/d.json:1"])

    def test_a_published_zip_is_scanned_and_only_the_r47_address_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "remote").mkdir()
            with zipfile.ZipFile(root / "remote/p.zip", "w") as z:
                z.writestr("p/profile.xml", '<connection address="10.99.0.150"/>\n<connection address="10.1.2.3"/>')
                z.writestr("p/x.py", "if host == 'localhost':\n    path = '/Users/someone/x'")
                z.writestr("p/icon.gif", "10.1.2.1 localhost")
            hits = build._check_leaks(root)
            self.assertEqual(hits, ["remote/p.zip!p/profile.xml:2: 10.1.2.3", "remote/p.zip!p/x.py:2: /Users/"])

    def test_a_clean_tree_has_no_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(Path(tmp), "a.html", "<p>nothing here</p>")
            self.assertEqual(build._check_leaks(Path(tmp)), [])

    def test_a_planted_private_name_stops_the_search_index_without_echoing_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "a/index.html",
                _page(body=f"<h1>Crew</h1><p>This paragraph is long enough to be indexed and holds {PLANTED}.</p>"),
            )
            with mock.patch.object(search, "contains_private_name", side_effect=lambda t: PLANTED in t):
                with self.assertRaises(build.PortalBuildError) as raised:
                    build.build_search_index(root)
            self.assertIn("a/index.html", str(raised.exception))
            self.assertNotIn(PLANTED, str(raised.exception))
            self.assertFalse((root / build.INDEX_NAME).exists())


class SearchRecordsFromData(unittest.TestCase):
    def test_fleet_archive_and_photo_records_come_from_the_built_data_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "data/fleet-gallery.json",
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "loco-1",
                                "title": "GP9 1750",
                                "album": "locos",
                                "road": "P&OV",
                                "number": "1750",
                                "caption": "On the ready track",
                            }
                        ]
                    }
                ),
            )
            _write(
                root,
                "data/archive.json",
                json.dumps(
                    {
                        "kinds": [{"id": "map", "label": "Map"}],
                        "items": [
                            {
                                "id": "a1",
                                "title": "Plant map",
                                "bucket": "curated",
                                "kind": "map",
                                "date": "1951",
                                "tags": ["neville-island"],
                                "reason": "private note",
                                "src": "assets/archive/a1.jpg",
                            },
                            {"id": "a2", "title": "Hidden", "bucket": "review"},
                        ],
                    }
                ),
            )
            _write(
                root,
                "data/gallery.json",
                json.dumps({"items": [{"id": "p1", "title": "Staging", "album": "session-night", "caption": "Night"}]}),
            )
            _write(
                root,
                "photos/index.html",
                _page(body="<h1>Photos</h1>") + ' layout: { subs: { "session-night": "session-night" } }',
            )
            with mock.patch.object(search, "tab_subs", return_value={"s": "session-night"}):
                index = build.build_search_index(root)
            by_url = {r["url"]: r for r in index["records"]}
            self.assertEqual(by_url["photos/index.html#rolling-stock/loco-1"]["kind"], "locomotive")
            self.assertIn("1750", by_url["photos/index.html#rolling-stock/loco-1"]["text"])
            archive = by_url["photos/index.html#historical/a1"]
            self.assertEqual(archive["kind"], "archive")
            self.assertIn("neville island", archive["text"])
            self.assertNotIn("private note", json.dumps(index))
            self.assertNotIn("photos/index.html#historical/a2", by_url)
            self.assertEqual(by_url["photos/index.html#layout/p1"]["kind"], "photo")
            self.assertTrue((root / build.INDEX_NAME).is_file())


@unittest.skipIf(Image is None, "Pillow is not installed")
class FullBuild(_Repo):
    """main() on a small fixture site: the output list must stay the same however the stages are split."""

    EXPECTED = [
        "404.html",
        "about/index.html",
        "assets/archive/h1.jpg",
        "assets/archive/thumbs/h1.jpg",
        "assets/archive/thumbs/h1.webp",
        "assets/gallery/night/p1.jpg",
        "assets/gallery/thumbs/night/p1.jpg",
        "assets/gallery/thumbs/night/p1.webp",
        "assets/logos/a.png",
        "assets/search/assets-archive-thumbs-h1.jpg",
        "data/archive.json",
        "data/fleet-gallery.json",
        "data/gallery.json",
        "data/industries.json",
        "data/site.json",
        "docs/page.html",
        "index.html",
        "library/map.html",
        "llms.txt",
        "remote/HART_Remote_JMRI.zip",
        "robots.txt",
        "search-index.json",
        "sitemap.xml",
    ]

    def setUp(self):
        super().setUp()
        self.out = Path(self._tmp.name) / "out"
        # Small fixtures, so the real provenance.json and share-cards.json can change without touching this test.
        prov = _write(
            Path(self._tmp.name),
            "prov/provenance.json",
            json.dumps(
                {
                    "site": {
                        "name": "Test Railroad",
                        "summary": "A test site.",
                        "notes": ["Everything here is a fixture."],
                        "setting": "Nowhere",
                    },
                    "classes": {c: f"{c} pages" for c in ("prototype", "fiction", "hobby", "mixed")},
                    "rules": {
                        "index.html": {"class": "hobby"},
                        "about/": {"class": "hobby"},
                        "docs/": {"class": "hobby"},
                        "library/": {"class": "hobby"},
                    },
                }
            ),
        )
        original_load = build.provenance.load
        for patch in (
            mock.patch.object(build.provenance, "load", lambda path=prov: original_load(path)),
            mock.patch.object(
                build.share_cards,
                "load",
                return_value={"about/index.html": {"image": "assets/share/about.jpg", "alt": "About card"}},
            ),
            mock.patch.object(build.share_cards, "load_links", return_value={}),
            mock.patch.object(build, "BUILT_PAGES", {"library/map.html": lambda: _page("Map — HART", "<h1>Map</h1>")}),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        _png(self.repo / "media/p1.png")
        _png(self.repo / "media/h1.png")
        _write(self.repo, "external/logos/a.png", "logo")
        self.track(
            "index.html",
            _page(
                "Home — HART",
                "<h1>Home</h1><p>The layout, the crews and the plants of Neville Island, in one place.</p><div data-local-only><p>Engineering desk</p></div>",
            ),
        )
        self.track(
            "about/index.html",
            _page(
                "About — HART",
                "<h1>About</h1><p>What the layout is and who runs the sessions, in plain words for visitors.</p>",
            ),
        )
        self.track("404.html", _page("Not found — HART", "<h1>Not found</h1>"))
        self.track(
            "docs/page.html",
            _page(
                "Doc — HART",
                "<h1>Doc</h1><p>A document published from the docs folder for the public site to show.</p>",
            ),
        )
        for rel in ("README.md", "AGENTS.md", "docs/note.md", "scripts/tool.py", "review/a.html", "data/invites.json"):
            self.track(rel, f"skip me {PLANTED}")
        self.track_json(
            "data/site.json",
            {"engDesk": "http://localhost:8760", "tools": {"sts": "http://localhost:8980"}, "name": "HART"},
        )
        self.track_json(
            "data/industries.json",
            {"industries": [{"id": "i", "logo": "../external/logos/a.png", "source": "../external/x.docx"}]},
        )
        self.track_json(
            "data/gallery.json",
            {
                "albums": [{"id": "night", "label": "Night"}],
                "items": [
                    {"id": "p1", "album": "night", "src": "../media/p1.png"},
                    {"id": "p2", "album": "night", "src": "../media/gone.png"},
                ],
            },
        )
        self.track_json("data/fleet-gallery.json", {"items": []})
        self.track_json(
            "data/archive.json",
            {
                "items": [
                    {
                        "id": "h1",
                        "title": "Plant",
                        "bucket": "curated",
                        "src": "../media/h1.png",
                        "pdf": "../media/h1.pdf",
                        "origin": "home",
                    }
                ]
            },
        )

    def run_main(self):
        err, out = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["prepare", str(self.out)]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = build.main()
        return code, out.getvalue(), err.getvalue()

    def tree(self):
        return sorted(p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file())

    def test_output_file_list_is_fixed_for_a_fixed_tree(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.tree(), self.EXPECTED)

    def run_pages(self, dest, *names, against=None):
        err, out = io.StringIO(), io.StringIO()
        extra = ["--against", str(against)] if against else []
        with (
            mock.patch.object(sys, "argv", ["prepare", str(dest), *extra, "--pages", *names]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = build.main()
        return code, out.getvalue(), err.getvalue()

    def test_pages_gives_each_page_as_the_full_build_does_and_builds_nothing_else(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 0, err)
        few = Path(self._tmp.name) / "few"
        code, _, err = self.run_pages(few, "www/index.html", "www/docs/page.html")
        self.assertEqual(code, 0, err)
        for rel in ("index.html", "docs/page.html"):
            self.assertEqual((few / rel).read_bytes(), (self.out / rel).read_bytes(), rel)
        self.assertNotIn("Engineering desk", (few / "index.html").read_text())
        built = sorted(p.relative_to(few).as_posix() for p in few.rglob("*") if p.is_file())
        self.assertFalse([b for b in built if b.startswith(("assets/", "library/", "remote/"))], built)

    def test_pages_copies_a_manifest_only_file_from_its_source_as_the_full_build_does(self):
        _write(self.repo, "docs/shared.json", '{"a": 1}')
        (self.portal / "scripts/published-files.json").write_text(json.dumps({"data/shared.json": "docs/shared.json"}))
        code, _, err = self.run_main()
        self.assertEqual(code, 0, err)
        few = Path(self._tmp.name) / "few"
        code, _, err = self.run_pages(few, "data/shared.json")
        self.assertEqual(code, 0, err)
        self.assertEqual((few / "data/shared.json").read_bytes(), (self.out / "data/shared.json").read_bytes())

    def run_against(self, base_html, *names):
        base_dir = Path(self._tmp.name) / "base"
        for name in names:
            out = base_dir / name
            out.parent.mkdir(parents=True, exist_ok=True)
            if base_html is not None:
                out.write_text(base_html, encoding="utf-8")
        return self.run_pages(Path(self._tmp.name) / "few", *names, against=base_dir)

    def test_a_page_that_goes_noindex_or_stops_being_noindex_goes_to_the_whole_site_build(self):
        # why: provenance.skipped() puts a page in or out of the sitemap and llms.txt, which --pages does not write
        noindex = (
            '<html><head><title>T</title><meta name="robots" content="noindex, nofollow"></head><body>x</body></html>'
        )
        plain = "<html><head><title>T</title></head><body>x</body></html>"
        self.track("docs/n.html", noindex)
        self.assertEqual(self.run_against(plain, "www/docs/n.html")[0], 3)
        self.track("docs/n.html", plain)
        code, _, err = self.run_against(noindex, "www/docs/n.html")
        self.assertEqual(code, 3)
        self.assertIn("noindex or redirect state", err)

    def test_a_redirect_stub_grown_past_the_index_limit_goes_to_the_whole_site_build(self):
        # why: a stub with under 200 characters of text has no search record; past that it gets one and the no-JS sitemap
        # why: moves, though provenance.skipped() stays False, so the index state is compared too
        head = '<html><head><title>Fleet</title><meta http-equiv="refresh" content="0; url=/new/"></head><body>'
        stub = head + "<h1>Fleet</h1><p>This page has moved to the new place, please follow the link.</p></body></html>"
        grown = (
            head + "<h1>Fleet</h1>" + "".join(f"<p>{'Words that fill a paragraph line. ' * 3}{i}</p>" for i in range(3))
        )
        self.track("docs/n.html", grown + "</body></html>")
        code, _, err = self.run_against(stub, "www/docs/n.html")
        self.assertEqual(code, 3, err)
        self.track("docs/n.html", stub)
        self.assertEqual(self.run_against(stub, "www/docs/n.html")[0], 0)

    def test_a_page_with_the_same_noindex_state_or_no_base_check_is_built_on_its_own(self):
        self.track("docs/n.html", "<html><head><title>T</title></head><body>x</body></html>")
        self.assertEqual(
            self.run_against("<html><head><title>T</title></head><body>old</body></html>", "www/docs/n.html")[0], 0
        )
        self.assertEqual(self.run_pages(Path(self._tmp.name) / "few2", "www/docs/n.html")[0], 0)

    def test_a_page_with_no_base_copy_goes_to_the_whole_site_build(self):
        self.track("docs/n.html", "<html><head><title>T</title></head><body>x</body></html>")
        code, _, err = self.run_pages(
            Path(self._tmp.name) / "few3", "www/docs/n.html", against=Path(self._tmp.name) / "nobase"
        )
        self.assertEqual(code, 3, err)

    def test_pages_fails_on_a_leak_as_the_full_build_does(self):
        self.track("docs/page.html", _page("Doc — HART", "<h1>Doc</h1><p>see http://localhost:9999/x</p>"))
        self.assertEqual(self.run_main()[0], 1)
        code, _, err = self.run_pages(Path(self._tmp.name) / "few", "docs/page.html")
        self.assertEqual(code, 1)
        self.assertIn("docs/page.html:", err)

    def test_pages_fails_on_a_page_provenance_does_not_classify(self):
        self.track("unruled/page.html", _page("Unruled — HART", "<h1>Unruled</h1><p>No rule covers this folder.</p>"))
        self.assertEqual(self.run_main()[0], 1)
        code, _, err = self.run_pages(Path(self._tmp.name) / "few", "unruled/page.html")
        self.assertEqual(code, 1)
        self.assertIn("unruled/page.html", err)

    def test_pages_sends_a_card_grid_and_an_unpublished_file_to_the_full_build(self):
        self.track(
            "about/index.html", _page("About — HART", '<div data-card-thumbs><a class="card" href="/">x</a></div>')
        )
        code, _, err = self.run_pages(Path(self._tmp.name) / "few", "about/index.html")
        self.assertEqual((code, "card grid" in err), (3, True))
        self.track("review/a.html", "x")
        code, _, err = self.run_pages(Path(self._tmp.name) / "few2", "review/a.html")
        self.assertEqual(code, 0, err)  # why: a skipped file is not published, so there is nothing to build
        code, _, err = self.run_pages(Path(self._tmp.name) / "few3", "nowhere.html")
        self.assertEqual((code, "not a published file" in err), (2, True))

    def test_pages_sends_a_page_with_a_picture_or_a_video_to_the_full_build_but_not_a_script_that_names_one(self):
        # why: Relief round 2: a page that adds an <img> of a large JPEG makes the full build write a .webp
        for name, body in (("a", '<img src="a.jpg" alt="">'), ("b", '<video poster="a.jpg"></video>')):
            self.track(f"docs/{name}.html", _page("T — HART", f"<h1>{name}</h1>{body}"))
            code, _, err = self.run_pages(Path(self._tmp.name) / f"few-{name}", f"docs/{name}.html")
            self.assertEqual((code, "picture, video or card grid" in err), (3, True), name)
        self.track("assets/tpl.js", 'const t = "<img src=x>";')
        code, _, err = self.run_pages(Path(self._tmp.name) / "few-js", "assets/tpl.js")
        self.assertEqual(code, 0, err)

    def test_a_built_page_that_fails_stops_the_build(self):
        def broken():
            raise build.pipeline_map.GraphError("the graph has problems")

        with mock.patch.object(build, "BUILT_PAGES", {"library/map.html": broken}):
            code, _, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("Cannot build library/map.html", err)
        self.assertNotIn("Traceback", err)

    def test_a_second_run_gives_the_same_files_and_resizes_nothing(self):
        self.assertEqual(self.run_main()[0], 0)
        with mock.patch.object(photos, "_render_jpeg", wraps=build._render_jpeg) as spy:
            self.assertEqual(self.run_main()[0], 0)
            self.assertEqual(spy.call_count, 0)
        self.assertEqual(self.tree(), self.EXPECTED)

    def test_public_data_and_pages_are_scrubbed(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 0, err)
        site = json.loads((self.out / "data/site.json").read_text())
        self.assertEqual(site, {"engDesk": "", "name": "HART", "public": True})
        industries = json.loads((self.out / "data/industries.json").read_text())
        self.assertEqual(industries, {"industries": [{"id": "i", "logo": "assets/logos/a.png"}]})
        archive = json.loads((self.out / "data/archive.json").read_text())["items"][0]
        self.assertNotIn("pdf", archive)
        self.assertNotIn("origin", archive)
        gallery = json.loads((self.out / "data/gallery.json").read_text())
        self.assertEqual([i["id"] for i in gallery["items"]], ["p1"])
        home = (self.out / "index.html").read_text()
        self.assertNotIn("Engineering desk", home)
        self.assertIn('rel="icon"', home)
        self.assertIn("application/ld+json", home)
        about = (self.out / "about/index.html").read_text()
        self.assertIn("https://example.invalid/assets/share/about.jpg", about)
        self.assertIn("Test Railroad", about)
        for skipped in ("README.md", "AGENTS.md", "docs/note.md", "scripts/tool.py", "review/a.html"):
            self.assertFalse((self.out / skipped).exists(), skipped)

    def test_search_index_holds_the_pages_and_the_archive_item(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 0, err)
        index = json.loads((self.out / build.INDEX_NAME).read_text())
        urls = sorted(r["url"] for r in index["records"])
        self.assertEqual(
            urls,
            ["about/index.html", "docs/page.html", "index.html", "library/map.html", "photos/index.html#historical/h1"],
        )
        self.assertNotIn("Engineering desk", json.dumps(index))

    def test_a_leak_in_a_page_fails_the_build_before_the_index_is_written(self):
        self.track(
            "about/index.html",
            _page(
                "About — HART",
                "<h1>About</h1><p>Open the tool at http://localhost:8760 on the layout PC for the desk.</p>",
            ),
        )
        code, _, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("about/index.html", err)
        self.assertIn("Local hosts or paths", err)
        self.assertFalse((self.out / build.INDEX_NAME).exists())

    def test_a_planted_private_name_in_a_page_stops_the_build(self):
        self.track(
            "about/index.html",
            _page(
                "About — HART",
                f"<h1>About</h1><p>This paragraph is long enough to be indexed and holds {PLANTED} in it.</p>",
            ),
        )
        with mock.patch.object(search, "contains_private_name", side_effect=lambda t: PLANTED in t):
            with self.assertRaises(SystemExit) as raised:
                self.run_main()
        self.assertIn("search index holds text that must not publish", str(raised.exception))
        self.assertNotIn(PLANTED, str(raised.exception))
        self.assertFalse((self.out / build.INDEX_NAME).exists())

    def test_a_page_with_no_provenance_rule_stops_the_build(self):
        self.track(
            "zz-unclassified/index.html",
            _page(
                "Other — HART",
                "<h1>Other</h1><p>A page that provenance.json does not classify at all, so it stops.</p>",
            ),
        )
        code, _, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("zz-unclassified/index.html", err)

    def test_a_dest_that_holds_the_repo_is_refused_and_left_alone(self):
        marker = _write(self.repo, "keep.txt")
        with mock.patch.object(sys, "argv", ["prepare", str(self.repo)]), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(build.main(), 2)
        self.assertTrue(marker.is_file())


if __name__ == "__main__":
    unittest.main()
