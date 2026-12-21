"""Guard block log rows (factory/agent/block_split.py): wiki/report-cards.md."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import block_split as bs  # noqa: E402

UUID = "0d1001cf-1c28-4e41-9492-576a7e2a6703"


def row(rule: str, command: str | None, session: str = UUID, at: str = "2026-12-05T10:00:00-05:00") -> dict:
    out = {"at": at, "hook": "subagent_guard", "rule": rule, "session": session}
    if command is not None:
        out["command"] = command
    return out


class Classify(unittest.TestCase):
    def test_a_claude_code_row_is_unknown_and_a_test_session_is_test(self) -> None:
        self.assertEqual(bs.classify(row("kill-shared-name", "killall python3")), "unknown")
        self.assertEqual(bs.classify(row("kill-shared-name", None)), "unknown")
        self.assertEqual(bs.classify(row("project-page", "edit /tmp/x/wiki/projects/x.md", session="s1")), "test")


class Split(unittest.TestCase):
    def test_rows_on_or_after_the_day_are_counted_by_hook_rule_and_kind(self) -> None:
        rows = [
            row("gh-write", "gh pr merge 5"),
            row("gh-write", "gh pr merge 6", session="s1"),
            row("gh-write", "gh pr merge 7", at="2026-11-20T10:00:00-05:00"),
            {"hook": "x", "rule": "y"},
        ]
        self.assertEqual(bs.split(rows, "2026-11-30"), {"subagent_guard: gh-write": {"unknown": 1, "test": 1}})

    def test_the_log_is_read_past_bad_lines_and_a_missing_log_has_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "blocks.jsonl")
            self.assertEqual(bs.read_rows(path), [])
            path.write_text(json.dumps(row("gh-write", "gh pr merge 5")) + "\nnot json\n[1]\n", encoding="utf-8")
            self.assertEqual([r["rule"] for r in bs.read_rows(path)], ["gh-write"])


if __name__ == "__main__":
    unittest.main()
