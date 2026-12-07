"""portal_nojs.py (stage 7b of prepare_github_pages.py): the static header, footer and primer text a visitor without
JavaScript sees, on a fixture tree, plus checks that the real pages and nav.js still match what the stage expects."""

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import portal_nojs  # noqa: E402
import portal_nojs_crew  # noqa: E402
import portal_nojs_pages  # noqa: E402
import portal_nojs_photos  # noqa: E402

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
            ' · Follow along: <a href="https://example.org/yt">YouTube</a>',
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
        self.assertIn("<li>Acme</li>", ns)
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


RED = {
    "id": "red",
    "label": "RED",
    "hex": "#c00",
    "ink": "#fff",
    "dest": "Dock & Co",
    "train": "NVL",
    "spot": "dock",
    "group": "island",
}
BLUE = {
    "id": "blue",
    "label": "BLUE",
    "hex": "#00c",
    "ink": "#fff",
    "dest": "Scully",
    "train": "D749",
    "spot": "scully",
    "group": "interchange",
}
CREW = {
    "colors": [RED, BLUE],
    "timetable": {
        "columns": ["Time", "Station", "Note"],
        "rows": [["7:00", "Neville", "-"]],
        "note": "Streetcar first.",
    },
    "maps": [{"id": "west", "title": "West Yard", "pub": "SM-02", "img": "assets/w.png", "sheets": ["west"]}],
    "sheets": {"west": ["West Yard", "The yard ladder"]},
    "jobs": [
        {
            "id": "full",
            "code": "FULL",
            "name": "Every section",
            "pub": "CS-9",
            "revision": "A",
            "effective": "1999",
            "summary": "All of it.",
            "engine": {"label": "CR 1993", "img": "assets/e.png"},
            "colors": ["red"],
            "priority": ["Streetcar", "FULL"],
            "steps": ["Pull <S-1>", "Shove"],
            "sequence": [{"n": 1, "train": "NVL", "action": "Build", "colors": ["red"]}],
            "lineup": [{"n": 1, "train": "D749", "action": "Arrive"}],
            "maps": ["west"],
            "talk": [{"who": "Yardmaster", "why": "Tracks"}],
            "links": [{"href": "crew/scale/index.html", "label": "Scale"}],
        },
        {
            "id": "bare",
            "code": "BARE",
            "name": "Summary only",
            "pub": "CS-8",
            "revision": "B",
            "effective": "2000",
            "summary": "Colors and the timetable.",
            "colors": ["red", "blue"],
        },
    ],
}


def crew_page(kind: str, pid: str) -> str:
    return (
        '<header class="site-header" data-ops-header></header><main><div class="sheet-head" id="sheet-head">'
        "<h1>Old</h1></div><noscript><style>#crew-root > p.muted { display: none; }</style><p>Needs JS</p></noscript>"
        '<div id="crew-root"><p class="muted">Loading…</p></div></main><script src="../../js/nav.js"></script>'
        f'<script src="../../js/crew.js"></script><script>HARTCrew.page("{kind}", "{pid}");</script>'
    )


