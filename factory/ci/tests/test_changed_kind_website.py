"""changed_kind.py keeps printing a "full: ..." verdict for a website change, the one factory/ship.py builds the portal on."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/ci")
import changed_kind


class WebsiteVerdict(unittest.TestCase):
    def test_a_website_change_is_still_a_full_verdict_so_make_ready_builds_the_portal(self) -> None:
        for paths in (["www/index.html"], ["www/index.html", "wiki/a.md"], ["www/data/crew.json"]):
            with self.subTest(paths=paths):
                verdict = changed_kind.verdict(paths)
                self.assertEqual("full", verdict.kind)
                self.assertTrue(verdict.line.startswith("full"), verdict.line)


if __name__ == "__main__":
    unittest.main()
