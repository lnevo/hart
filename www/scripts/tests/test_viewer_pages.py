"""The archive, gallery and wiring viewers (js/archive.js, js/gallery.js, js/wiring.js) and the parts the photo
viewers share (js/photo-viewer.js) in a stub page: runs each *_view_test.js photo_viewer_test.js filters_test.js (the admin filters), admin_missing_keys_test.js (the admin pages on older and wrong-typed data), admin_who_doing_test.js (who is doing what on the home page), admin_super_who_test.js (the same on the Superintendent page) and one_theme_pref_test.js (one light/dark pref site-wide) with node;
skipped when node is missing."""

import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).parent


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ViewerPages(unittest.TestCase):
    def run_js(self, name: str) -> None:
        r = subprocess.run(["node", str(HERE / name)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_archive(self) -> None:
        self.run_js("archive_view_test.js")

    def test_gallery(self) -> None:
        self.run_js("gallery_view_test.js")

    def test_photo_viewer(self) -> None:
        self.run_js("photo_viewer_test.js")

    def test_wiring(self) -> None:
        self.run_js("wiring_view_test.js")

    def test_one_theme_pref(self) -> None:
        self.run_js("one_theme_pref_test.js")

    def test_admin_filters(self) -> None:
        self.run_js("filters_test.js")

    def test_admin_missing_keys(self) -> None:
        self.run_js("admin_missing_keys_test.js")

    def test_admin_who_doing(self) -> None:
        self.run_js("admin_who_doing_test.js")

    def test_admin_super_who(self) -> None:
        self.run_js("admin_super_who_test.js")


if __name__ == "__main__":
    unittest.main()
