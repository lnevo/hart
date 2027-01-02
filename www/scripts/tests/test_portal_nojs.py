"""portal_nojs.py (stage 7b of prepare_site.py): the static header, footer and primer text a visitor without
JavaScript sees, on a fixture tree, plus checks that the real pages and nav.js still match what the stage expects."""

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts", "ops/hart-ops/publications")
import astro_site  # noqa: E402
import build_crew_json  # noqa: E402
import portal_nojs  # noqa: E402
import portal_nojs_crew  # noqa: E402
import portal_nojs_pages  # noqa: E402
import portal_nojs_photos  # noqa: E402
import portal_nojs_shared  # noqa: E402

WWW = hartlib.root.REPO_ROOT / "www"

SITE = {
    "nav": [
        {"id": "home", "href": "index.html", "label": "Home"},
        {"id": "history", "href": "history/index.html", "label": "Prototype"},
        {"id": "ops", "href": "operators/index.html", "label": "Operations"},
        {"id": "about", "href": "about/index.html", "label": "About & <more>"},
    ],
    "channels": {"youtube": "https://example.org/yt", "tiktok": ""},
    "engDesk": "",
    "public": True,
}


def page(nav_src: str, body: str = "") -> str:
    return (
        "<!DOCTYPE html><html><head><title>T</title></head><body>"
        '<header class="site-header" data-ops-header></header><main>' + body + "</main>"
        '<footer class="site-footer" data-ops-footer></footer>'
        + (f'<script src="{nav_src}"></script>' if nav_src else "")
        + "</body></html>"
    )


def page_text(rel: Path) -> str:
    """A page as the build takes it: from www/, or built from www/astro."""
    if rel.as_posix() in astro_site.pages():
        return astro_site.built_page(astro_site.build(), rel.as_posix())
    return (WWW / rel).read_text(encoding="utf-8")


