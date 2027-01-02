"""Tests for the Crew Call build stage (archive/history/wiki/projects/session-host.md)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import portal_sessions  # noqa: E402
from portal_common import PortalBuildError  # noqa: E402


def _repo(root: Path, *, app: bool = True) -> Path:
    if app:
        for rel, text in {
            "public/api.php": "<?php",
            "public/index.html": "<html><head><title>app</title></head></html>",
            "public/config.json": '{"name": "default"}',
            "public/theme.css": "default",
            "lib/api.php": "<?php",
            "bin/crewcall.php": "<?php",
        }.items():
            f = root / "external/crew-call" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
    overlay = root / "ops/crew-call"
    overlay.mkdir(parents=True)
    (overlay / "config.json").write_text('{"name": "HART"}')
    (overlay / "theme.css").write_text("hart")
    (overlay / "README.md").write_text("not served")
    return root


class SessionsStage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.dest = self.root / "dist"
        (self.dest / "sessions").mkdir(parents=True)
        (self.dest / "sessions" / "index.html").write_text("old stub")

    def test_overlay_is_laid_over_the_app(self):
        self.assertTrue(portal_sessions.sessions_stage(self.dest, _repo(self.root / "r"), strict=True))
        out = self.dest / "sessions"
        self.assertIn("<title>app</title>", (out / "index.html").read_text())
        self.assertEqual((out / "config.json").read_text(), '{"name": "HART"}')
        self.assertEqual((out / "theme.css").read_text(), "hart")
        self.assertFalse((out / "README.md").exists())

    def test_every_page_loads_the_site_theme_first(self):
        portal_sessions.sessions_stage(self.dest, _repo(self.root / "r"), strict=True)
        head = (self.dest / "sessions/index.html").read_text().split("</head>")[0]
        self.assertTrue(head.startswith('<html><head>\n  <script src="/js/theme.js"></script>'), head)

    def test_php_code_goes_to_app_folder_not_beside_the_pages(self):
        portal_sessions.sessions_stage(self.dest, _repo(self.root / "r"), strict=True)
        self.assertTrue((self.dest / "sessions/_app/lib/api.php").is_file())
        self.assertTrue((self.dest / "sessions/_app/bin/crewcall.php").is_file())
        self.assertFalse((self.dest / "sessions/lib").exists())

    def test_deploy_build_stops_without_the_submodule(self):
        with self.assertRaises(PortalBuildError):
            portal_sessions.sessions_stage(self.dest, _repo(self.root / "r", app=False), strict=True)

    def test_local_build_skips_without_the_submodule(self):
        self.assertFalse(portal_sessions.sessions_stage(self.dest, _repo(self.root / "r", app=False), strict=False))
        self.assertFalse((self.dest / "sessions").exists())


if __name__ == "__main__":
    unittest.main()
