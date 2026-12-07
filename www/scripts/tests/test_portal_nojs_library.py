import json
import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import portal_nojs_crew  # noqa: E402
import portal_nojs_library as lib  # noqa: E402
import portal_nojs_pages  # noqa: E402

WWW = hartlib.root.REPO_ROOT / "www"

HEAD = {
    "id": "Mast 2L T",
    "mast": "Mast 2L",
    "node": "C4",
    "level": 1,
    "compare": {"cases": 2, "match": 1, "less_restrictive": 1, "more_cautious": 0},
    "differences": [{"text": "LCOS lights Clear where JMRI shows Approach."}],
    "routes": [
        {
            "dest": "Mast 6R",
            "dropped": False,
            "jmri": {"next_clear": {"head": "Approach", "aspect": "Diverging Clear"}, "next_stop": None},
            "lcos": {"next_clear": "Clear", "next_stop": None},
        },
        {
            "dest": "Bumper W-1",
            "dropped": False,
            "jmri": {"next_clear": None, "next_stop": {"head": "Stop", "aspect": "Stop"}},
            "lcos": {"next_clear": None, "next_stop": "Stop"},
        },
    ],
}
DATA = {
    "snapshot": {"date": "2026-12-02"},
    "heads": [HEAD],
    "nodes": [
        {
            "id": "C4",
            "level": 1,
            "level_name": "Staging",
            "masts": ["Mast 2L"],
            "compare": {"cases": 2, "match": 1, "less_restrictive": 1, "more_cautious": 0},
        }
    ],
    "masts": [
        {
            "mast": "Mast 2L",
            "type": "one-searchlight",
            "facing": "Track Main West",
            "protects": "OS Switch 1",
            "heads": ["Mast 2L T"],
            "all": [
                {
                    "dest": "Mast 6R",
                    "turnouts": [{"name": "Switch 1", "need": "R"}],
                    "lamps": {"T": {"next_clear": "Clear", "next_stop": None}},
                    "lcos": {"T": {"next_clear": "Clear", "next_stop": None}},
                }
            ],
        }
    ],
}
HEAD["role"] = "T"
HEAD["signal"] = {
    "type": "STOP/APPROACH/CLEAR",
    "map": {"Stop": {"lamp": "red", "port": "A", "pin": "C4-OU4-1"}},
    "pinned_red": False,
}
HEAD["ports"] = {"from": "plan", "signal": 5, "uid": 37, "packed": 437, "A": {"port": 24, "pin": "C4-OU4-1"}}
HEAD["lcos"] = {
    "turnouts": [{"name": "Switch 1", "clear": "R", "otherwise": "Stop"}],
    "unchecked": [],
    "blocks": [{"sensor": "BS Switch 1", "set": "Stop"}],
}

DIFF_PAGE = (
    '<main id="main"><h1>T</h1><p class="lede">x <span id="lcd-src"></span></p>'
    '<noscript><p class="lcd-empty">This page needs JavaScript.</p></noscript>\n'
    '<div class="lcd-figs" id="lcd-figs"></div><h2>LCOS beyond JMRI</h2><p id="lcd-lessnote">Loading…</p>'
    '<div id="lcd-less"></div><div id="lcd-more"></div></main>'
)
SHEETS_PAGE = (
    '<main id="main"><h1>T</h1><p><span id="lcs-wired"></span> <span id="lcs-snap"></span></p>'
    '<noscript><p class="lcs-empty">This page needs JavaScript.</p></noscript><div id="lcs-body"></div></main>'
)


def ids(text: str) -> list[str]:
    return re.findall(r'\bid="([^"]+)"', text)


