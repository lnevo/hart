"""check_agent_docs.py's skill word limit, the ax card's skills_over_1000_words (wiki/report-cards.md)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit", "factory/agent")
import check_agent_docs as C  # noqa: E402
import report_cards_v2_measures as card_measures  # noqa: E402

FRONT = "---\nname: demo\ndescription: Use when testing.\n---\n"


class LongSkillsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def skill(self, rel: str, words: int) -> str:
        path = self.root / rel
        path.parent.mkdir(parents=True)
        # why: words() splits the whole file, so the frontmatter counts here as it does on the card
        body = " ".join(["word"] * (words - len(FRONT.split())))
        path.write_text(FRONT + body + "\n", encoding="utf-8")
        self.assertEqual(C.skill_words(path), words)
        return rel

    def test_a_skill_at_the_limit_passes(self) -> None:
        rel = self.skill(".claude/skills/demo/SKILL.md", C.MAX_SKILL_WORDS)
        self.assertEqual(C.long_skills([rel], self.root), [])

    def test_a_skill_over_the_limit_fails_naming_it_its_count_and_the_way_out(self) -> None:
        rel = self.skill(".claude/skills/demo/SKILL.md", C.MAX_SKILL_WORDS + 1)
        got = C.long_skills([rel], self.root)
        self.assertEqual(len(got), 1)
        self.assertIn(".claude/skills/demo/SKILL.md: 1001 words, over 1000", got[0])
        self.assertIn("reference file beside it", got[0])

    def test_a_nested_folder_skill_is_left_to_nested_skills(self) -> None:
        rel = self.skill("tools/.claude/skills/demo/SKILL.md", C.MAX_SKILL_WORDS + 50)
        self.assertEqual(C.long_skills([rel], self.root), [])
        self.assertEqual(len(C.nested_skills([rel])), 1)

    def test_a_reference_file_beside_a_skill_is_not_counted(self) -> None:
        rel = self.skill(".claude/skills/demo/portal.md", C.MAX_SKILL_WORDS + 50)
        self.assertEqual(C.long_skills([rel], self.root), [])

    def test_a_missing_skill_fails_closed(self) -> None:
        with self.assertRaises(C.AgentDocsError):
            C.long_skills([".claude/skills/gone/SKILL.md"], self.root)


class SameCountAsTheCardTests(unittest.TestCase):
    def test_every_skill_counts_as_the_card_counts_it(self) -> None:
        for path in sorted((C.ROOT / ".claude/skills").glob("*/SKILL.md")):
            self.assertEqual(C.skill_words(path), card_measures.words(path), path)


if __name__ == "__main__":
    unittest.main()
