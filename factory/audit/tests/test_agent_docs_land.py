"""The single-copy rule for the `make land` steps in factory/audit/check_agent_docs.py."""

from __future__ import annotations

import importlib.util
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
_spec = importlib.util.spec_from_file_location("check_agent_docs", ROOT / "factory/audit/check_agent_docs.py")
assert _spec is not None and _spec.loader is not None
DOCS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(DOCS)


class LandCopiesTest(unittest.TestCase):
    """land_copies on text alone."""

    def test_a_copy_of_the_steps_fails_naming_file_and_line(self) -> None:
        text = (
            "# Merging\n\nIntro.\n`make land PR=N` arms auto-merge and returns; `make land-wait PR=N` waits for it.\n"
        )
        problems = DOCS.land_copies("wiki/page.md", text)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("wiki/page.md:4: describes the make land steps (auto merge, land-wait)"))
        self.assertIn(DOCS.LAND_HOME, problems[0])

    def test_keywords_on_nearby_lines_count_together(self) -> None:
        text = "Land with `make land PR=N`.\nIt arms auto-merge.\n`make land-wait` waits for it.\n"
        self.assertEqual(len(DOCS.land_copies("AGENTS.md", text)), 1)

    def test_a_code_block_that_runs_make_land_after_a_separator_or_variable_fails(self) -> None:
        for cmd in ("cd x && make land PR=3", "GH=1 make land PR=5", "true; make land PR=6", "$ make land PR=7"):
            with self.subTest(cmd=cmd):
                problems = DOCS.land_copies("AGENTS.md", f"```bash\n{cmd}\n```\n")
                self.assertEqual(len(problems), 1)
                self.assertTrue(problems[0].startswith("AGENTS.md:2: a code block runs make land"))

    def test_a_code_block_with_other_make_land_targets_passes(self) -> None:
        for cmd in ("make land-wait PR=3", "cd x && make landing", "make lands"):
            with self.subTest(cmd=cmd):
                self.assertEqual(DOCS.land_copies("AGENTS.md", f"```bash\n{cmd}\n```\n"), [])

    def test_the_highball_word_is_held_to_the_same_rule(self) -> None:
        text = "`make highball PR=N` arms auto-merge; `make highball-wait PR=N` waits for it.\n"
        problems = DOCS.land_copies("wiki/page.md", text)
        self.assertEqual(len(problems), 1)
        self.assertIn("auto merge, land-wait", problems[0])
        fenced = DOCS.land_copies("AGENTS.md", "```bash\ncd x && make highball PR=3\n```\n")
        self.assertTrue(fenced[0].startswith("AGENTS.md:2: a code block runs make land"))
        self.assertEqual(DOCS.land_copies("AGENTS.md", "```bash\nmake highball-wait PR=3\n```\n"), [])

    def test_one_keyword_alone_passes(self) -> None:
        text = "Run make land-wait to see the result. Separately, file a ticket for the bug.\n"
        self.assertEqual(DOCS.land_copies("wiki/page.md", text), [])

    def test_each_auto_merge_form_with_make_land_fails(self) -> None:
        for words in ("arms auto-merge", "runs gh pr merge --auto", "merges with --match-head-commit"):
            with self.subTest(words=words):
                text = f"`make land PR=N` {words}; `make land-wait` waits.\n"
                problems = DOCS.land_copies("wiki/page.md", text)
                self.assertEqual(len(problems), 1)
                self.assertIn("land-wait", problems[0])

    def test_a_fence_breaks_the_window(self) -> None:
        text = "Use make land for merges.\n```\nls\n```\nSee land-wait and auto-merge.\n"
        self.assertEqual(DOCS.land_copies("wiki/page.md", text), [])

    def test_the_same_lines_without_the_fence_fail(self) -> None:
        text = "Use make land for merges.\nls\nSee land-wait and auto-merge.\n"
        problems = DOCS.land_copies("wiki/page.md", text)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("wiki/page.md:1: describes the make land steps (auto merge, land-wait)"))

    def test_a_code_block_that_runs_make_land_fails(self) -> None:
        text = "Then:\n\n```bash\nmake land PR=12\n```\n"
        problems = DOCS.land_copies("AGENTS.md", text)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("AGENTS.md:4: a code block runs make land"))

    def test_one_line_with_a_link_passes(self) -> None:
        text = (
            "On go: `make land PR=N` (steps, exit codes and the log in [`merging.md`](merging.md); exit 0 means "
            "queued, not merged).\n\nA support ticket is unrelated.\n"
        )
        self.assertEqual(DOCS.land_copies(".claude/skills/coordinate/SKILL.md", text), [])

    def test_keywords_far_apart_or_without_make_land_pass(self) -> None:
        far = "`make land PR=N` merges.\n\n\n\n\nAuto-merge and `land-wait` elsewhere.\n"
        self.assertEqual(DOCS.land_copies("wiki/page.md", far), [])
        self.assertEqual(DOCS.land_copies("wiki/page.md", "Auto-merge waits; land-wait reads it.\n"), [])


class LandDocFilesTest(unittest.TestCase):
    """land_doc_files on a temp git repo: Markdown agent docs and wiki pages, less LAND_HOME and history."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patcher = mock.patch.object(DOCS, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_scope(self) -> None:
        files = [
            DOCS.LAND_HOME,
            ".claude/skills/coordinate/SKILL.md",
            ".claude/hooks/guard.py",
            "AGENTS.md",
            "jmri/AGENTS.md",
            "wiki/projects/p.md",
            "archive/history/wiki/STATUS_LOG.md",
            "wiki/archive/old.md",
            "docs/note.md",
        ]
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        for rel in files:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", "--", *files], cwd=self.root, check=True)
        self.assertEqual(
            DOCS.land_doc_files(),
            [
                ".claude/skills/coordinate/SKILL.md",
                "AGENTS.md",
                "jmri/AGENTS.md",
                "wiki/projects/p.md",
            ],
        )


if __name__ == "__main__":
    unittest.main()
