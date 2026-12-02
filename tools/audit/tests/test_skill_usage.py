"""tools/agent/skill_usage.py: skill loads counted from transcript lines, and the report."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "agent"))
import skill_usage  # noqa: E402


def skill_call(name: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "text", "text": "loading"}, {"type": "tool_use", "name": "Skill", "input": {"skill": name}}]}})


class LoadsTest(unittest.TestCase):
    def test_skill_calls_and_typed_commands_count_by_last_name_part(self) -> None:
        lines = [skill_call("deploy"), skill_call("tools/wiring:lcos-signals"), skill_call("deploy"),
                 json.dumps({"type": "user", "message": {"content": "<command-name>/done</command-name>"}}),
                 json.dumps({"type": "user", "message": {"content": "deploy is a word, not a load"}}),
                 '{"name":"Skill" not json']
        self.assertEqual(skill_usage.loads(lines), Counter({"deploy": 2, "lcos-signals": 1, "done": 1}))

    def test_repo_skills_take_folder_skills_and_leave_out_worktrees(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in (".claude/skills/deploy/SKILL.md", "tools/wiring/.claude/skills/lcos-signals/SKILL.md",
                        ".claude/worktrees/x/.claude/skills/old/SKILL.md", ".claude/skills/deploy/ref.md"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("x", encoding="utf-8")
            self.assertEqual(skill_usage.repo_skills(root), {
                "deploy": ".claude/skills/deploy/SKILL.md",
                "lcos-signals": "tools/wiring/.claude/skills/lcos-signals/SKILL.md"})

    def test_report_sorts_by_loads_and_names_the_unused(self) -> None:
        out = skill_usage.report({"a": "pa", "b": "pb", "c": "pc"}, Counter({"b": 3, "a": 1}), 30)
        self.assertEqual(out.splitlines()[1:], ["      3  b  (pb)", "      1  a  (pa)", "      0  c  (pc)",
                                                "Not loaded: c"])


if __name__ == "__main__":
    unittest.main()
