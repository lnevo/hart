"""The skill growth ratchet and the single-copy rule for the `make land` steps in tools/audit/check_agent_docs.py."""
from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("check_agent_docs", ROOT / "tools/audit/check_agent_docs.py")
assert _spec is not None and _spec.loader is not None
DOCS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(DOCS)

REL = ".claude/skills/demo/SKILL.md"
REF = ".claude/skills/demo/reference.md"


def _words(n: int) -> str:
    return " ".join(["w"] * n) + "\n"


class SkillGrowthTest(unittest.TestCase):
    """skill_growth on counts alone."""

    def test_grown_file_over_the_ratchet_fails_with_both_counts_and_the_fix(self) -> None:
        before = DOCS.SKILL_RATCHET_WORDS + 10
        problems = DOCS.skill_growth(REL, before + 1, before, "0123456789abcdef")
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith(f"{REL}: {before + 1} words, up from {before} at 0123456789ab"))
        self.assertIn(f"owner ruling, {DOCS.RULINGS}", problems[0])
        self.assertIn("reference file beside the skill, or trim it", problems[0])

    def test_unchanged_or_shrunk_file_over_the_ratchet_passes(self) -> None:
        before = DOCS.SKILL_RATCHET_WORDS + 10
        self.assertEqual(DOCS.skill_growth(REL, before, before), [])
        self.assertEqual(DOCS.skill_growth(REL, before - 5, before), [])

    def test_grown_file_at_or_under_the_ratchet_passes(self) -> None:
        self.assertEqual(DOCS.skill_growth(REL, DOCS.MAX_SKILL_WORDS, DOCS.SKILL_RATCHET_WORDS), [])
        self.assertEqual(DOCS.skill_growth(REL, 1000, 900), [])

    def test_new_file_passes_the_ratchet(self) -> None:
        self.assertEqual(DOCS.skill_growth(REL, DOCS.MAX_SKILL_WORDS, None), [])


