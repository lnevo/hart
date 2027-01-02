"""build_lighting_page.py: the page starts at the plan's first numbered section and carries its revision. Needs
markdown; skipped without it."""

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
HAVE = importlib.util.find_spec("markdown") is not None
if HAVE:
    import build_lighting_page as lighting

PLAN = "# Plan (Rev. 3, 21 Dec 2026)\n\nNotes on the source PDF.\n\n## 1. Summary\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"


@unittest.skipUnless(HAVE, "markdown not installed")
class Lighting(unittest.TestCase):
    def test_the_page_drops_the_source_notes_and_keeps_the_tables(self) -> None:
        got = lighting.data(PLAN)
        self.assertNotIn("Notes on the source PDF.", got["body"])
        self.assertIn('<h2 id="1-summary" tabindex="-1">1. Summary</h2>', got["body"])
        self.assertIn(("1-summary", "Summary"), got["contents"])
        self.assertIn("<td>1</td>", got["body"])
        self.assertEqual(got["note"], "Rev. 3, 21 Dec 2026. Planned, not yet built.")

    def test_a_plan_without_a_numbered_section_stops_the_build(self) -> None:
        with self.assertRaises(lighting.LightingPageError):
            lighting.plan_body("# Plan\n\nNo sections.\n")

    def test_the_repo_plan_renders(self) -> None:
        html = lighting.data(lighting.PLAN.read_text(encoding="utf-8"))["body"]
        self.assertIn("hart/lighting/lower/all", html)
        self.assertNotIn("PCV", html)


if __name__ == "__main__":
    unittest.main()
