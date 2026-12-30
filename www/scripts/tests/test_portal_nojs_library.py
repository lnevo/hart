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

WWW = hartlib.root.REPO_ROOT / "www"

HEAD = {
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


class LcosPages(unittest.TestCase):
    def test_differing_keeps_only_the_lamps_that_differ(self) -> None:
        rows = lib.differing(HEAD)
        self.assertEqual([(r["dest"], r["f"]) for r in rows], [("Mast 6R", "p")])

    def test_a_page_whose_skeleton_moved_is_left_alone(self) -> None:
        self.assertIsNone(lib.render_differences("<main></main>", {}))
        self.assertIsNone(lib.render_sheets("<main></main>", {}))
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


class LayoutAndMaps(unittest.TestCase):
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
