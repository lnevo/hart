"""portal_nojs_crew.py and portal_nojs_photos.py (stage 7b): the crew pages and the publications shelf on a fixture
tree (the crew pages are drawn by js/crew.js under node)."""

import contextlib
import io
import json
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
import portal_nojs_shared  # noqa: E402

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


def render(text: str, data: dict) -> str | None:
    """The built page crew/x/index.html with its content filled in, or None when the stage left it alone."""
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        page = dest / "crew" / "x" / "index.html"
        page.parent.mkdir(parents=True)
        page.write_text(text, encoding="utf-8")
        (dest / "data").mkdir()
        (dest / "data" / "crew.json").write_text(json.dumps(data), encoding="utf-8")
        done = portal_nojs_crew.add_crew_pages(dest, portal_nojs_shared.draw(dest, portal_nojs_crew.crew_pages(dest)))
        return page.read_text(encoding="utf-8") if done else None


def shelf(data: dict | None) -> tuple[bool, str, str]:
    """add_shelf on the real shelf page with this publications.json: its answer, the built page and what it printed."""
    rel = portal_nojs_photos.DOCS_REL
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        (dest / "docs").mkdir()
        (dest / "data").mkdir()
        (dest / rel).write_text((hartlib.root.REPO_ROOT / "www" / rel).read_text(encoding="utf-8"), encoding="utf-8")
        if data is not None:
            (dest / "data" / "publications.json").write_text(json.dumps(data), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            done = portal_nojs_photos.add_shelf(dest, portal_nojs_shared.draw(dest, [rel.as_posix()]))
        return done, (dest / rel).read_text(encoding="utf-8"), out.getvalue()


class CrewPages(unittest.TestCase):
    def sheet(self, pid: str) -> str:
        out = render(crew_page("sheet", pid), CREW)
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

    def test_steps_wait_for_the_script(self) -> None:
        self.assertIn('data-step="0" data-static disabled>', self.sheet("full"))

    def test_page_without_its_data_is_left_alone_with_a_warning(self) -> None:
        for kind, pid, data in (("sheet", "nope", CREW), ("map", "east", CREW), ("tt23", "", {"colors": []})):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertIsNone(render(crew_page(kind, pid), data))
            self.assertIn("WARNING: no static content for crew/x/index.html", out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertIsNone(render("<p>no call</p>", CREW))
        self.assertEqual(out.getvalue(), "")  # not a crew page: nothing to say

    def test_shelf_without_its_data(self) -> None:
        done, _page, said = shelf(None)
        self.assertFalse(done)
        self.assertIn("publications.json is missing", said)
        done, page, _said = shelf({"groups": [{"id": "g", "label": "G"}], "items": [{"group": "g", "revision": 3}]})
        self.assertTrue(done)  # a numeric revision is fine
        self.assertIn('<li><a href="#g">G</a></li>', page)
        self.assertIn("<small>Rev 3</small>", page)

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
        out = shelf(data)[1]
        self.assertIn('<p class="pub-no">SM-01<small>Rev 19</small></p>', out)
        self.assertIn('href="../a%20b.pdf" aria-label="Download PDF Schematic">Download PDF</a>', out)
        self.assertNotIn("x.docx", out)
        self.assertIn('href="../crew/maps/index.html#print" aria-label="Print Schematic">Print</a>', out)
        self.assertNotIn("undefined", out)


class Esc(unittest.TestCase):
    def test_matches_nav_js_four_characters(self):
        self.assertEqual(portal_nojs_shared.esc("""a&b<c>d"e'f"""), "a&amp;b&lt;c&gt;d&quot;e'f")
        self.assertEqual(portal_nojs_shared.esc(None), "")
        self.assertEqual(portal_nojs_shared.esc(7), "7")

    def test_every_builder_shares_one_esc(self):
        import portal_nojs
        import portal_nojs_library
        import portal_nojs_pages
        import portal_nojs_wiring

        for mod in (portal_nojs, portal_nojs_library, portal_nojs_pages, portal_nojs_photos, portal_nojs_wiring):
            self.assertIs(mod.esc, portal_nojs_shared.esc, mod.__name__)


if __name__ == "__main__":
    unittest.main()
