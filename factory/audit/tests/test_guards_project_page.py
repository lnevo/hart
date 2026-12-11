"""The project-page rule of the subagent guard (subagent_edit.py), lane P-L43 of wiki/projects/process-reset.md."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", ".claude/hooks")

import subagent_edit  # noqa: E402
from guards_case import GIT_ONLY_PATH, ROOT  # noqa: E402

EDIT_GUARD = ROOT / ".claude/hooks/edit_guard.py"
SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"


def hook(script: Path, payload: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=dict(os.environ, PATH=GIT_ONLY_PATH),
    )


class ProjectPages(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = os.path.realpath(tmp.name)  # why: no repo, so edit_guard's other rules pass every path
        os.makedirs(os.path.join(self.top, "wiki/projects"))

    def edit(
        self, script: Path, path: str, agent_id: str = "a1b2c3", tool: str = "Edit", agent_type: object = None
    ) -> subprocess.CompletedProcess:
        payload: dict[str, object] = {"tool_name": tool, "tool_input": {"file_path": path}, "cwd": self.top}
        if agent_id:
            payload["agent_id"] = agent_id
        if agent_type is not None:
            payload["agent_type"] = agent_type
        return hook(script, payload)

    def test_docs_keeper_edits_project_pages(self) -> None:
        for script in (EDIT_GUARD, SUBAGENT_GUARD):
            for tool in ("Edit", "Write"):
                with self.subTest(script=script.name, tool=tool):
                    done = self.edit(script, "wiki/projects/process-reset.md", tool=tool, agent_type="docs-keeper")
                    self.assertEqual(done.returncode, 0, done.stderr)

    def test_other_agent_types_are_still_blocked(self) -> None:
        for agent_type in (
            "process-engineer",
            "general-purpose",
            "Docs-Keeper",
            "x:docs-keeper",
            "docs-keeper ",
            "",
            7,
        ):
            for script in (EDIT_GUARD, SUBAGENT_GUARD):
                with self.subTest(agent_type=agent_type, script=script.name):
                    done = self.edit(script, "wiki/projects/process-reset.md", agent_type=agent_type)
                    self.assertEqual(done.returncode, 2)
                    self.assertIn("BLOCKED [project-page]", done.stderr)

    def test_a_subagent_edit_of_a_project_page_is_blocked_by_both_hooks(self) -> None:
        for script in (EDIT_GUARD, SUBAGENT_GUARD):
            for tool in ("Edit", "Write", "MultiEdit"):
                for path in ("wiki/projects/process-reset.md", f"{self.top}/wiki/projects/x.md", "Wiki/Projects/y.MD"):
                    with self.subTest(script=script.name, tool=tool, path=path):
                        done = self.edit(script, path, tool=tool)
                        self.assertEqual(done.returncode, 2)
                        self.assertIn("BLOCKED [project-page]", done.stderr)
                        self.assertIn("PR body", done.stderr)
                        self.assertIn("lead updates the row on landing", done.stderr)

    def test_a_link_to_a_project_page_is_blocked(self) -> None:
        page = os.path.join(self.top, "wiki/projects/p.md")
        Path(page).write_text("", encoding="utf-8")
        os.symlink(page, os.path.join(self.top, "notes.md"))
        self.assertEqual(self.edit(EDIT_GUARD, "notes.md").returncode, 2)

    def test_the_main_session_edits_project_pages(self) -> None:
        self.assertEqual(self.edit(EDIT_GUARD, "wiki/projects/process-reset.md", agent_id="").returncode, 0)

    def test_a_subagent_edits_other_wiki_pages_and_files(self) -> None:
        for path in ("wiki/home.md", "wiki/projects/sub/x.md", "wiki/projects.md", "docs/wiki/projects-x.md"):
            for script in (EDIT_GUARD, SUBAGENT_GUARD):
                with self.subTest(path=path, script=script.name):
                    self.assertEqual(self.edit(script, path).returncode, 0)

    def test_an_edit_payload_with_no_path_blocks_in_the_subagent_guard(self) -> None:
        done = hook(SUBAGENT_GUARD, {"tool_name": "Write", "tool_input": {}, "agent_id": "a1"})
        self.assertEqual(done.returncode, 2)
        self.assertIn("BLOCKED [guard-error]", done.stderr)

    def test_a_bash_payload_still_goes_to_the_command_rules(self) -> None:
        payload = {"tool_name": "Bash", "tool_input": {"command": "git push"}, "cwd": self.top, "agent_id": "a1"}
        self.assertIn("BLOCKED [git-write]", hook(SUBAGENT_GUARD, payload).stderr)
        payload["tool_input"] = {"command": "cat wiki/projects/x.md"}
        self.assertEqual(hook(SUBAGENT_GUARD, payload).returncode, 0)


class Hint(unittest.TestCase):
    def test_the_project_page_hint_sends_the_row_to_the_lead(self) -> None:
        rule = subagent_edit.RULES["project-page"]
        self.assertIn("the lead updates the lane's row", rule.why)
        self.assertIn("the lead updates the row on landing", rule.instead)
        self.assertNotIn("coordinator", rule.why + rule.instead)


if __name__ == "__main__":
    unittest.main()
