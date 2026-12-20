"""Expand popup and section views: lane T12 of wiki/projects/headquarters.md."""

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
        self.assertIn('<h2><a href="/admin/super/#lanes">Lanes by project</a></h2>', home)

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
            "frame.hidden = true",
        ):
            self.assertIn(needle, js)

    def test_a_frame_that_cannot_show_the_view_is_hidden_with_a_message(self):
        # why: the frame covers the "Loading" message, so both failure paths must go through fail(), which hides the frame
        js = (ADMIN / "expand-popup.js").read_text(encoding="utf-8")
        self.assertIn('fail("Section not found.");', js)
        self.assertRegex(js, r'catch \(err\) \{ fail\("[^"]+", true\); return; \}')
        self.assertRegex(js, r"function fail\(text, probe\) \{[^}]*?frame\.hidden = true;")
        self.assertNotRegex(js, r"catch \(err\) \{ wait\.textContent")

    def test_a_failed_frame_reports_the_server_answer(self):
        js = (ADMIN / "expand-popup.js").read_text(encoding="utf-8")
        for needle in ('redirect: "manual"', "x-frame-options", "content-security-policy"):
            self.assertIn(needle, js)

    def test_the_duty_board_window_takes_the_card_size(self):
        home = (ADMIN / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("width=1400,height=800", home)
        self.assertNotIn("+ 32", home.split("led-pop")[1][:900])
        self.assertIn('getElementById("duty-board").getBoundingClientRect()', home)

    def test_the_pop_view_sizes_its_own_window_from_its_content(self):
        home = (ADMIN / "index.html").read_text(encoding="utf-8")
        body = home.split("function fitPopWindow()")[1][:900]
        for needle in (
            "board.scrollWidth",
            "board.scrollHeight",
            "outerWidth - window.innerWidth",
            "outerHeight - window.innerHeight",
            "window.resizeTo(",
            "screen.availWidth",
            "screen.availHeight",
        ):
            self.assertIn(needle, body)
        self.assertIn("if (popped) fitPopWindow();", home)


if __name__ == "__main__":
    unittest.main()