class SkillRatchetRepoTest(unittest.TestCase):
    """skill_ratchet on a temp git repo with no origin/main: the base is HEAD~."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patcher = mock.patch.object(DOCS, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._git("init", "-q")
        self._git("config", "user.email", "test@example.invalid")
        self._git("config", "user.name", "test")

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def _commit(self, files: dict[str, str]) -> None:
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self._git("add", "--", *files)
        self._git("commit", "-q", "-m", "x")

    def _write(self, rel: str, text: str) -> None:
        (self.root / rel).write_text(text, encoding="utf-8")

    def test_no_base_skips_with_a_note(self) -> None:
        self._commit({REL: _words(10)})
        problems, note = DOCS.skill_ratchet([REL])
        self.assertEqual(problems, [])
        self.assertIn("skipped", note or "")

    def test_grown_over_unchanged_over_and_grown_under(self) -> None:
        over = DOCS.SKILL_RATCHET_WORDS + 50
        self._commit({REL: _words(over), REF: _words(over), ".claude/agents/a.md": _words(1200)})   # HEAD~
        self._commit({"docs/note.md": _words(1)})
        self._write(REL, _words(over + 1))                    # over at the base, grew: fails
        self._write(".claude/agents/a.md", _words(1450))      # under at the base, grew within the cap: passes
        new = ".claude/skills/demo/new.md"
        self._write(new, _words(1400))                        # absent at the base: the cap alone
        problems, note = DOCS.skill_ratchet([REL, REF, ".claude/agents/a.md", new])
        self.assertIsNone(note)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith(f"{REL}: {over + 1} words, up from {over}"))

    def test_merge_base_with_origin_main_wins_over_head_parent(self) -> None:
        over = DOCS.SKILL_RATCHET_WORDS + 50
        self._commit({REL: _words(over)})
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        self._commit({REL: _words(over + 5)})                 # the branch's own commit grew it
        self._commit({REF: _words(3)})                        # HEAD~ already holds the growth
        problems, _ = DOCS.skill_ratchet([REL, REF])
        self.assertEqual(len(problems), 1)
        self.assertIn(f"up from {over}", problems[0])


class LandCopiesTest(unittest.TestCase):
    """land_copies on text alone."""

    def test_a_copy_of_the_steps_fails_naming_file_and_line(self) -> None:
        text = ("# Merging\n\nIntro.\n"
                "`make land PR=N` takes a ticket in the merge queue and returns; `make land-wait PR=N` waits for it.\n")
        problems = DOCS.land_copies("wiki/page.md", text)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("wiki/page.md:4: describes the make land steps (land-wait, ticket)"))
        self.assertIn(DOCS.LAND_HOME, problems[0])
        self.assertIn(f"owner ruling, {DOCS.RULINGS}", problems[0])

    def test_keywords_on_nearby_lines_count_together(self) -> None:
        text = "Land with `make land PR=N`.\nIt takes a ticket in the queue.\n`make land-status` lists them.\n"
        self.assertEqual(len(DOCS.land_copies("AGENTS.md", text)), 1)

    def test_a_code_block_that_runs_make_land_after_a_separator_or_variable_fails(self) -> None:
        for cmd in ("cd x && make land PR=3", "GH=1 make land PR=5", "true; make land PR=6", "$ make land PR=7"):
            with self.subTest(cmd=cmd):
                problems = DOCS.land_copies("AGENTS.md", f"```bash\n{cmd}\n```\n")
                self.assertEqual(len(problems), 1)
                self.assertTrue(problems[0].startswith("AGENTS.md:2: a code block runs make land"))

    def test_a_code_block_with_other_make_land_targets_passes(self) -> None:
        for cmd in ("make land-status", "make land-wait PR=3", "cd x && make landing", "make lands"):
            with self.subTest(cmd=cmd):
                self.assertEqual(DOCS.land_copies("AGENTS.md", f"```bash\n{cmd}\n```\n"), [])

    def test_make_land_status_and_a_bare_ticket_pass(self) -> None:
        text = "Run make land-status to see the queue. Separately, file a ticket for the bug.\n"
        self.assertEqual(DOCS.land_copies("wiki/page.md", text), [])

    def test_a_queue_ticket_with_make_land_fails(self) -> None:
        for ticket in ("its queue ticket", "a ticket in the merge queue", "a numbered ticket"):
            with self.subTest(ticket=ticket):
                text = f"`make land PR=N` takes {ticket}; `make land-status` lists them.\n"
                problems = DOCS.land_copies("wiki/page.md", text)
                self.assertEqual(len(problems), 1)
                self.assertIn("(land-status, ticket)", problems[0])

    def test_a_fence_breaks_the_window(self) -> None:
        text = "Use make land for merges.\n```\nls\n```\nSee land-status and the queue ticket.\n"
        self.assertEqual(DOCS.land_copies("wiki/page.md", text), [])

    def test_the_same_lines_without_the_fence_fail(self) -> None:
        text = "Use make land for merges.\nls\nSee land-status and the queue ticket.\n"
        problems = DOCS.land_copies("wiki/page.md", text)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("wiki/page.md:1: describes the make land steps (land-status, ticket)"))

    def test_a_code_block_that_runs_make_land_fails(self) -> None:
        text = "Then:\n\n```bash\nmake land PR=12\n```\n"
        problems = DOCS.land_copies("AGENTS.md", text)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("AGENTS.md:4: a code block runs make land"))

    def test_one_line_with_a_link_passes(self) -> None:
        text = ("On go: `make land PR=N` (steps, exit codes and the log in [`merging.md`](merging.md); exit 0 means "
                "queued, not merged).\n\nA support ticket is unrelated.\n")
        self.assertEqual(DOCS.land_copies(".claude/skills/coordinate/SKILL.md", text), [])

    def test_keywords_far_apart_or_without_make_land_pass(self) -> None:
        far = "`make land PR=N` merges.\n\n\n\n\nA ticket and `land-wait` elsewhere.\n"
        self.assertEqual(DOCS.land_copies("wiki/page.md", far), [])
        self.assertEqual(DOCS.land_copies("wiki/page.md", "Each ticket has a land-status row.\n"), [])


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
        files = [DOCS.LAND_HOME, ".claude/skills/coordinate/SKILL.md", ".claude/hooks/guard.py",
                 ".cursor/rules/close-out.mdc", "AGENTS.md", "jmri/AGENTS.md", "wiki/projects/p.md",
                 "archive/history/wiki/STATUS_LOG.md", "wiki/archive/old.md", "docs/note.md"]
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        for rel in files:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", "--", *files], cwd=self.root, check=True)
        self.assertEqual(DOCS.land_doc_files(), [
            ".claude/skills/coordinate/SKILL.md", ".cursor/rules/close-out.mdc", "AGENTS.md", "jmri/AGENTS.md",
            "wiki/projects/p.md",
        ])


if __name__ == "__main__":
    unittest.main()
