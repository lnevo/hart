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
import portal_nojs_shared  # noqa: E402
import portal_nojs_library as lib  # noqa: E402
from portal_common import page_source  # noqa: E402

HEAD = {
    "id": "1L",
    "mast": "Mast 1L",
    "node": "C4",
    "level": 1,
    "compare": {"cases": 2, "match": 1, "less_restrictive": 1, "more_cautious": 0},
    "differences": [],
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


def drawn(files: dict[str, str], pages: list[str], md: str | None = None) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        for rel, text in files.items():
            (Path(tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel).write_text(text, encoding="utf-8")
        return portal_nojs_shared.draw(Path(tmp), pages, md)


class LcosPages(unittest.TestCase):
    def test_differences_list_only_the_lamps_that_differ(self) -> None:
        rel = lib.DIFF_REL.as_posix()
        data = {"snapshot": {"date": "1 May"}, "nodes": [{"level": 1, "level_name": "Lower"}], "heads": [HEAD]}
        # the Astro layout adds nav.js to the built page, ahead of the page's own scripts
        page = '<script src="../js/nav.js"></script>' + page_source(rel).read_text(encoding="utf-8")
        out = lib.render_differences(page, drawn({rel: page, lib.DATA_REL: json.dumps(data)}, [rel])[rel]) or ""
        static = out[out.index("<noscript><style>.lcd-js") : out.index('<div class="lcd-js">')]
        self.assertIn("<b>To 6R</b>", static)
        self.assertIn('<tr class="p">', static)
        self.assertNotIn("Bumper", static)
        self.assertIn('<span id="lcd-src">From the signal twin\'s stored run of 1 May.</span>', out)

    def test_a_page_whose_skeleton_moved_is_left_alone(self) -> None:
        self.assertIsNone(lib.render_differences("<main></main>", {}))
        self.assertIsNone(lib.render_guide("<main></main>", "# T"))

    def test_guide_markdown_has_no_h1_and_prefixed_ids(self) -> None:
        md = "# Title\n\n## How to use it\n\nText with **bold** and `code` & <b>.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n- one\n  more\n- two\n"
        out = drawn({"g.md": md}, [], "g.md")["g.md"]["html"]["md"]
        self.assertNotIn("<h1", out)
        self.assertIn('<h2 id="md-how-to-use-it">How to use it</h2>', out)
        self.assertIn("<strong>bold</strong> and <code>code</code> &amp; &lt;b&gt;.", out)
        self.assertIn("<th>A</th>", out)
        self.assertIn("<li>one more</li>", out)

    def test_guide_page_is_filled_once(self) -> None:
        page = '<main><div class="walk-body" id="walk-body"><p>Loading the walkthrough&hellip;</p></div></main>'
        once = lib.render_guide(page, "<p>Text.</p>")
        self.assertIn("<p>Text.</p>", once)
        self.assertIsNone(lib.render_guide(once, "<p>Text.</p>"))


if __name__ == "__main__":
    unittest.main()
