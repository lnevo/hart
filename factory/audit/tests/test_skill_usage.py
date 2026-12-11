"""factory/agent/skill_usage.py: skill loads counted from transcript lines, and the report."""

from __future__ import annotations

import datetime
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import skill_usage  # noqa: E402


def skill_call(name: str, stamp: str = "2026-12-01T12:00:00Z") -> str:
    return json.dumps(
        {
            "type": "assistant",
            "timestamp": stamp,
            "message": {
                "content": [
                    {"type": "text", "text": "loading"},
                    {"type": "tool_use", "name": "Skill", "input": {"skill": name}},
                ]
            },
        }
    )


def typed(name: str) -> str:
    return json.dumps({"type": "user", "message": {"content": f"<command-name>/{name}</command-name>"}})


class LoadsTest(unittest.TestCase):
    def test_skill_calls_and_typed_commands_count_by_last_name_part(self) -> None:
        lines = [
            skill_call("deploy"),
            skill_call("tools/wiring:lcos-signals"),
            skill_call("deploy"),
            typed("done"),
            json.dumps({"type": "user", "message": {"content": "deploy is a word, not a load"}}),
            '{"name":"Skill" not json',
        ]
        self.assertEqual(skill_usage.loads(lines), Counter({"deploy": 2, "lcos-signals": 1, "done": 1}))

    def test_quoted_commands_are_not_loads(self) -> None:
        quoted = "<command-name>/done</command-name>"
        lines = [
            json.dumps({"type": "api-request-blob", "message": {"content": quoted}}),
            json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": quoted}]}}),
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "content": [{"type": "tool_use", "name": "Bash", "input": {"command": f"grep '{quoted}'"}}]
                    },
                }
            ),
        ]
        self.assertEqual(skill_usage.loads(lines), Counter())

    def test_lines_before_the_window_are_left_out(self) -> None:
        lines = [skill_call("deploy", "2026-10-01T12:00:00Z"), skill_call("deploy"), typed("done")]
        got = skill_usage.loads(lines, datetime.date(2026, 11, 1))
        self.assertEqual(got, Counter({"deploy": 1, "done": 1}))

    def test_repo_skills_are_the_tracked_ones_with_folder_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "-C", tmp, "init", "-q"], check=True)
            for rel in (
                ".claude/skills/deploy/SKILL.md",
                "tools/wiring/.claude/skills/lcos-signals/SKILL.md",
                ".claude/skills/untracked/SKILL.md",
                ".claude/skills/deploy/ref.md",
            ):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("x", encoding="utf-8")
            subprocess.run(["git", "-C", tmp, "add", ".claude/skills/deploy", "tools"], check=True)
            self.assertEqual(
                skill_usage.repo_skills(root),
                {
                    "deploy": ".claude/skills/deploy/SKILL.md",
                    "lcos-signals": "tools/wiring/.claude/skills/lcos-signals/SKILL.md",
                },
            )

    def test_report_sorts_by_loads_and_names_the_unused(self) -> None:
        out = skill_usage.report({"a": "pa", "b": "pb", "c": "pc"}, Counter({"b": 3, "a": 1}), 30)
        self.assertEqual(
            out.splitlines()[1:], ["      3  b  (pb)", "      1  a  (pa)", "      0  c  (pc)", "Not loaded: c"]
        )


if __name__ == "__main__":
    unittest.main()
