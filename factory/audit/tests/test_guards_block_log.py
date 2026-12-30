"""The guard hooks' refusals (.claude/hooks/block_log.py): rule id, why and Do instead, and one log line per
refusal (hook, rule, session, redacted command) when Claude Code started them (a session_id in the payload)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from guards_case import ROOT, call, load, mock_env

HOOKS = ROOT / ".claude/hooks"
MAIN_GUARD = load(HOOKS / "main_guard.py", "hart_main_guard_block_log_test")
SUBAGENT_GUARD = load(HOOKS / "subagent_guard.py", "hart_subagent_guard_block_log_test")
EDIT_GUARD = load(HOOKS / "edit_guard.py", "hart_edit_guard_block_log_test")
BLOCK_LOG = load(HOOKS / "block_log.py", "hart_block_log_test")


class Hooks(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = Path(self.tmp.name) / "hooks" / "blocks.jsonl"

    def hook(self, command: str) -> int:
        payload = {"tool_input": {"command": command}, "cwd": self.tmp.name, "session_id": "s1"}
        env = {"CLAUDE_PROJECT_DIR": self.tmp.name, "HART_BLOCK_LOG": str(self.log)}
        return call(HOOKS / "subagent_guard.py", payload, **env).returncode

    def lines(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def rules(self) -> list[tuple[str, str]]:
        return [(row["hook"], row["rule"]) for row in self.lines()]

    def test_the_logged_command_is_cut_and_its_secrets_redacted(self) -> None:
        token = "ghp_" + "a" * 36
        command = f"GH_TOKEN={token} scp a host:b " + "x" * 400
        self.assertEqual(self.hook(command), 2)
        logged = self.lines()[0]["command"]
        self.assertNotIn(token, logged)
        self.assertIn("[redacted]", logged)
        self.assertLessEqual(len(logged), BLOCK_LOG.COMMAND_CHARS)
        for text in (
            "curl -H 'Authorization: Bearer abc.def' x",
            "git clone https://u:pw@example.invalid/r",
            "x --password hunter2",
            "API_KEY=xyz python3 a.py",
        ):
            with self.subTest(text=text):
                self.assertNotRegex(BLOCK_LOG.redact(text), r"abc\.def|pw@|hunter2|xyz")
        self.assertEqual(BLOCK_LOG.redact("gh auth status; git log --oneline"), "gh auth status; git log --oneline")

    def test_a_log_that_cannot_be_written_keeps_the_block(self) -> None:
        Path(self.tmp.name, "hooks").write_text("a file where the folder goes", encoding="utf-8")
        self.assertEqual(self.hook("scp a host:b"), 2)
        with mock_env(HART_BLOCK_LOG=str(self.log)):
            self.assertFalse(BLOCK_LOG.log_block({"session_id": "s"}, "h", lambda: "r"))

    def test_a_rule_that_raises_writes_nothing_and_raises_nothing(self) -> None:
        def broken() -> str:
            raise IndexError("x")

        with mock_env(HART_BLOCK_LOG=str(self.log)):
            self.assertFalse(BLOCK_LOG.log_block({"session_id": "s"}, "h", broken))
            self.assertFalse(BLOCK_LOG.log_block(["not", "a", "payload"], "h", lambda: "r"))
            self.assertTrue(BLOCK_LOG.log_block({"session_id": "s"}, "h", lambda: "r"))
        self.assertEqual(self.rules(), [("h", "r")])


class Rules(unittest.TestCase):
    def test_every_rule_in_every_hook_has_a_why_and_a_do_instead(self) -> None:
        for hook in (MAIN_GUARD, EDIT_GUARD, SUBAGENT_GUARD):
            for rule_id, rule in hook.RULES.items():
                with self.subTest(hook=hook.__name__, rule=rule_id):
                    self.assertRegex(rule_id, r"^[a-z]+(-[a-z]+)*$")
                    self.assertTrue(rule.why.strip())
                    self.assertTrue(rule.instead.strip())


if __name__ == "__main__":
    unittest.main()
