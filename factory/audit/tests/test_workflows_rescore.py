"""The rescore workflow is gone (D1224-86e7); report cards are not scored, and no agent writes a point (R64): wiki/report-cards.md."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".claude/workflows").is_dir())


class Rescore(unittest.TestCase):
    def test_no_agent_judges_a_card_and_record_writes_every_point(self) -> None:
        # why: R64 names this test; with scoring off no workflow lets an agent write or judge a point at all
        flows = sorted(p.name for p in (ROOT / ".claude/workflows").iterdir())
        self.assertNotIn("rescore.js", flows)
        self.assertEqual([], [n for n in flows if "rescore" in n])

    def test_no_workflow_or_skill_runs_a_scoring_command(self) -> None:
        for folder in (".claude/workflows", ".claude/skills"):
            for path in (ROOT / folder).rglob("*"):
                if path.is_file() and path.suffix in (".js", ".md"):
                    with self.subTest(path=str(path.relative_to(ROOT))):
                        text = path.read_text(encoding="utf-8")
                        self.assertNotIn("report_cards_v2.py record", text)
                        self.assertNotIn("report_cards_gate", text)


if __name__ == "__main__":
    unittest.main()
