"""Cursor adapter and generator: wiki/decisions/ADR-043-cursor-mirror.md."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/audit/tests")

from guards_case import GIT_ONLY_PATH, ROOT, load  # noqa: E402

ADAPTER_PATH = ROOT / ".claude/hooks/cursor_adapter.py"
ADAPTER = load(ADAPTER_PATH, "hart_cursor_adapter_mirror_test")
MIRROR = load(ROOT / "tools/agent/cursor_mirror.py", "hart_cursor_mirror_test")
TABLE = MIRROR.MAP

SETTINGS = {"hooks": {
    "PreToolUse": [
        {"matcher": "Bash", "hooks": [{"type": "command", "command": '"$CLAUDE_PROJECT_DIR/.claude/hooks/main_guard.py"',
                                       "timeout": 300}]},
        {"matcher": "Edit|Write|MultiEdit|NotebookEdit",
         "hooks": [{"type": "command", "command": '"$CLAUDE_PROJECT_DIR/.claude/hooks/edit_guard.py"'}]}],
    "PostToolUse": [
        {"matcher": "Bash", "hooks": [{"type": "command",
                                       "command": '"$CLAUDE_PROJECT_DIR/.claude/hooks/worktree_sweep.py"'}]}],
    "SubagentStop": [{"hooks": [{"type": "command", "command": '"$CLAUDE_PROJECT_DIR/.claude/hooks/subagent_guard.py"'}]}],
    "SessionStart": [{"hooks": [{"type": "command",
                                 "command": '"$CLAUDE_PROJECT_DIR/.claude/hooks/worktree_sweep.py"', "timeout": 60}]}],
}}


def run_adapter(hook: str, payload: str, project: str) -> dict:
    done = subprocess.run([sys.executable, str(ADAPTER_PATH), hook], input=payload, capture_output=True, text=True,
                          env=dict(os.environ, CURSOR_PROJECT_DIR=project, PATH=GIT_ONLY_PATH), timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


class AdapterPayload(unittest.TestCase):
    def test_shell_command_becomes_a_bash_pre_tool_use(self) -> None:
        data = {"hook_event_name": "beforeShellExecution", "command": "git status", "cwd": "/w",
                "conversation_id": "c1", "workspace_roots": ["/w"]}
        self.assertEqual(ADAPTER.to_claude(data), {"hook_event_name": "PreToolUse", "session_id": "c1",
                                                   "transcript_path": "", "cwd": "/w", "tool_name": "Bash",
                                                   "tool_input": {"command": "git status"}})

    def test_write_tool_path_becomes_file_path(self) -> None:
        for key in ADAPTER.PATH_KEYS:
            data = {"hook_event_name": "preToolUse", "tool_name": "Write", "tool_input": {key: "/w/a.py"}, "cwd": "/w"}
            claude = ADAPTER.to_claude(data)
            self.assertEqual((claude["tool_name"], claude["tool_input"]["file_path"]), ("Write", "/w/a.py"), key)

    def test_an_empty_file_path_takes_the_next_key(self) -> None:
        data = {"hook_event_name": "preToolUse", "tool_name": "Write",
                "tool_input": {"file_path": "", "path": 3, "target_file": "/w/b.py"}}
        self.assertEqual(ADAPTER.to_claude(data)["tool_input"]["file_path"], "/w/b.py")

    def test_a_write_with_no_string_path_is_refused(self) -> None:
        for tool_input in ({}, {"file_path": ""}, {"path": ["a"]}):
            with self.subTest(tool_input=tool_input), self.assertRaises(ValueError):
                ADAPTER.to_claude({"hook_event_name": "preToolUse", "tool_name": "Write", "tool_input": tool_input})

    def test_shell_post_tool_use_keeps_the_command_and_working_directory(self) -> None:
        data = {"hook_event_name": "postToolUse", "tool_name": "Shell",
                "tool_input": {"command": "gh pr merge 3", "working_directory": "/w/t"}, "tool_output": "ok"}
        claude = ADAPTER.to_claude(data)
        self.assertEqual((claude["tool_name"], claude["tool_input"]["command"], claude["cwd"], claude["tool_response"]),
                         ("Bash", "gh pr merge 3", "/w/t", "ok"))

    def test_session_start_and_unknown_events(self) -> None:
        self.assertEqual(ADAPTER.to_claude({"hook_event_name": "sessionStart", "workspace_roots": ["/w"]})["cwd"], "/w")
        with self.assertRaises(ValueError):
            ADAPTER.to_claude({"hook_event_name": "stop"})

    def test_the_adapter_takes_every_event_and_tool_the_mirror_writes(self) -> None:
        table = TABLE.load(str(ROOT / ".claude/settings.json"))
        for mapped in table.mapped:
            self.assertIn(mapped.event, TABLE.CLAUDE_EVENTS, mapped)
            for tool in filter(None, mapped.matcher.split("|")):
                self.assertIn(tool, TABLE.CLAUDE_TOOLS, mapped)
        for tool in TABLE.TOOLS.values():
            self.assertIn(tool, TABLE.CLAUDE_TOOLS)
        self.assertEqual(ADAPTER.MAP.CLAUDE_EVENTS, TABLE.CLAUDE_EVENTS)


class AdapterReply(unittest.TestCase):
    def test_exit_2_is_deny_with_the_hook_message(self) -> None:
        self.assertEqual(ADAPTER.to_cursor("beforeShellExecution", 2, "", "BLOCKED [x] y\n"),
                         {"permission": "deny", "user_message": "BLOCKED [x] y", "agent_message": "BLOCKED [x] y"})

    def test_ask_and_deny_decisions_carry_over(self) -> None:
        for decision in ("ask", "deny"):
            out = json.dumps({"hookSpecificOutput": {"permissionDecision": decision,
                                                     "permissionDecisionReason": "why"}})
            self.assertEqual(ADAPTER.to_cursor("preToolUse", 0, out, ""),
                             {"permission": decision, "user_message": "why", "agent_message": "why"})

    def test_a_quiet_exit_allows(self) -> None:
        self.assertEqual(ADAPTER.to_cursor("beforeShellExecution", 0, "", ""), {"permission": "allow"})

    def test_a_guard_that_fails_denies_with_its_stderr_tail(self) -> None:
        for code in (1, -9, 3):
            reply = ADAPTER.to_cursor("preToolUse", code, "", "x" * 5000 + "\nTraceback: boom\n")
            self.assertEqual(reply["permission"], "deny", code)
            self.assertIn(f"exit {code}", reply["agent_message"])
            self.assertTrue(reply["agent_message"].endswith("Traceback: boom"))
            self.assertLess(len(reply["agent_message"]), ADAPTER.TAIL + 100)

    def test_context_reaches_the_agent(self) -> None:
        out = json.dumps({"hookSpecificOutput": {"additionalContext": "swept 2"}})
        self.assertEqual(ADAPTER.to_cursor("sessionStart", 0, out, ""), {"additional_context": "swept 2"})
        self.assertEqual(ADAPTER.to_cursor("postToolUse", 2, "", "Quick checks failed\n"),
                         {"additional_context": "Quick checks failed"})
        self.assertEqual(ADAPTER.to_cursor("postToolUse", 0, "", ""), {})


class AdapterRuns(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = tmp.name

    def cursor(self, hook: str, data: object) -> dict:
        return run_adapter(hook, data if isinstance(data, str) else json.dumps(data), self.project)

    def test_edit_guard_denies_a_vendor_edit_through_pre_tool_use(self) -> None:
        reply = self.cursor("edit_guard.py", {"hook_event_name": "preToolUse", "tool_name": "Write",
                                              "tool_input": {"path": "/nowhere/external/lcos-bridge/lcos/a.py"}})
        self.assertEqual(reply["permission"], "deny")
        self.assertIn("edit-vendor", reply["agent_message"])

    def test_a_write_with_no_path_is_denied(self) -> None:
        reply = self.cursor("edit_guard.py", {"hook_event_name": "preToolUse", "tool_name": "Write", "tool_input": {}})
        self.assertEqual(reply["permission"], "deny")

    def test_a_guard_hook_denies_on_any_adapter_error(self) -> None:
        for payload in ("not json", "[1, 2]", json.dumps({"command": "ls"}),
                        json.dumps({"hook_event_name": "stop", "command": "ls"}),
                        json.dumps({"hook_event_name": "postToolUse", "tool_name": "Shell"})):
            for hook in TABLE.GUARDS:
                with self.subTest(hook=hook, payload=payload):
                    self.assertEqual(self.cursor(hook, payload).get("permission"), "deny")

    def test_only_mapped_hooks_run(self) -> None:
        shell = {"hook_event_name": "beforeShellExecution", "command": "ls"}
        for hook in ("../../tools/x.py", "subagent_guard.py", "block_log.py", "cursor_adapter.py", ""):
            with self.subTest(hook=hook):
                self.assertEqual(self.cursor(hook, shell)["permission"], "deny")
        reply = self.cursor("worktree_sweep.py", {"hook_event_name": "stop"})
        self.assertNotIn("permission", reply)
        self.assertIn("adapter failed", reply["additional_context"])

    def test_a_hook_past_its_time_is_stopped_and_a_guard_denies(self) -> None:
        mapped = TABLE.Mapped("main_guard.py", "PreToolUse Bash", "beforeShellExecution", "", TABLE.MARGIN + 1)
        table = TABLE.HookMap([mapped])
        saved = ADAPTER.MAP.load
        ADAPTER.MAP.load = lambda *a: table
        self.addCleanup(setattr, ADAPTER.MAP, "load", saved)
        saved_exe = ADAPTER.sys.executable
        script = Path(self.project, "slow.sh")
        script.write_text("#!/bin/sh\nsleep 30\n")
        script.chmod(0o755)
        ADAPTER.sys.executable = str(script)
        self.addCleanup(setattr, ADAPTER.sys, "executable", saved_exe)
        with self.assertRaises(TimeoutError):
            ADAPTER.run("main_guard.py", {"hook_event_name": "beforeShellExecution", "command": "ls",
                                          "workspace_roots": [self.project]})


class Generator(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        files = {
            ".claude/settings.json": json.dumps(SETTINGS),
            ".claude/commands/done.md": "---\ndescription: Run the close-out\n---\n\nSteps.\n",
            ".claude/skills/whats-left/SKILL.md": "---\nname: whats-left\ndescription: Use when asked what is left.\n"
                                                  "---\n\n# What's left\n",
            ".claude/agents/tool-fixer.md": "---\nname: tool-fixer\nhooks:\n  PreToolUse: []\n---\n\nBody\n",
            ".claude/agents/advisor.md": "---\nname: advisor\n---\n\nBody\n",
            ".cursor/environment.json": "{}\n",
            ".cursor/mcp.json": "{}\n",
            ".cursor/.DS_Store": "x",
            ".cursor/plans/p.md": "plan\n",
            ".cursor/rules/mine.mdc": "user rule\n",
            ".cursor/hooks/main_guard.py": "stale\n",
            ".cursor/hooks/__pycache__/main_guard.cpython-313.pyc": "x",
        }
        for rel, text in files.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text)
        self.others = ("environment.json", "mcp.json", ".DS_Store", "plans/p.md", "rules/mine.mdc")

    def run_main(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out):
            code = MIRROR.main([*args, "--root", str(self.root)])
        return code, out.getvalue()

    def test_hooks_map_to_cursor_events_through_the_adapter(self) -> None:
        table = TABLE.mapping(SETTINGS)
        hooks = table.hooks()
        self.assertEqual(hooks["beforeShellExecution"], [{"command": "python3 .claude/hooks/cursor_adapter.py main_guard.py",
                                                          "timeout": 300, "failClosed": True}])
        self.assertEqual(hooks["preToolUse"][0], {"command": "python3 .claude/hooks/cursor_adapter.py edit_guard.py",
                                                  "matcher": "Write", "timeout": TABLE.DEFAULT_TIMEOUT,
                                                  "failClosed": True})
        self.assertEqual(hooks["postToolUse"][0]["matcher"], "Shell")
        self.assertNotIn("failClosed", hooks["postToolUse"][0])
        self.assertEqual(hooks["sessionStart"][0]["timeout"], 60)
        self.assertEqual([m.script for m in table.mapped], ["main_guard.py", "edit_guard.py", "worktree_sweep.py",
                                                            "worktree_sweep.py"])
        self.assertEqual([what for what, _ in table.skipped], ["`subagent_guard.py` (SubagentStop)"])

    def test_an_unmapped_claude_hook_stops_the_generator(self) -> None:
        for settings in ({"hooks": {"Notification": [{"hooks": [{"command": ".claude/hooks/x.py"}]}]}},
                         {"hooks": {"PreToolUse": [{"matcher": "Glob", "hooks": [{"command": ".claude/hooks/x.py"}]}]}},
                         {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"command": "tools/x.py"}]}]}},
                         {"hooks": {"SessionStart": [{"hooks": [{"command": ".claude/hooks/main_guard.py"}]}]}},
                         {"hooks": {"SessionStart": [{"hooks": [{"command": ".claude/hooks/x.py", "timeout": 5}]}]}}):
            with self.assertRaises(TABLE.MappingError):
                TABLE.mapping(settings)

    def test_write_then_check_passes_and_is_stable(self) -> None:
        self.assertEqual(self.run_main("--check")[0], 1)
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("removed .cursor/hooks/main_guard.py", out)
        self.assertFalse((self.root / ".cursor/hooks").exists())
        first = {p: p.read_bytes() for p in (self.root / ".cursor").rglob("*") if p.is_file()}
        self.assertEqual(self.run_main(), (0, ""))
        self.assertEqual({p: p.read_bytes() for p in (self.root / ".cursor").rglob("*") if p.is_file()}, first)
        self.assertEqual(self.run_main("--check")[0], 0)

    def test_files_it_does_not_own_are_left_alone(self) -> None:
        before = {rel: (self.root / ".cursor" / rel).read_bytes() for rel in self.others}
        self.run_main()
        self.assertEqual({rel: (self.root / ".cursor" / rel).read_bytes() for rel in self.others}, before)
        code, out = self.run_main("--check")
        self.assertEqual(code, 0, out)

    def test_generated_commands_carry_the_header_and_point_at_the_source(self) -> None:
        self.run_main()
        done = (self.root / ".cursor/commands/done.md").read_text()
        self.assertTrue(done.startswith("<!-- Generated by tools/agent/cursor_mirror.py from .claude/commands/done.md"))
        self.assertIn("\nRun the close-out.\n", done)
        self.assertIn("Read [`.claude/commands/done.md`](../../.claude/commands/done.md)", done)
        self.assertNotIn("Steps.", done)
        left = (self.root / ".cursor/commands/whats-left.md").read_text()
        self.assertIn("\nUse when asked what is left.\n", left)
        self.assertIn("](../../.claude/skills/whats-left/SKILL.md)", left)
        rule = (self.root / ".cursor/rules/close-out.mdc").read_text()
        self.assertTrue(rule.startswith("---\n"))
        self.assertIn("`tool-fixer` frontmatter hooks", rule)
        self.assertIn("(`advisor`, `tool-fixer`)", rule)

    def test_a_block_scalar_description_is_refused(self) -> None:
        for value in (">", "|", ">-", "|+"):
            with self.subTest(value=value):
                (self.root / ".claude/commands/done.md").write_text(f"---\ndescription: {value}\n  text\n---\n\nx\n")
                self.assertEqual(self.run_main()[0], 2)

    def test_check_fails_on_a_hand_edit_and_names_the_command(self) -> None:
        self.run_main()
        path = self.root / ".cursor/commands/done.md"
        path.write_text(path.read_text() + "hand edit\n")
        code, out = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn(".cursor/commands/done.md: differs", out)
        self.assertIn("run python3 tools/agent/cursor_mirror.py", out)

    def test_check_fails_on_a_command_or_legacy_hook_it_does_not_write(self) -> None:
        self.run_main()
        (self.root / ".cursor/commands/extra.md").write_text("x")
        (self.root / ".cursor/hooks").mkdir()
        (self.root / ".cursor/hooks/old.py").write_text("x")
        code, out = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn(".cursor/commands/extra.md: not generated here", out)
        self.assertIn(".cursor/hooks/old.py: not generated here", out)


if __name__ == "__main__":
    unittest.main()
