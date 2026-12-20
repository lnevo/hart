"""Expand popup (lane T12 of wiki/projects/headquarters.md): each expand button names an element that is on its page."""

import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ADMIN = hartlib.root.REPO_ROOT / "www" / "admin"
PAGES = {"index.html": "/admin/"}


class ExpandPopup(unittest.TestCase):
    def test_each_button_targets_an_element_on_its_page(self):
        for page, url in PAGES.items():
            html = (ADMIN / page).read_text(encoding="utf-8")
            self.assertIn('src="/admin/expand-popup.js"', html, page)
            hosts = re.findall(r'data-expand="([^"]+)"', html)
            self.assertTrue(hosts, page)
            for host in hosts:
                path, _, target = host.partition("#")
                self.assertEqual(path, url, host)
                self.assertTrue(target, host)
                self.assertEqual(len(re.findall(rf'\bid="{re.escape(target)}"', html)), 1, host)

    def test_three_buttons_and_the_gantt_heading_link(self):
        home = (ADMIN / "index.html").read_text(encoding="utf-8")
        signals = (ADMIN / "signals/index.html").read_text(encoding="utf-8")
        self.assertEqual(home.count("data-expand="), 3)
        self.assertIn('id="sig-sup" aria-label="Signal supervisor timetable" data-expand="/admin/#sig-sup"', home)
        self.assertNotIn("data-expand", signals)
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