class LcosPages(unittest.TestCase):
    def test_differing_keeps_only_the_lamps_that_differ(self) -> None:
        rows = lib.differing(HEAD)
        self.assertEqual([(r["dest"], r["f"]) for r in rows], [("Mast 6R", "p")])

    def test_differences_page_has_its_cards_and_no_second_h1(self) -> None:
        out = lib.render_differences(DIFF_PAGE, DATA)
        self.assertIsNotNone(out)
        self.assertNotIn("needs JavaScript", out)
        self.assertEqual(out.count("<h1"), 1)
        self.assertIn("lcos-sheets.html#C4%7CMast%202L%7CMast%202L%20T", out)
        self.assertIn("less restrictive", out)
        self.assertIn("From the signal twin's stored run of 2026-12-02.", out)
        self.assertEqual(len(ids(out)), len(set(ids(out))))

    def test_sheets_page_lists_each_mast_and_head(self) -> None:
        out = lib.render_sheets(SHEETS_PAGE, DATA)
        self.assertIsNotNone(out)
        self.assertNotIn("needs JavaScript", out)
        for want in ("Node C4", "Mast 2L", "Switch 1 R", "BS Switch 1 Stop", "of 2026-12-02", "plan, not wired yet"):
            self.assertIn(want, out)
        self.assertEqual(len(ids(out)), len(set(ids(out))))

    def test_a_page_whose_skeleton_moved_is_left_alone(self) -> None:
        self.assertIsNone(lib.render_differences("<main></main>", DATA))
        self.assertIsNone(lib.render_sheets("<main></main>", DATA))
        self.assertIsNone(lib.render_guide("<main></main>", "# T"))

    def test_guide_markdown_has_no_h1_and_prefixed_ids(self) -> None:
        md = "# Title\n\n## How to use it\n\nText with **bold** and `code` & <b>.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n- one\n  more\n- two\n"
        out = lib.md_to_html(md)
        self.assertNotIn("<h1", out)
        self.assertIn('<h2 id="md-how-to-use-it">How to use it</h2>', out)
        self.assertIn("<strong>bold</strong> and <code>code</code> &amp; &lt;b&gt;.", out)
        self.assertIn("<th>A</th>", out)
        self.assertIn("<li>one more</li>", out)

    def test_guide_page_is_filled_once(self) -> None:
        page = '<main><div class="feature-body walk-body" id="walk-body"><p>Loading the walkthrough&hellip;</p></div></main>'
        once = lib.render_guide(page, "## A\n\nText.\n")
        self.assertIn("<p>Text.</p>", once)
        self.assertIsNone(lib.render_guide(once, "## A\n\nText.\n"))

    def test_real_guide_converts(self) -> None:
        out = lib.md_to_html((WWW / "library/opspro-showcase-guide.md").read_text(encoding="utf-8"))
        self.assertGreater(out.count("<h3"), 40)
        self.assertEqual(len(ids(out)), len(set(ids(out))))


class LayoutAndMaps(unittest.TestCase):
    def test_layout_summary_counts_distinct_names(self) -> None:
        items = [
            {"kind": "turnout", "publicName": "Switch 23", "cp": "East End"},
            {"kind": "turnout", "publicName": "Switch 23", "cp": "East End"},
            {"kind": "signal", "publicName": "Mast 24L", "cp": "East End"},
            {"kind": "signal", "publicName": "Mast A84", "cp": ""},
        ]
        out = portal_nojs_pages.layout_summary(items, "../")
        self.assertIn('<th scope="row">East End</th><td>1</td><td>1</td>', out)
        self.assertIn("No control point", out)
        self.assertIn("../crew/maps/schematic/system-schematic.svg", out)

    def test_map_pages_carry_the_lede_crew_js_writes(self) -> None:
        data = json.loads((WWW / "data/crew.json").read_text(encoding="utf-8"))
        for m in data["maps"]:
            for archive in (False, True):
                page = WWW / "crew/maps" / ("archive/" if archive else "") / m["id"] / "index.html"
                text = page.read_text(encoding="utf-8")
                found = re.search(r'id="page-lede">([^<]*)<', text)
                assert found is not None
                lede = found.group(1)
                self.assertEqual(lede.replace("&amp;", "&"), portal_nojs_crew.map_lede(m, archive), page.as_posix())

    def test_crew_js_and_python_write_the_same_lede(self) -> None:
        js = (WWW / "js/crew.js").read_text(encoding="utf-8")
        self.assertIn("A crew lines a route by the switch numbers on it (${sw}) and the track names.", js)
        self.assertIn(
            "This is the earlier drawing, kept for reference; at the layout use the current ${m.title} map.", js
        )
        src = Path(portal_nojs_crew.__file__).read_text(encoding="utf-8")
        self.assertIn("A crew lines a route by the switch numbers on it ({sw}) and the track names.", src)


if __name__ == "__main__":
    unittest.main()
