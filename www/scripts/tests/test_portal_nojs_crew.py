"""portal_nojs_crew.py and portal_nojs_photos.py (stage 7b): the crew pages and the publications shelf on a fixture
tree, and the chip ink rule against js/crew.js and the real pages."""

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
import portal_nojs_crew  # noqa: E402
import portal_nojs_photos  # noqa: E402

WWW = hartlib.root.REPO_ROOT / "www"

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
                self.assertFalse(portal_nojs_photos.add_shelf(dest))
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
            self.assertTrue(portal_nojs_photos.add_shelf(dest))  # a numeric revision is fine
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
        out = portal_nojs_photos.shelf_html(data, "../")
        self.assertIn('<p class="pub-no">SM-01<small>Rev 19</small></p>', out)
        self.assertIn('href="../a%20b.pdf">Download PDF</a>', out)
        self.assertNotIn("x.docx", out)
        self.assertNotIn("#print", out)
        self.assertNotIn("None", out)


class Esc(unittest.TestCase):
    """esc() is HARTOps.esc in js/nav.js: & < > and the double quote, not the single quote; one copy for every builder."""

    def test_four_characters(self):
        self.assertEqual(portal_nojs_crew.esc("""a&b<c>d"e'f"""), "a&amp;b&lt;c&gt;d&quot;e'f")
        self.assertEqual(portal_nojs_crew.esc(None), "")
        self.assertEqual(portal_nojs_crew.esc(7), "7")

    def test_one_definition(self):
        import portal_nojs
        import portal_nojs_library
        import portal_nojs_pages
        import portal_nojs_wiring

        for mod in (portal_nojs, portal_nojs_library, portal_nojs_pages, portal_nojs_photos, portal_nojs_wiring):
            self.assertIs(mod.esc, portal_nojs_crew.esc, mod.__name__)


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


if __name__ == "__main__":
    unittest.main()
