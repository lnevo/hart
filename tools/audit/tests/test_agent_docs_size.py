"""The root-size rule of tools/audit/check_agent_docs.py: the root AGENTS.md over its line or word cap fails."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("check_agent_docs", ROOT / "tools/audit/check_agent_docs.py")
DOCS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(DOCS)


class RootSizeTest(unittest.TestCase):
    def test_at_the_caps_passes(self) -> None:
        lines = ["w"] * DOCS.MAX_ROOT_LINES
        self.assertEqual(DOCS.root_size("\n".join(lines) + "\n"), [])
        self.assertEqual(DOCS.root_size(" ".join(["w"] * DOCS.MAX_ROOT_WORDS)), [])

    def test_one_line_over_fails(self) -> None:
        problems = DOCS.root_size("w\n" * (DOCS.MAX_ROOT_LINES + 1))
        self.assertEqual(len(problems), 1)
        self.assertIn("lines", problems[0])

    def test_one_word_over_fails(self) -> None:
        problems = DOCS.root_size(" ".join(["w"] * (DOCS.MAX_ROOT_WORDS + 1)))
        self.assertEqual(len(problems), 1)
        self.assertIn("words", problems[0])

    def test_both_over_gives_two_lines(self) -> None:
        self.assertEqual(len(DOCS.root_size(("w " * 20 + "\n") * (DOCS.MAX_ROOT_LINES + 1))), 2)

    def test_repo_agents_md_fits(self) -> None:
        self.assertEqual(DOCS.root_size(), [])


class NearCapTest(unittest.TestCase):
    """Within 5% of a root cap and not over it is a WARN item; over it is a FAIL, not a WARN."""

    def test_words_within_five_percent(self) -> None:
        self.assertEqual(DOCS.near_caps(" ".join(["w"] * 949)), [])
        self.assertEqual(DOCS.near_caps(" ".join(["w"] * 950)), ["AGENTS.md words 950/1000"])
        self.assertEqual(DOCS.near_caps(" ".join(["w"] * 1000)), ["AGENTS.md words 1000/1000"])
        self.assertEqual(DOCS.near_caps(" ".join(["w"] * 1001)), [])

    def test_lines_within_five_percent(self) -> None:
        self.assertEqual(DOCS.near_caps("w\n" * 66), [])
        self.assertEqual(DOCS.near_caps("w\n" * 67), ["AGENTS.md lines 67/70"])

    def test_main_prints_the_warn_and_headroom_lines(self) -> None:
        out = io.StringIO()
        with mock.patch.object(DOCS, "root_caps", return_value=[("AGENTS.md words", 990, 1000),
                                                                 ("AGENTS.md lines", 10, 70)]), \
                contextlib.redirect_stdout(out):
            DOCS.main()
        self.assertIn("WARN AGENTS.md words 990/1000: within 5% of its cap", out.getvalue())
        self.assertIn("headroom: AGENTS.md 990/1000 words, 10/70 lines", out.getvalue())


if __name__ == "__main__":
    unittest.main()
