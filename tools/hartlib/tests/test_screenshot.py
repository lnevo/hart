from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir())
SPEC = importlib.util.spec_from_file_location("hart_screenshot_test", ROOT / "tools/hartlib/src/hartlib/screenshot.py")
assert SPEC and SPEC.loader
SCREENSHOT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCREENSHOT)


class WwwPage(unittest.TestCase):
    def test_a_www_page_is_built_with_prepare_site_first(self) -> None:
        calls: list[list[str]] = []

        def run(cmd: list[str], **_: object) -> None:
            calls.append([str(c) for c in cmd])

        with tempfile.TemporaryDirectory() as out:
            argv = ["screenshot.py", "www/index.html", "--out", out]
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(SCREENSHOT, "find_chrome", return_value="chrome"),
                mock.patch.object(SCREENSHOT.subprocess, "run", side_effect=run),
                mock.patch("sys.stderr"),
            ):
                self.assertEqual(SCREENSHOT.main(), 1)
        build = calls[0]
        self.assertEqual(build[1], str(ROOT / "www/scripts/prepare_site.py"))
        self.assertTrue(Path(build[1]).is_file())
        self.assertEqual([c[0] for c in calls[1:]], ["chrome", "chrome"])
        self.assertTrue(calls[1][-1].endswith("/index.html"))


if __name__ == "__main__":
    unittest.main()
