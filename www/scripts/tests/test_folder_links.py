"""folder_links.py: built links name a folder page by its folder."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import folder_links  # noqa: E402


class FolderLinks(unittest.TestCase):
    def test_page_links(self):
        for before, after in (
            ('<a href="../crew/index.html">', '<a href="../crew/">'),
            ('<a href="../photos/index.html#layout/x">', '<a href="../photos/#layout/x">'),
            ('<a href="index.html#learn-1">', '<a href="./#learn-1">'),
            ('<a href="/index.html">', '<a href="/">'),
            ('content="0; url=../../crew/ck1/index.html">', 'content="0; url=../../crew/ck1/">'),
            ('{ href: "crew/index.html", label: "x" }', '{ href: "crew/", label: "x" }'),
        ):
            self.assertEqual(folder_links.page_text(before), after)

    def test_left_alone(self):
        for text in (
            '<a href="https://example.org/a/index.html">',
            '<a href="crew/myindex.html">',
            'r.url !== "sitemap/index.html"',
        ):
            self.assertEqual(folder_links.page_text(text), text)

    def test_stage_skips_admin(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            for rel in ("admin/a.html", "b.html"):
                (dest / rel).parent.mkdir(exist_ok=True)
                (dest / rel).write_text('<a href="c/index.html">')
            (dest / "data").mkdir()
            (dest / "data/site.json").write_text('{"href": "crew/index.html", "src": "x/index.html"}')
            self.assertEqual(folder_links.stage(dest), 2)
            self.assertEqual((dest / "admin/a.html").read_text(), '<a href="c/index.html">')
            self.assertEqual((dest / "data/site.json").read_text(), '{"href": "crew/", "src": "x/index.html"}')


if __name__ == "__main__":
    unittest.main()
