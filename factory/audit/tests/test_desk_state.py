from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import clear_session  # noqa: E402
import desk_state  # noqa: E402

SAMPLE = """# Desk state. READ FIRST.
Holder: Dispatcher

## Standing rules (owner)
- Deploys need the owner's go.

## Open
- old stale bullet

## Queue
- launch check-pool when capacity allows

## DISPATCHER HANDOVER 19:10
- superseded list

## Notes
- human note
"""


class DeskStateTest(unittest.TestCase):
    def rebuild(self, items: list[str]) -> tuple[str, str]:
        return desk_state.rebuild(SAMPLE, lambda parts: [*items, *desk_state.queue_lines(parts)])

    def test_human_sections_kept_and_dated_section_archived(self) -> None:
        new, gone = self.rebuild(["PR #1: x"])
        for kept in ("Holder: Dispatcher", "Deploys need", "human note", "launch check-pool"):
            self.assertIn(kept, new)
        self.assertNotIn("old stale bullet", new)
        self.assertNotIn("superseded list", new)
        self.assertIn("superseded list", gone)
        self.assertNotIn("human note", gone)

    def test_open_lists_items_and_queue(self) -> None:
        new, _ = self.rebuild(["PR #1: x"])
        open_part = new.split("## Open", 1)[1]
        self.assertIn("- PR #1: x", open_part)
        self.assertIn("- launch check-pool when capacity allows", open_part)

    def test_open_section_stays_under_recap_limit(self) -> None:
        items = [f"PR #{n}: {'long title ' * 20}" for n in range(200)]
        section = desk_state.open_section(items)
        self.assertLessEqual(len(section), clear_session.MAX_HANDOVER)
        self.assertIn("more: make orient", section)

    def test_empty_open(self) -> None:
        self.assertIn("nothing open", desk_state.open_section([]))

    def test_rebuild_is_stable(self) -> None:
        new, _ = self.rebuild(["PR #1: x"])
        again, gone = desk_state.rebuild(new, lambda parts: ["PR #1: x", *desk_state.queue_lines(parts)])
        self.assertEqual(new, again)
        self.assertEqual(gone, "")

    def test_run_writes_file_and_archive_in_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            path = base / "desk-state.md"
            path.write_text(SAMPLE, encoding="utf-8")
            with mock.patch.object(desk_state, "open_prs", return_value=["PR #7: y"]):
                desk_state.run(path, base, dry=False)
            self.assertIn("PR #7: y", path.read_text(encoding="utf-8"))
            self.assertEqual(len(list((base / "desk-archive").glob("desk-state-*.md"))), 1)

    def test_gh_failure_is_flagged_not_empty(self) -> None:
        failed = mock.Mock(returncode=1, stdout="")
        with mock.patch.object(desk_state.subprocess, "run", return_value=failed):
            self.assertEqual(desk_state.open_prs(), ["PRs: gh pr list failed; run it by hand"])

    def test_other_open_heading_is_archived(self) -> None:
        text = "# D\n\n## Open decisions\n- X\n\n## Open (rebuilt by factory/agent/desk_state.py; edit)\n- old\n"
        new, gone = desk_state.rebuild(text, lambda parts: [])
        self.assertIn("- X", gone)
        self.assertNotIn("- old", gone)
        self.assertNotIn("Open decisions", new)

    def test_open_list_asks_for_plan_pct_when_due(self) -> None:
        with mock.patch.object(desk_state.plan_pct, "ask_line", return_value="Ask the owner: plan %"):
            self.assertEqual(desk_state.plan_ask(), ["Ask the owner: plan %"])
        with mock.patch.object(desk_state.plan_pct, "ask_line", return_value=None):
            self.assertEqual(desk_state.plan_ask(), [])

    def test_dry_run_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            path = base / "desk-state.md"
            path.write_text(SAMPLE, encoding="utf-8")
            with mock.patch.object(desk_state, "open_prs", return_value=[]):
                desk_state.run(path, base, dry=True)
            self.assertEqual(path.read_text(encoding="utf-8"), SAMPLE)
            self.assertFalse((base / "desk-archive").exists())


if __name__ == "__main__":
    unittest.main()