class CrewPages(unittest.TestCase):
    def sheet(self, pid: str) -> str:
        out = portal_nojs_crew.render_page(crew_page("sheet", pid), CREW)
        assert out is not None
        return out

    def test_sheet_with_every_section(self) -> None:
        out = self.sheet("full")
        self.assertIn('<div id="crew-root" data-static><p class="sheet-summary">All of it.</p>', out)
        self.assertNotIn("Needs JS", out)  # the note goes once the sheet is there
        self.assertNotIn("<h1>Old</h1>", out)  # the head is the job's
        self.assertIn('<p class="sheet-code">FULL</p><div><h1>Every section</h1>', out)
        self.assertIn('src="../../assets/e.png"', out)
        for h in ("prio-h", "steps-h", "sequence-h", "lineup-h", "colors-h", "where-h", "talk-h"):
            self.assertIn(f'<a href="#{h}">', out)
            self.assertIn(f'id="{h}"', out)
        self.assertIn("<span>Pull &lt;S-1&gt;</span>", out)
        self.assertIn('type="checkbox" class="no-print" data-step="1"', out)
        self.assertIn("Your colors", out)  # one of two colors: the job's bright, the other dimmed
        self.assertIn('class="cchip is-dim"', out)
        self.assertIn('href="../../crew/maps/west/index.html"', out)
        self.assertIn('href="../../crew/scale/index.html">Scale</a>', out)
        self.assertIn('href="../../crew/industries/index.html#dock">Dock &amp; Co</a>', out)
        # nothing that needs JavaScript to do anything
        self.assertNotIn("<button", out)

    def test_sheet_without_optional_sections(self) -> None:
        out = self.sheet("bare")
        for h in ("prio-h", "steps-h", "sequence-h", "lineup-h", "where-h", "talk-h"):
            self.assertNotIn(h, out)
        self.assertNotIn('class="jump', out)  # under three sections: no jump row
        self.assertNotIn("sheet-engine", out)
        self.assertIn("Destination colors", out)
        self.assertIn('<th scope="row">Neville</th>', out)
        self.assertIn('href="../../crew/index.html">All sheets</a>', out)

    def test_map_page_links_its_drawing(self) -> None:
        out = portal_nojs_crew.render_page(crew_page("map", "west"), CREW)
        assert out is not None
        self.assertIn('<a class="map-open" href="../../crew/maps/generated-sheets/west.svg"><img', out)
        self.assertIn("<h1>Old</h1>", out)  # a map page keeps its own head

    def test_steps_wait_for_the_script(self) -> None:
        self.assertIn('data-step="0" data-static disabled>', self.sheet("full"))

    def test_page_without_its_data_is_left_alone_with_a_warning(self) -> None:
        for kind, pid, data in (("sheet", "nope", CREW), ("map", "east", CREW), ("tt23", "", {"colors": []})):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertIsNone(portal_nojs_crew.render_page(crew_page(kind, pid), data, "crew/x/index.html"))
            self.assertIn("WARNING: no static content for crew/x/index.html", out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertIsNone(portal_nojs_crew.render_page("<p>no call</p>", CREW))
        self.assertEqual(out.getvalue(), "")  # not a crew page: nothing to say

    def test_shelf_without_its_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            (dest / "docs").mkdir()
            (dest / "data").mkdir()
            (dest / "docs" / "index.html").write_text(
                '<div id="pub-shelf"><p class="muted">Loading…</p></div>', encoding="utf-8"
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertFalse(portal_nojs_crew.add_shelf(dest))
            self.assertIn("publications.json is missing", out.getvalue())
            (dest / "data" / "publications.json").write_text(
                json.dumps({"groups": [{"id": "g", "label": "G"}], "items": [{"group": "g", "revision": 3}]}),
                encoding="utf-8",
            )
            (dest / "docs" / "index.html").write_text(
                '<nav class="jump" id="page-jump" aria-label="On this page" hidden></nav>'
                '<div id="pub-shelf"><p class="muted">Loading…</p></div>',
                encoding="utf-8",
            )
            self.assertTrue(portal_nojs_crew.add_shelf(dest))  # a numeric revision is fine
            self.assertIn('<li><a href="#g">G</a></li>', (dest / "docs" / "index.html").read_text(encoding="utf-8"))
            self.assertIn("<small>Rev 3</small>", (dest / "docs" / "index.html").read_text(encoding="utf-8"))

    def test_shelf(self) -> None:
        data = {
            "groups": [{"id": "g", "label": "Sheets", "note": "N"}, {"id": "empty", "label": "None"}],
            "items": [
                {
                    "group": "g",
                    "pub": "SM-01",
                    "revision": "19",
                    "title": "Schematic",
                    "blurb": "B",
                    "page": "crew/maps/index.html",
                    "printable": True,
                    "pdf": "a b.pdf",
                    "source": "x.docx",
                }
            ],
        }
        out = portal_nojs_crew.shelf_html(data, "../")
        self.assertIn('<p class="pub-no">SM-01<small>Rev 19</small></p>', out)
        self.assertIn('href="../a%20b.pdf">Download PDF</a>', out)
        self.assertNotIn("x.docx", out)
        self.assertNotIn("#print", out)
        self.assertNotIn("None", out)


class ChipInk(unittest.TestCase):
    def test_pure_red_with_white_turns_black(self) -> None:
        self.assertEqual(portal_nojs_crew.Crew.ink({"hex": "#FF0000", "ink": "#fff"}), "#000")

    def test_readable_inks_are_kept(self) -> None:
        for hex_, ink in (("#0000CD", "#fff"), ("#FFFF00", "#000"), ("#008000", "#fff"), ("#800080", "#fff")):
            self.assertEqual(portal_nojs_crew.Crew.ink({"hex": hex_, "ink": ink}), ink)

    def test_the_chip_carries_the_corrected_ink(self) -> None:
        out = portal_nojs_crew.Crew.chip({"label": "RED", "hex": "#FF0000", "ink": "#fff"})
        self.assertIn("--chip-ink:#000", out)

    def test_bad_input_keeps_the_ink(self) -> None:
        ink = portal_nojs_crew.Crew.ink
        self.assertIsNone(ink({"hex": "#FF0000"}))
        self.assertEqual(ink({"ink": "#fff"}), "#fff")
        self.assertEqual(ink({"hex": "red", "ink": "#fff"}), "#fff")
        self.assertEqual(ink({"hex": 5, "ink": "#fff"}), "#fff")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_python_and_js_rules_agree_on_the_real_colours(self) -> None:
        colors = json.loads((WWW / "data/crew.json").read_text(encoding="utf-8"))["colors"]
        colors += [{"hex": "red", "ink": "#fff"}, {"hex": "#FF0000"}, {"ink": "#fff"}, {"hex": "#f00", "ink": "#fff"}]
        src = (WWW / "js/crew.js").read_text(encoding="utf-8")
        start = src.index("function inkFor(c) {")
        end = src.index("\n  function chip(", start)
        script = f"{src[start:end]}\nconst out = JSON.parse(process.argv[1]).map(c => inkFor(c)); console.log(JSON.stringify(out));"
        done = subprocess.run(["node", "-e", script, json.dumps(colors)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(done.stdout), [portal_nojs_crew.Crew.ink(c) for c in colors])

    def test_operators_cards_chips_match_the_rule(self) -> None:
        page = (WWW / "operators/cards/index.html").read_text(encoding="utf-8")
        pairs = re.findall(r"--chip:(#[0-9A-Fa-f]{3,6});--chip-ink:(#[0-9A-Fa-f]{3,6})", page)
        self.assertTrue(pairs)
        for hex_, ink in pairs:
            self.assertEqual(portal_nojs_crew.Crew.ink({"hex": hex_, "ink": ink}), ink, hex_)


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
        out = portal_nojs_pages.render_about(self.real(portal_nojs_pages.ABOUT_REL), data) or ""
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

    def test_articles_drop_the_needs_javascript_note(self) -> None:
        data = {"title": "T", "lede": "L", "items": [{"kind": "K", "title": "A & B", "blurb": "Bl", "href": "a.html"}]}
        out = portal_nojs_pages.render_articles(self.real(portal_nojs_pages.ARTICLES_REL), data) or ""
        self.assertIn(
            '<article class="catalog-card" id="kind-k"><p class="kind">K</p><h2 id="art-a-b">A &amp; B</h2><p>Bl</p>'
            '<div class="actions"><a class="btn" href="../a.html">Read</a></div></article>',
            out,
        )
        self.assertNotIn("needs JavaScript", out)

    def test_articles_jump_list_links_each_kinds_first_card(self) -> None:
        items = [{"kind": k, "title": "t", "blurb": "b", "href": "a.html"} for k in ("Chart", "Film", "Chart")]
        out = portal_nojs_pages.render_articles(self.real(portal_nojs_pages.ARTICLES_REL), {"items": items}) or ""
        self.assertIn('<li><a href="#kind-chart">Chart</a></li><li><a href="#kind-film">Film</a></li></ul></nav>', out)
        self.assertEqual(out.count('id="kind-chart"'), 1)
        self.assertIn('id="kind-chart"', out.split('id="art-grid"')[1])

    def test_lineage_with_trunk_and_table(self) -> None:
        card = {
            "name": "N",
            "years": "1–2",
            "from": 1,
            "to": None,
            "made": "M",
            "logo": "assets/logos/l.png",
            "pcc": True,
            "maybe": [3, 4],
        }
        data = {
            "title": "T",
            "lede": ["One", "Two"],
            "trunkColor": "#123",
            "split": "S",
            "trunk": [card, {"handoff": "H"}],
            "lanes": [{"id": "a", "title": "A", "hart": "X", "steps": [], "end": {"state": "open", "text": "E"}}],
            "table": {
                "headers": ["A"],
                "rows": [
                    {"years": "1", "from": 1, "to": 2, "cells": ["x"]},
                    {"years": "2", "from": 2, "to": 3, "cells": ["x"]},
                ],
                "note": "TN",
            },
        }
        text = self.real(Path("plants/index.html")).replace("<main ", '<main id="main" ', 1)
        out = portal_nojs_pages.render_lineage(text, data) or ""
        self.assertIn('<main id="main" class="lineage-page" style="--trunk:#123;--n:1;">', out)
        self.assertIn('<p class="section-note" id="lin-lede">One</p><p class="section-note" data-lede>Two</p>', out)
        self.assertIn(
            '<article class="lin-card" data-from="1" data-to="9999" data-maybe="3-4"><div class="lin-logo">'
            '<img src="../assets/logos/l.png" alt="N logo" loading="lazy"></div><div class="lin-body">'
            '<p class="under">Under PC&amp;C</p><h3 aria-level="2">N</h3>',
            out,
        )
        self.assertIn('<li class="handoff"><span>H</span></li>', out)
        self.assertIn('<a href="../briefing/index.html#industries">On HART: X</a>', out)
        self.assertIn('<p class="lane-end is-open"><b>Still here</b>E</p>', out)
        self.assertIn('<tr data-from="2" data-to="3"><th scope="row">2</th><td class="same">x</td></tr>', out)
        self.assertIn("#panel-years[hidden] { display: block !important; }", out)
        self.assertNotIn("The chart needs JavaScript", out)

    def test_lineage_without_trunk_or_table_with_merge(self) -> None:
        lane = {"steps": [{"name": "N", "years": "y", "from": 1, "to": 2, "made": "m", "wordmark": "W"}]}
        data = {
            "lede": "One",
            "lanes": [dict(lane, id="a", title="A"), dict(lane, id="b", title="B", color="#f00")],
            "merge": {"lanes": ["a", "b"], "label": "ML", "steps": []},
        }
        out = portal_nojs_pages.render_lineage(self.real(Path("railroads/index.html")), data) or ""
        self.assertIn('class="lineage-page no-trunk" style="--n:2;"', out)
        self.assertIn('<ol class="trunk" id="trunk" hidden', out)
        self.assertIn('<div class="panel-tabs" role="tablist" hidden', out)
        self.assertIn('<div class="lanes has-merge" id="lanes" data-static>', out)
        self.assertIn('style="--lane:#f00;grid-column:2;grid-row:1;"', out)
        self.assertIn('<section class="merge" aria-label="ML" style="--k:2;grid-column:1 / 3;grid-row:2;">', out)
        self.assertNotIn("display: block !important", out)

    def test_layout(self) -> None:
        data = {
            "counts": {"mapped": 3, "turnout": 2, "signal": 1},
            "image": {"path": "assets/layout/m.png", "width": 30, "height": 20},
        }
        out = portal_nojs_pages.render_layout(self.real(portal_nojs_pages.LAYOUT_REL), data) or ""
        self.assertIn(
            '<p class="muted" id="layout-meta" data-static>Digicon Master · 3 devices · 2 switches · 1 masts', out
        )
        self.assertIn('<img id="schematic" src="../assets/layout/m.png" ', out)
        self.assertIn('style="aspect-ratio: 30 / 20"', out)
        self.assertNotIn("#layout-meta { display: none; }", out)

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
            '<h2>Operations</h2><ul class="sitemap-list"><li class="is-hub"><a href="../ops/index.html">Zed', out
        )
        self.assertIn('<li><a href="../ops/b.html">Beta</a></li>', out)
        self.assertIn('<h2>More pages</h2><ul class="sitemap-list"><li><a href="../elsewhere.html">Loose', out)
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
                self.assertEqual(portal_nojs_pages.add_pages(dest), [])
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
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(portal_nojs_pages.add_pages(dest), ["articles/index.html"])
            self.assertIn(
                "WARNING: no static content for about/index.html: data/about.json cannot be read", buf.getvalue()
            )

    def test_layout_script_keeps_the_built_meta_line(self) -> None:
        js = (WWW / "js" / "layout-explorer.js").read_text(encoding="utf-8")
        self.assertIn('if (meta.hasAttribute("data-static")) return;', js)

    def test_real_pages_render_from_the_real_data(self) -> None:
        cases = [
            (portal_nojs_pages.ABOUT_REL, "data/about.json", portal_nojs_pages.render_about),
            (portal_nojs_pages.ARTICLES_REL, "data/articles.json", portal_nojs_pages.render_articles),
        ]
        cases += [(rel, d, portal_nojs_pages.render_lineage) for rel, d in portal_nojs_pages.LINEAGE.items()]
        for rel, data_rel, render in cases:
            text = self.real(rel)
            if render is portal_nojs_pages.render_lineage:
                self.assertIn(f'HARTLineage.mount("{rel.parent.as_posix()}", "{data_rel}")', text)
                self.assertRegex(text, portal_nojs_pages._LIN_NOTE)
            data = json.loads((WWW / data_rel).read_text(encoding="utf-8"))
            out = render(text, data)
            self.assertIsNotNone(out, rel)
            self.assertNotIn("Loading…", out or "", rel)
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
            '<div id="archive-grid" data-static><h3>Photos</h3><div class="gallery-masonry"><figure class="g-item">'
            '<a href="../x/a.jpg"><img src="../x/t/a.jpg" alt="A &amp; B" width="4" height="3" loading="lazy"'
            ' decoding="async"></a><figcaption><strong>A &amp; B</strong><br><span>1949 · Photos</span><br><span>C</span>'
            "<br><span>Cr</span></figcaption></figure></div></div>",
            out,
        )
        self.assertNotIn("Hidden", out)
        self.assertNotIn("<h3>Ads</h3>", out)
        self.assertLess(out.index("<h3>Session night</h3>"), out.index("<h3>Panels</h3>"))
        self.assertIn('id="fleet-view" data-static><h3>Locomotives</h3>', out)
        self.assertNotIn("Loading…", out)

    def test_photos_without_script_unhide_the_sections_and_head_each_one(self) -> None:
        out = self.photos()
        self.assertIn(".photo-cat[hidden] { display: block !important; }", out)
        self.assertIn(
            'id="cat-layout" role="tabpanel" aria-labelledby="tab-layout" hidden><noscript><h2 class="section-title" id="layout">'
            "Layout</h2></noscript>",
            out,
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

    def test_photos_jump_list_targets_the_sections(self) -> None:
        out = self.photos()
        for cat in portal_nojs_photos.SECTIONS:
            self.assertIn(f'<a href="#{cat}">', out)
            self.assertIn(f'<noscript><h2 class="section-title" id="{cat}">', out)
            self.assertEqual(out.count(f'id="{cat}"'), 1)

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
        out = portal_nojs_photos.render_roster(self.real(portal_nojs_photos.ROSTER_REL), data) or ""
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

    def test_layout_keeps_the_jump_list_and_hides_it_without_script(self) -> None:
        out = portal_nojs_pages.render_layout(self.real(portal_nojs_pages.LAYOUT_REL), {"counts": {}}) or ""
        self.assertIn('<nav class="jump" id="page-jump"', out)
        self.assertIn("#detail, #page-jump { display: none; }", out)

    def test_articles_jump_list_skips_empty_kinds_and_repeated_slugs(self) -> None:
        items = [
            {"title": "t", "href": "a.html"},
            {"kind": "Film", "title": "t", "href": "a.html"},
            {"kind": "film!", "title": "t", "href": "a.html"},
            {"kind": "!!", "title": "t", "href": "a.html"},
        ]
        out = portal_nojs_pages.render_articles(self.real(portal_nojs_pages.ARTICLES_REL), {"items": items}) or ""
        self.assertEqual(out.count('id="kind-film"'), 1)
        self.assertEqual(out.count('href="#kind-'), 1)
        self.assertNotIn("None", out)
        self.assertNotIn('id="kind-"', out)


class RealTree(unittest.TestCase):
    """The stage matches markup by pattern; these fail when the pages or nav.js move away from it."""

    def test_every_crew_page_renders_from_the_real_data(self) -> None:
        data = json.loads((WWW / "data" / "crew.json").read_text(encoding="utf-8"))
        for p in (WWW / "crew").rglob("*.html"):
            text = p.read_text(encoding="utf-8")
            if "HARTCrew.page(" in text:
                out = portal_nojs_crew.render_page(text, data)
                self.assertIsNotNone(out, p)
                self.assertNotIn("Loading…", out or "", p)

    def test_docs_shelf_has_its_loading_line(self) -> None:
        self.assertRegex((WWW / portal_nojs_crew.DOCS_REL).read_text(encoding="utf-8"), portal_nojs_crew._PUB_ROOT)
        self.assertRegex((WWW / portal_nojs_crew.DOCS_REL).read_text(encoding="utf-8"), portal_nojs_crew._PUB_NOTE)

    def test_every_page_with_chrome_has_the_empty_header_and_footer(self) -> None:
        for p in WWW.rglob("*.html"):
            # The pipeline map is a built page (ADR-036) a local preview may leave in www/; it draws its own chrome.
            if "scripts" in p.relative_to(WWW).parts or p.relative_to(WWW).as_posix() == "library/pipeline-map.html":
                continue
            text = p.read_text(encoding="utf-8")
            if "data-ops-header" in text:
                self.assertRegex(text, portal_nojs._EMPTY_HEADER, p)
                self.assertRegex(text, portal_nojs._EMPTY_FOOTER, p)
                self.assertRegex(text, portal_nojs._NAV_SRC, p)

    def test_primer_page_has_its_loading_line(self) -> None:
        self.assertRegex((WWW / portal_nojs.PRIMER_REL).read_text(encoding="utf-8"), portal_nojs._PRIMER_BODY)

    def test_brand_and_footer_match_nav_js(self) -> None:
        nav = (WWW / "js" / "nav.js").read_text(encoding="utf-8")
        self.assertIn("'index.html\">HART<span>Railroad · Neville Island</span></a>'", nav)
        self.assertIn('"HART Railroad · Neville Island"', nav)


if __name__ == "__main__":
    unittest.main()
