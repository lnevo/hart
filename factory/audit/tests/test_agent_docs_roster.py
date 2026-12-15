from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import check_agent_docs as DOCS  # noqa: E402

PAGE = """# Agents

## Claude subagents

| Agent | Use for | Access | Model |
|-------|---------|--------|-------|
| `site-builder` | Website pages | Edits | Sonnet |
| `old-agent` | Retired | Read-only | Sonnet |

## Next

| `not-an-agent` | other table | x | y |
"""


class Step(unittest.TestCase):
    def test_the_step_runs_the_skill_triggers_even_when_the_path_audit_fails(self) -> None:
        import check_skill_triggers

        for audit, triggers, want in ((0, 0, 0), (1, 0, 1), (0, 2, 2), (1, 1, 1)):
            with (
                self.subTest(audit=audit, triggers=triggers),
                mock.patch.object(DOCS, "main", return_value=audit),
                mock.patch.object(check_skill_triggers, "main", return_value=triggers) as st,
            ):
                self.assertEqual(DOCS.run_step(), want)
                st.assert_called_once_with([])


class Roster(unittest.TestCase):
    def test_every_agent_needs_a_row_and_every_row_an_agent(self) -> None:
        self.assertEqual(
            DOCS.roster_gaps(["site-builder", "docs-keeper"], PAGE),
            [
                "wiki/AGENTS_GIT.md: no row for agent docs-keeper in the Claude subagents table",
                "wiki/AGENTS_GIT.md: the Claude subagents table names old-agent, which has no .claude/agents/old-agent.md",
            ],
        )

    def test_a_full_roster_passes(self) -> None:
        self.assertEqual(DOCS.roster_gaps(["site-builder", "old-agent"], PAGE), [])

    def test_a_page_without_the_table_names_every_agent(self) -> None:
        self.assertEqual(len(DOCS.roster_gaps(["a", "b"], "# no table\n")), 2)


if __name__ == "__main__":
    unittest.main()
