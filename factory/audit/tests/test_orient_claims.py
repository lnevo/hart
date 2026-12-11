from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo")
import orient_claims as OC  # noqa: E402

PAGE = "# Demo\n\nStatus: active\n\nText.\n"
BRANCH = "agent/claude/demo"


class OrientClaimsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.top = Path(self.tmp.name)
        (self.top / OC.PROJECTS).mkdir(parents=True)
        self.page = self.top / OC.PROJECTS / "demo.md"
        self.page.write_text(PAGE, encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_a_page_is_found_by_name_or_refused(self) -> None:
        self.assertEqual(OC.resolve_page("demo", self.top, str(self.top)), self.page.resolve())
        for bad in ("", "missing", "../demo.md"):
            with self.assertRaises(OC.OrientError):
                OC.resolve_page(bad, self.top, str(self.top))

    def test_claim_then_unclaim_leaves_the_page_as_it_was(self) -> None:
        said = OC.claim(self.page, BRANCH, self.top, datetime(2026, 1, 2, 3, 4))
        self.assertIn(f"Claimed: {BRANCH}, {self.top}, since 2026-01-02 03:04", said)
        self.assertIn("already claimed", OC.claim(self.page, BRANCH, self.top, datetime(2026, 1, 2, 3, 4)))
        OC.unclaim(self.page, BRANCH)
        self.assertEqual(self.page.read_text(encoding="utf-8"), PAGE)
        with self.assertRaises(OC.OrientError):
            OC.unclaim(self.page, BRANCH)

    def test_a_dashboard_link_missing_from_the_scores_is_listed(self) -> None:
        (self.top / OC.SCORES).parent.mkdir(parents=True)
        (self.top / OC.SCORES).write_text('{"dashboards": [{"link": "https://claude.ai/artifact/a1"}]}')
        text = PAGE.replace("Text.", "Dashboard: https://claude.ai/artifact/a1 https://claude.ai/artifact/b2")
        self.page.write_text(text, encoding="utf-8")
        got = OC.unlisted_dashboards(self.top)
        self.assertEqual(len(got), 1)
        self.assertIn("artifact/b2", got[0])


if __name__ == "__main__":
    unittest.main()
