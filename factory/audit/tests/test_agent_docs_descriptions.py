from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
import check_agent_docs as DOCS  # noqa: E402
import ratchet_base  # noqa: E402

REL = ".claude/skills/demo/SKILL.md"


def skill(words: int) -> str:
    return "---\nname: demo\ndescription: " + " ".join(["w"] * words) + "\n---\nbody\n"


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


class DescriptionLimit(unittest.TestCase):
    def test_reads_a_folded_description(self) -> None:
        text = "---\nname: x\ndescription: one two\n  three four\nmodel: opus\n---\nbody\n"
        self.assertEqual(DOCS.description(text), "one two three four")
        self.assertIsNone(DOCS.description("no frontmatter"))
        self.assertIsNone(DOCS.description(None))

    def test_a_changed_long_description_fails(self) -> None:
        long = " ".join(["w"] * (DOCS.MAX_DESCRIPTION_WORDS + 1))
        found = DOCS.long_description(REL, long, "short")
        self.assertEqual(len(found), 1)
        self.assertIn(f"over {DOCS.MAX_DESCRIPTION_WORDS}", found[0])
        self.assertEqual(len(DOCS.long_description(REL, long, None)), 1)

    def test_an_unchanged_or_short_description_passes(self) -> None:
        long = " ".join(["w"] * (DOCS.MAX_DESCRIPTION_WORDS + 40))
        self.assertEqual(DOCS.long_description(REL, long, long), [])
        at_limit = " ".join(["w"] * DOCS.MAX_DESCRIPTION_WORDS)
        self.assertEqual(DOCS.long_description(REL, at_limit, "other"), [])
        self.assertEqual(DOCS.long_description(REL, None, long), [])


class DescriptionsAgainstTheBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        (self.root / ".claude/skills/demo").mkdir(parents=True)
        (self.root / ".claude/skills/kept").mkdir(parents=True)
        (self.root / REL).write_text(skill(10), encoding="utf-8")
        (self.root / ".claude/skills/kept/SKILL.md").write_text(skill(90), encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "base")
        self.base = git(self.root, "rev-parse", "HEAD")

    def run_check(self) -> list[str]:
        rels = [REL, ".claude/skills/kept/SKILL.md"]
        with mock.patch.object(DOCS, "ROOT", self.root), mock.patch.dict(os.environ, {ratchet_base.ENV: self.base}):
            return DOCS.long_descriptions(rels)

    def test_only_the_description_the_branch_grew_fails(self) -> None:
        self.assertEqual(self.run_check(), [])
        (self.root / REL).write_text(skill(DOCS.MAX_DESCRIPTION_WORDS + 5), encoding="utf-8")
        found = self.run_check()
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith(REL))

    def test_no_base_is_an_error(self) -> None:
        with mock.patch.object(DOCS, "ROOT", self.root), mock.patch.dict(os.environ, {ratchet_base.ENV: "nope"}):
            with self.assertRaises(DOCS.AgentDocsError):
                DOCS.long_descriptions([REL])


class NestedSkills(unittest.TestCase):
    def test_a_skill_in_a_folder_skills_dir_fails(self) -> None:
        nested = "tools/wiring/.claude/skills/signals/SKILL.md"
        found = DOCS.nested_skills([nested, REL, ".claude/agents/advisor.md"])
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith(nested))
        self.assertIn("move it to .claude/skills/", found[0])
        self.assertIn("offered only after the session reads or edits a file in that folder", found[0])

    def test_a_skill_nested_under_a_root_skill_fails(self) -> None:
        nested = ".claude/skills/foo/.claude/skills/bar/SKILL.md"
        found = DOCS.nested_skills([nested, REL])
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith(nested))

    def test_root_skills_and_agents_pass(self) -> None:
        self.assertEqual(DOCS.nested_skills([REL, ".claude/agents/advisor.md"]), [])

    def test_the_described_files_find_a_nested_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(os.path.realpath(tmp))
            git(root, "init", "-q", "-b", "main")
            for rel in (REL, "jmri/.claude/skills/demo2/SKILL.md"):
                (root / rel).parent.mkdir(parents=True)
                (root / rel).write_text(skill(5), encoding="utf-8")
            git(root, "add", ".")
            with mock.patch.object(DOCS, "ROOT", root):
                found = DOCS.nested_skills(DOCS.described_files())
        self.assertEqual([f.split(":")[0] for f in found], ["jmri/.claude/skills/demo2/SKILL.md"])

    def test_the_repo_has_no_nested_skill(self) -> None:
        self.assertEqual(DOCS.nested_skills(DOCS.described_files()), [])


if __name__ == "__main__":
    unittest.main()
