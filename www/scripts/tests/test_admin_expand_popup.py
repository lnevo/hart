"""Expand popup and section views (lane T12 of wiki/projects/headquarters.md): each expand button opens a ?view= URL
that names a data-view section on the page it points at."""

import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ADMIN = hartlib.root.REPO_ROOT / "www" / "admin"
PAGES = {"/admin/": "index.html", "/admin/signals/": "signals/index.html"}


class ExpandPopup(unittest.TestCase):
    def test_each_button_opens_a_view_the_target_page_defines(self):
        home = (ADMIN / "index.html").read_text(encoding="utf-8")
        urls = re.findall(r'data-expand="([^"]+)"', home)
        self.assertEqual(len(urls), 3)
        for url in urls:
            path, _, query = url.partition("?view=")
            self.assertIn(path, PAGES, url)
            page = (ADMIN / PAGES[path]).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(rf'data-view="{re.escape(query)}"', page)), 1, url)
            self.assertIn('src="/admin/expand-popup.js"', page, url)

    def test_the_gantt_heading_link(self):
        home = (ADMIN / "index.html").read_text(encoding="utf-8")
        self.assertIn('<h2><a href="/status/work/#lanes">Lanes by project</a></h2>', home)

    def test_script_keeps_the_dialog_rules(self):
        js = (ADMIN / "expand-popup.js").read_text(encoding="utf-8")
        for needle in (
            "showModal",
            "aria-modal",
            "aria-labelledby",
            "Open in new tab",
            '"Escape"',
            "e.target === dlg",
            "opener.focus",
        ):
            self.assertIn(needle, js)


if __name__ == "__main__":
    unittest.main()