def built(rel: Path, data_rel: str, data: dict, render) -> str:
    """The built page for this data file, as the page's own script draws it."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in ((rel, page_text(rel)), (data_rel, json.dumps(data))):
            (Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / name).write_text(text, encoding="utf-8")
        drawn = portal_nojs_shared.draw(Path(tmp), [rel.as_posix()])[rel.as_posix()]
        return render(page_text(rel), drawn) or ""


def articles(data: dict) -> str:
    return built(portal_nojs_pages.ARTICLES_REL, "data/articles.json", data, portal_nojs_pages.render_articles)


def roster(data: dict) -> str:
    """The built device viewer for these devices, its rows and count as js/roster.js writes them."""
    rel = portal_nojs_photos.ROSTER_DATA.as_posix()
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "data").mkdir()
        (Path(tmp) / rel).write_text(json.dumps(data), encoding="utf-8")
        drawn = portal_nojs_shared.draw(Path(tmp), [], roster=rel)[rel]
    text = (WWW / portal_nojs_photos.ROSTER_REL).read_text(encoding="utf-8")
    return portal_nojs_photos.render_roster(text, drawn) or ""


class Chrome(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name)
        (self.dest / "data").mkdir()
        (self.dest / "data" / "site.json").write_text(json.dumps(SITE), encoding="utf-8")
        files = {
            "index.html": page("js/nav.js"),
            "crew/d749/index.html": page("../../js/nav.js"),
            "404.html": page("/js/nav.js"),
            "stub.html": page(""),  # no nav.js: left alone
        }
        for rel, text in files.items():
            (self.dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.dest / rel).write_text(text, encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def read(self, rel: str) -> str:
        return (self.dest / rel).read_text(encoding="utf-8")

    def test_header_has_brand_and_section_links_from_the_page_base(self) -> None:
        self.assertEqual(portal_nojs.add_static_chrome(self.dest), 3)
        deep = self.read("crew/d749/index.html")
        self.assertIn('<a class="brand" href="../../index.html">HART<span>Railroad · Neville Island</span></a>', deep)
        m = re.search(r"<noscript>(.*?)</noscript>", deep)
        assert m is not None
        links = m.group(1)
        self.assertEqual(
            re.findall(r'href="([^"]+)"', links),
            ["../../history/index.html", "../../operators/index.html", "../../about/index.html"],
        )
        self.assertIn("About &amp; &lt;more&gt;", links)  # labels escaped; Home is the brand, not a link
        self.assertIn('href="/history/index.html"', self.read("404.html"))
        self.assertIn('href="index.html">HART', self.read("index.html"))
        self.assertEqual(self.read("stub.html"), page(""))

    def test_footer_is_the_line_nav_js_writes(self) -> None:
        portal_nojs.add_static_chrome(self.dest)
        f = re.search(r"<footer[^>]*>(.*?)</footer>", self.read("crew/d749/index.html"))
        assert f is not None
        foot = f.group(1)
        self.assertEqual(
            foot,
            'HART Railroad · Neville Island · <a href="../../about/index.html">About</a>'
            ' · <span class="follow">Follow along: <a href="https://example.org/yt">YouTube</a></span>',
        )

    def test_skip_link_targets_main(self) -> None:
        (self.dest / "kept.html").write_text(
            page("js/nav.js").replace("<main>", '<main id="body" class="x">'), encoding="utf-8"
        )
        (self.dest / "nomain.html").write_text(
            page("js/nav.js").replace("<main>", "<div>").replace("</main>", "</div>"), encoding="utf-8"
        )
        portal_nojs.add_static_chrome(self.dest)
        deep = self.read("crew/d749/index.html")
        self.assertIn('data-ops-header><a class="skip-link" href="#main">Skip to content</a>', deep)
        self.assertIn('<main id="main">', deep)
        kept = self.read("kept.html")
        self.assertIn('href="#body">Skip to content', kept)  # an existing id is the target, left as it is
        self.assertIn('<main id="body" class="x">', kept)
        self.assertNotIn("skip-link", self.read("nomain.html"))

    def test_sub_entries_follow_their_section(self) -> None:
        site = json.loads(json.dumps(SITE))
        site["nav"][2]["sub"] = [{"id": "crew", "href": "crew/index.html", "label": "Crew sheets"}]
        m = re.search(r"<noscript>(.*?)</noscript>", portal_nojs.header_html(site, ""))
        assert m is not None
        links = re.findall(r'href="([^"]+)"', m.group(1))
        self.assertEqual(links, ["history/index.html", "operators/index.html", "crew/index.html", "about/index.html"])

    def test_second_run_adds_nothing(self) -> None:
        portal_nojs.add_static_chrome(self.dest)
        before = self.read("index.html")
        self.assertEqual(portal_nojs.add_static_chrome(self.dest), 0)
        self.assertEqual(self.read("index.html"), before)


class Primer(unittest.TestCase):
    def test_primer_text_in_a_noscript(self) -> None:
        data = {
            "lede": "Welcome & hello.",
            "firstNight": {
                "heading": "Your first night",
                "bullets": [{"label": "When", "text": "7 p.m."}],
                "links": [{"label": "Glossary", "href": "operators/glossary/index.html"}],
            },
            "sections": [
                {"id": "industries", "heading": "Who We Switch", "placards": True, "exclude": ["b"]},
                {
                    "id": "jobs",
                    "heading": "Jobs",
                    "jobs": [
                        {"code": "D749", "name": "Switcher", "blurb": "<x>", "href": "crew/d749/index.html"},
                        {"code": "YM", "name": "Yard", "blurb": "y"},
                    ],
                },
                {"id": "map", "heading": "Map", "figure": {"caption": "Schematic.", "pdf": "crew/s.pdf"}},
            ],
            "deeper": {"heading": "Deeper", "refs": [{"label": "TT-23", "href": "crew/tt23/index.html"}]},
            "links": [{"label": "History", "href": "../library/h.html"}],
        }
        industries = {
            "industries": [
                {"name": "Acme", "spot": "a"},
                {"name": "Skip", "spot": "b"},
                {"name": "Interchange", "spot": "c", "category": "interchange"},
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            (dest / "data").mkdir()
            (dest / "data" / "briefing.json").write_text(json.dumps(data), encoding="utf-8")
            (dest / "data" / "industries.json").write_text(json.dumps(industries), encoding="utf-8")
            (dest / "briefing").mkdir()
            (dest / "briefing" / "index.html").write_text(
                page("../js/nav.js", '<div id="briefing-body"><p class="muted">Loading…</p></div>'), encoding="utf-8"
            )
            self.assertTrue(portal_nojs.add_primer_text(dest))
            text = (dest / "briefing" / "index.html").read_text(encoding="utf-8")
        body = re.search(r'<div id="briefing-body"><p class="muted">Loading…</p><noscript>(.*)</noscript></div>', text)
        assert body is not None, text
        ns = body.group(1)
        self.assertIn("Welcome &amp; hello.", ns)
        self.assertIn('<li><a href="../crew/industries/index.html#a">Acme</a></li>', ns)
        self.assertNotIn("Skip", ns)
        self.assertNotIn("Interchange", ns)
        self.assertIn("&lt;x&gt;", ns)
        # A job with a sheet links its code; one without stays plain.
        self.assertIn('<strong><a href="../crew/d749/index.html">D749</a></strong>', ns)
        self.assertIn("<strong>YM</strong>", ns)
        for href in (
            "../operators/glossary/index.html",
            "../crew/s.pdf",
            "../crew/tt23/index.html",
            "../library/h.html",
        ):
            self.assertIn(f'href="{href}"', ns)

    def test_no_primer_page_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(portal_nojs.add_primer_text(Path(tmp)))


class Pages(unittest.TestCase):
    """portal_nojs_pages.py: About, Articles, the lineage charts and the Layout Explorer."""

    def real(self, rel: Path) -> str:
        return (WWW / rel).read_text(encoding="utf-8")

    def test_about(self) -> None:
        data = {
            "title": "About <X>",
            "lede": "L",
            "more_title": "More",
            "sections": [
                {
                    "heading": "H",
                    "paragraphs": ["P"],
                    "bullets": ["B"],
                    "image": {"src": "a.jpg", "alt": "A", "caption": "C"},
                    "links": [{"href": "x.html", "label": "X"}, {"href": "y.html", "label": "Y"}],
                }
            ],
            "more": [{"href": "m.html", "label": "M", "blurb": "MB"}],
        }
        out = built(portal_nojs_pages.ABOUT_REL, "data/about.json", data, portal_nojs_pages.render_about)
        self.assertIn('<h1 id="about-title">About &lt;X&gt;</h1>', out)
        self.assertIn(
            '<div id="about-sections" data-static><section class="panel"><h2 id="about-h">H</h2><div class="prose"><p>P</p>'
            '<figure class="about-figure"><img src="../a.jpg" alt="A" loading="lazy"><figcaption>C</figcaption>'
            '</figure><ul><li>B</li></ul><p class="about-links muted">See also: <a href="../x.html">X</a> · '
            '<a href="../y.html">Y</a></p></div></section></div>',
            out,
        )
        self.assertIn('<a class="card" href="../m.html"><h3>M</h3><p>MB</p></a>', out)
        self.assertNotIn("Loading…", out)
        self.assertIn('<li><a href="#about-h">H</a></li>', out)
        self.assertIn('<li><a href="#more-title">More</a></li>', out)

    def test_sitemap_lists_each_section_without_script(self) -> None:
        site = {"nav": [{"id": "ops", "label": "Operations", "href": "ops/index.html", "pages": ["ops", "cards"]}]}
        rec = lambda url, title, page=None, kind="page": {"url": url, "title": title, "page": page, "kind": kind}  # noqa: E731
        index = {
            "records": [
                rec("ops/b.html", "Beta", "cards"),
                rec("ops/index.html", "Zed", "ops"),
                rec("ops/sub/c.html", "Gamma"),
                rec("elsewhere.html", "Loose"),
                rec("sitemap/index.html", "Sitemap"),
                rec("ops/x.html", "Skip", None, "photo"),
            ]
        }
        out = portal_nojs_pages.render_sitemap(self.real(portal_nojs_pages.SITEMAP_REL), site, index) or ""
        self.assertIn(
            '<h2 id="sitemap-0">Operations</h2><ul class="sitemap-list"><li class="is-hub"><a href="../ops/index.html">Zed',
            out,
        )
        self.assertIn('<li><a href="#sitemap-0">Operations</a></li>', out)
        self.assertIn('<li><a href="../ops/b.html">Beta</a></li>', out)
        self.assertIn(
            '<h2 id="sitemap-1">More pages</h2><ul class="sitemap-list"><li><a href="../elsewhere.html">Loose', out
        )
        self.assertNotIn("Skip", out)
        self.assertNotIn("Sitemap</a>", out)
        self.assertNotIn("needs JavaScript", out)

    def test_missing_data_warns_and_leaves_the_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            (dest / "about").mkdir()
            (dest / "about" / "index.html").write_text(self.real(portal_nojs_pages.ABOUT_REL), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(portal_nojs_pages.add_pages(dest, {}), [])
            self.assertIn("WARNING: no static content for about/index.html: data/about.json is missing", buf.getvalue())

    def test_broken_data_warns_and_the_other_pages_still_fill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            for rel in (portal_nojs_pages.ABOUT_REL, portal_nojs_pages.ARTICLES_REL):
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                (dest / rel).write_text(self.real(rel), encoding="utf-8")
            (dest / "data").mkdir()
            (dest / "data" / "about.json").write_text('{"a":1,}', encoding="utf-8")
            (dest / "data" / "articles.json").write_text('{"items": []}', encoding="utf-8")
            drawn = portal_nojs_shared.draw(dest, ["articles/index.html"])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(portal_nojs_pages.add_pages(dest, drawn), ["articles/index.html"])
            self.assertIn(
                "WARNING: no static content for about/index.html: data/about.json cannot be read", buf.getvalue()
            )

    def test_real_pages_render_from_the_real_data(self) -> None:
        for rel, data_rel in portal_nojs_pages.LINEAGE.items():
            text = self.real(rel)
            self.assertIn(f'HARTLineage.mount("{rel.parent.as_posix()}")', text)
            self.assertIn('<div class="lanes" id="lanes"></div>', text)
            data = json.loads((WWW / data_rel).read_text(encoding="utf-8"))
            out = portal_nojs_pages.render_lineage(text, data)
            self.assertIsNotNone(out, rel)
            self.assertNotIn("Loading…", out or "", rel)
        data = json.loads((WWW / "data" / "articles.json").read_text(encoding="utf-8"))
        real = articles(data)
        self.assertIn('class="catalog-card"', real)
        self.assertNotIn("Loading…", real)
        about = json.loads((WWW / "data" / "about.json").read_text(encoding="utf-8"))
        real = built(portal_nojs_pages.ABOUT_REL, "data/about.json", about, portal_nojs_pages.render_about)
        self.assertIn('class="about-figure"', real)
        self.assertNotIn("Loading…", real)
        real = built(portal_nojs_pages.HISTORY_REL, "data/articles.json", data, portal_nojs_pages.render_history)
        self.assertIn('<a class="entry" href="../library/', real)
        layout = self.real(portal_nojs_pages.LAYOUT_REL)
        self.assertRegex(layout, portal_nojs_pages._LAYOUT_META)
        self.assertRegex(layout, portal_nojs_pages._LAYOUT_NOTE)
        self.assertRegex(self.real(portal_nojs_pages.ARTICLES_REL), portal_nojs_pages._ART_NOTE)


class PhotosAndRoster(unittest.TestCase):
    def real(self, rel: Path) -> str:
        return (WWW / rel).read_text(encoding="utf-8")

    def photos(self) -> str:
        archive = {
            "kinds": [{"id": "photo", "label": "Photos"}, {"id": "ad", "label": "Ads"}],
            "items": [
                {
                    "id": "a",
                    "bucket": "curated",
                    "kind": "photo",
                    "title": "A & B",
                    "src": "x/a.jpg",
                    "thumb": "x/t/a.jpg",
                    "width": 4,
                    "height": 3,
                    "date": "1949",
                    "caption": "C",
                    "credit": "Cr",
                },
                {"id": "b", "bucket": "review", "kind": "photo", "title": "Hidden", "src": "x/b.jpg"},
            ],
        }
        gallery = {
            "albums": [{"id": "l", "label": "Session night"}, {"id": "p", "label": "Panels"}],
            "items": [
                {"album": "p", "title": "P1", "src": "x/p.jpg", "caption": "pc"},
                {"album": "l", "title": "L1", "src": "x/l.jpg", "caption": "lc"},
            ],
        }
        fleet = {
            "albums": [{"id": "locos", "label": "Locomotives"}],
            "items": [{"album": "locos", "title": "CSX 2738", "src": "x/c.jpg", "caption": "cc"}],
        }
        text = self.real(portal_nojs_photos.PHOTOS_REL)
        return portal_nojs_photos.render_photos(text, {"archive": archive, "gallery": gallery, "fleet": fleet}) or ""

    def test_photos_show_every_tab_with_links_to_the_full_pictures(self) -> None:
        out = self.photos()
        self.assertIn(
            '<div id="archive-grid"></div><div class="photo-records" id="historical-captions">'
            '<h3>Photos</h3><div class="gallery-masonry"><figure class="g-item">'
            '<noscript><span id="historical/a"></span></noscript>'
            '<a href="../x/a.jpg"><img src="../x/t/a.jpg" alt="A &amp; B" width="4" height="3" loading="lazy"'
            ' decoding="async"></a><figcaption><strong>A &amp; B</strong><br><span>1949 · Photos</span><br><span>C</span>'
            "<br><span>Cr</span></figcaption></figure></div></div>",
            out,
        )
        self.assertNotIn("Hidden", out)
        self.assertNotIn("<h3>Ads</h3>", out)
        self.assertLess(out.index("<h3>Session night</h3>"), out.index("<h3>Panels</h3>"))
        self.assertIn('id="rolling-stock-captions"><h3>Locomotives</h3>', out)
        self.assertNotIn("Loading…", out)

    def test_photos_without_script_show_the_captioned_sections(self) -> None:
        out = self.photos()
        self.assertIn("#archive-grid, #layout-grid, #fleet-view { display: none; }", out)
        self.assertRegex(
            out,
            r'id="cat-layout" aria-labelledby="layout">\s*'
            r'<h2 class="section-title photo-title" id="layout">Layout</h2>',
        )
        self.assertNotIn("needs JavaScript", out)

    def test_absolute_picture_addresses_are_kept(self) -> None:
        fig = portal_nojs_photos._figure({"title": "T", "src": "https://example.org/a.jpg"}, "../", [])
        self.assertIn('<a href="https://example.org/a.jpg"><img src="https://example.org/a.jpg"', fig)

    def test_thumb_with_a_webp_copy_is_a_picture_like_the_js_gallery(self) -> None:
        it = {"title": "T", "src": "p/a.jpg", "thumb": "p/t/a.jpg", "thumb_webp": "p/t/a.webp"}
        fig = portal_nojs_photos._figure(it, "../", [])
        self.assertIn('<picture><source type="image/webp" srcset="../p/t/a.webp"><img src="../p/t/a.jpg"', fig)
        self.assertNotIn("<picture>", portal_nojs_photos._figure({"title": "T", "src": "p/a.jpg"}, "../", []))

    def test_roster_rows_and_count(self) -> None:
        data = {
            "items": [
                {
                    "id": "to-1",
                    "kind": "turnout",
                    "publicName": "Switch <1>",
                    "systemName": "S1",
                    "cp": "A;B",
                    "hardware": "M1",
                    "mqtt": "108",
                    "comment": "n",
                },
                {"id": "s-2", "kind": "sensor"},
            ]
        }
        out = roster(data)
        self.assertIn(
            '<tr id="to-1"><td><span class="kind-pill turnout">turnout</span></td><td>Switch &lt;1&gt;</td>'
            '<td class="mono">S1</td><td>A, B</td><td class="mono">M1</td><td class="mono">108</td><td>n</td></tr>',
            out,
        )
        self.assertIn('<td>—</td><td class="mono">—</td><td class="mono">—</td><td></td></tr>', out)
        self.assertIn('id="roster-count">2 shown</span>', out)
        self.assertIn('<nav class="jump" id="page-jump"', out)
        self.assertIn("#roster-tools, #page-jump { display: none; }", out)
        self.assertNotIn("needs JavaScript", out)

    def test_pages_without_the_markup_are_left_alone(self) -> None:
        self.assertIsNone(portal_nojs_photos.render_photos("<main></main>", {}))
        self.assertIsNone(portal_nojs_photos.render_roster("<main></main>", {}))

    def test_articles_jump_list_skips_empty_kinds_and_repeated_slugs(self) -> None:
        items = [
            {"title": "t", "href": "a.html"},
            {"kind": "Film", "title": "t", "href": "a.html"},
            {"kind": "film!", "title": "t", "href": "a.html"},
            {"kind": "!!", "title": "t", "href": "a.html"},
        ]
        out = articles({"items": items})
        self.assertEqual(out.count('id="kind-film"'), 1)
        self.assertEqual(out.count('href="#kind-'), 1)
        self.assertNotIn("None", out)
        self.assertNotIn('id="kind-"', out)


class RealTree(unittest.TestCase):
    """The stage matches markup by pattern; these fail when the pages or nav.js move away from it."""

    def test_every_crew_page_renders_from_the_real_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            built = Path(tmp)
            shutil.copytree(WWW / "crew", built / "crew")
            shutil.copytree(WWW / "js", built / "js")
            (built / "data").mkdir()
            (built / build_crew_json.OUT_REL).write_text(build_crew_json.build(), encoding="utf-8")
            drawn = portal_nojs_shared.draw(built, portal_nojs_crew.crew_pages(built))
        pages = {
            p.relative_to(WWW).as_posix() for p in (WWW / "crew").rglob("*.html") if "HARTCrew" in p.read_text("utf-8")
        }
        self.assertEqual(sorted(drawn), sorted(pages))
        for name, page in drawn.items():
            self.assertEqual(page["errors"], [], name)
            self.assertTrue(page["html"].get("crew-root"), name)

    def test_docs_shelf_has_its_loading_line(self) -> None:
        self.assertRegex((WWW / portal_nojs_photos.DOCS_REL).read_text(encoding="utf-8"), portal_nojs_photos._PUB_ROOT)
        self.assertRegex((WWW / portal_nojs_photos.DOCS_REL).read_text(encoding="utf-8"), portal_nojs_photos._PUB_NOTE)

    def test_every_page_with_chrome_has_the_empty_header_and_footer(self) -> None:
        for p in WWW.rglob("*.html"):
            if "scripts" in p.relative_to(WWW).parts:
                continue
            text = p.read_text(encoding="utf-8")
            if "data-ops-header" in text:
                self.assertRegex(text, portal_nojs._EMPTY_HEADER, p)
                self.assertRegex(text, portal_nojs._EMPTY_FOOTER, p)
                self.assertRegex(text, portal_nojs_shared.NAV_SRC, p)

    def test_primer_page_has_its_loading_line(self) -> None:
        self.assertRegex((WWW / portal_nojs.PRIMER_REL).read_text(encoding="utf-8"), portal_nojs._PRIMER_BODY)

    def test_brand_and_footer_match_nav_js(self) -> None:
        nav = (WWW / "js" / "nav.js").read_text(encoding="utf-8")
        self.assertIn("'\">HART<span>Railroad · Neville Island</span></a>'", nav)
        self.assertIn('"HART Railroad · Neville Island"', nav)


if __name__ == "__main__":
    unittest.main()
