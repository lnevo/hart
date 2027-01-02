"""portal_nojs_photos.py (stage 7b): the publications shelf on a fixture tree, and the escaper the builders share."""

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
import portal_nojs_photos  # noqa: E402
import portal_nojs_shared  # noqa: E402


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


class Shelf(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
