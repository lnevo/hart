import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import portal_nojs_library as lib  # noqa: E402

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
        page = '<main><div class="walk-body" id="walk-body"><p>Loading the walkthrough&hellip;</p></div></main>'
        once = lib.render_guide(page, "## A\n\nText.\n")
        self.assertIn("<p>Text.</p>", once)
        self.assertIsNone(lib.render_guide(once, "## A\n\nText.\n"))


if __name__ == "__main__":
    unittest.main()
