"""prepare_site.py, stage by stage: the behaviour a split of the build could break.

A patch goes on the module that holds the name: PORTAL on both prepare_site and portal_common, which each read it.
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
        self.track_files(dict.fromkeys(kept + skipped, "x"))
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
        (self.repo / "jmri/build/site/published-files.json").write_text(
            json.dumps({"data/shared.json": "docs/shared.json"})
        )
        dest = Path(self._tmp.name) / "out"
        package = Path(self._tmp.name) / "package"
        build._copy_published(dest, package)
        self.assertEqual((dest / "data/shared.json").read_text(), '{"a": 1}')
        (self.repo / "jmri/build/site/published-files.json").write_text(
            json.dumps({"data/shared.json": "docs/none.json"})
        )
        with self.assertRaises(build.PortalBuildError) as raised:
            build._copy_published(Path(self._tmp.name) / "out2", package)
        self.assertIn("missing source docs/none.json", str(raised.exception))

    def test_a_manifest_entry_on_the_skip_list_is_not_copied(self):
        _write(self.repo, "docs/p.json", "{}")
        (self.repo / "jmri/build/site/published-files.json").write_text(
            json.dumps({"data/invites.json": "docs/p.json"})
        )
        dest = Path(self._tmp.name) / "out"
        build._copy_published(dest, Path(self._tmp.name) / "package")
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
        page = hartlib.root.REPO_ROOT / "www/astro/src/pages/admin/signals/index.astro"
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

    def test_a_published_zip_is_scanned_and_only_the_remote_profile_address_passes(self):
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
class Site(_Repo):
    """A small fixture site for main()."""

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
            mock.patch.object(build, "FILLED_PAGES", []),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        _png(self.repo / "media/p1.png")
        _png(self.repo / "media/h1.png")
        _write(self.repo, "external/logos/a.png", "logo")
        plain = {
            "index.html": _page(
                "Home — HART",
                "<h1>Home</h1><p>The layout, the crews and the plants of Neville Island, in one place.</p><div data-local-only><p>Engineering desk</p></div>",
            ),
            "about/index.html": _page(
                "About — HART",
                "<h1>About</h1><p>What the layout is and who runs the sessions, in plain words for visitors.</p>",
            ),
            "404.html": _page("Not found — HART", "<h1>Not found</h1>"),
            "docs/page.html": _page(
                "Doc — HART",
                "<h1>Doc</h1><p>A document published from the docs folder for the public site to show.</p>",
            ),
        }
        skipped = ("README.md", "AGENTS.md", "docs/note.md", "scripts/tool.py", "review/a.html", "data/invites.json")
        data = {
            "site": {"engDesk": "http://localhost:8760", "tools": {"sts": "http://localhost:8980"}, "name": "HART"},
            "industries": {
                "industries": [{"id": "i", "logo": "../external/logos/a.png", "source": "../external/x.docx"}]
            },
            "gallery": {
                "albums": [{"id": "night", "label": "Night"}],
                "items": [
                    {"id": "p1", "album": "night", "src": "../media/p1.png"},
                    {"id": "p2", "album": "night", "src": "../media/gone.png"},
                ],
            },
            "fleet-gallery": {"items": []},
            "archive": {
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
        }
        self.track_files(
            plain
            | dict.fromkeys(skipped, f"skip me {PLANTED}")
            | {f"data/{name}.json": json.dumps(value) for name, value in data.items()}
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


@unittest.skipIf(Image is None, "Pillow is not installed")
class FullBuild(Site):
    """The output list must stay the same however the stages are split."""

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
        (self.repo / "jmri/build/site/published-files.json").write_text(
            json.dumps({"data/shared.json": "docs/shared.json"})
        )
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

    def test_a_leak_in_a_page_fails_the_full_build_before_the_index_and_the_pages_build(self):
        self.track("docs/page.html", _page("Doc — HART", "<h1>Doc</h1><p>see http://localhost:9999/x</p>"))
        code, _, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("docs/page.html:", err)
        self.assertIn("Local hosts or paths", err)
        self.assertFalse((self.out / build.INDEX_NAME).exists())
        code, _, err = self.run_pages(Path(self._tmp.name) / "few", "docs/page.html")
        self.assertEqual(code, 1)
        self.assertIn("docs/page.html:", err)

    def test_a_page_provenance_does_not_classify_fails_the_full_build_and_the_pages_build(self):
        self.track("unruled/page.html", _page("Unruled — HART", "<h1>Unruled</h1><p>No rule covers this folder.</p>"))
        code, _, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("unruled/page.html", err)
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
            raise build.build_tables_browser.BrowserDataError("the graph has problems")

        with mock.patch.object(build, "BUILT_PAGES", {"library/map.html": broken}):
            code, _, err = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("Cannot build library/map.html", err)
        self.assertIn("the graph has problems", err)
        self.assertNotIn("Traceback", err)

    def test_the_files_the_scrubbing_and_the_index_of_a_build_run_twice_which_resizes_nothing_again(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 0, err)
        with mock.patch.object(photos, "_render_jpeg", wraps=build._render_jpeg) as spy:
            self.assertEqual(self.run_main()[0], 0)
            self.assertEqual(spy.call_count, 0)
        self.assertEqual(self.tree(), self.EXPECTED)
        self.check_scrubbed()
        self.check_search_index()

    def check_scrubbed(self):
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

    def check_search_index(self):
        index = json.loads((self.out / build.INDEX_NAME).read_text())
        urls = sorted(r["url"] for r in index["records"])
        self.assertEqual(
            urls,
            ["about/index.html", "docs/page.html", "index.html", "library/map.html", "photos/index.html#historical/h1"],
        )
        self.assertNotIn("Engineering desk", json.dumps(index))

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

    def test_a_dest_that_holds_the_repo_is_refused_and_left_alone(self):
        marker = _write(self.repo, "keep.txt")
        with mock.patch.object(sys, "argv", ["prepare", str(self.repo)]), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(build.main(), 2)
        self.assertTrue(marker.is_file())


if __name__ == "__main__":
    unittest.main()
