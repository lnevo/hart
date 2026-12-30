"""The guard hooks' refusals (.claude/hooks/block_log.py): rule id, why and Do instead, and one log line per
refusal (hook, rule, session, redacted command) when Claude Code started them (a session_id in the payload)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from guards_case import BLOCK_LOG as TEST_LOG
from guards_case import ROOT, call, load, mock_env, start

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


# why: a fork per module shares the standard library's import and nothing of the repo's, so no module sees another's log
EACH_ALONE = """
import argparse, importlib, json, os, runpy, subprocess, sys, tempfile, unittest.mock
sys.path.insert(0, sys.argv[1])
for name in sys.argv[3:]:
    child = os.fork()
    if not child:
        importlib.import_module(name)
        print(json.dumps([name, os.environ.get(sys.argv[2], "")]), flush=True)
        sys.exit()
    if os.waitpid(child, 0)[1]:
        sys.exit(f"{name} did not import")
"""


class TestsKeepTheRealLog(unittest.TestCase):
    def test_no_test_file_sets_the_environment_as_it_is_imported(self) -> None:
        """A folder run imports every file first, so such a line would undo guards_case's log for the others."""
        for path in sorted(Path(__file__).parent.glob("test*.py")):
            with self.subTest(path.name):
                self.assertEqual(re.findall(r"(?m)^(?:os\.)?environ\b.*", path.read_text(encoding="utf-8")), [])

    def test_every_guard_test_module_points_the_log_at_a_temporary_file(self) -> None:
        tests = Path(__file__).parent
        real = os.path.dirname(os.path.realpath(os.path.expanduser(BLOCK_LOG.DEFAULT_LOG)))
        env = {k: v for k, v in os.environ.items() if k != BLOCK_LOG.LOG_ENV}
        names = sorted(path.stem for path in tests.glob("test_guards*.py"))
        argv = [sys.executable, "-c", EACH_ALONE, str(tests), BLOCK_LOG.LOG_ENV, *names]
        done = subprocess.run(argv, capture_output=True, text=True, env=env, cwd=tests)
        self.assertEqual(done.returncode, 0, done.stderr)
        logs = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual([name for name, _ in logs], names)
        for name, log in logs:
            with self.subTest(name):
                self.assertTrue(log, "the module leaves the block log at its default")
                got = os.path.realpath(log)
                self.assertNotEqual(os.path.dirname(got), real)
                self.assertTrue(got.startswith(os.path.realpath(tempfile.gettempdir())), got)

    def test_a_hook_started_with_a_session_writes_the_temporary_log(self) -> None:
        self.assertFalse(TEST_LOG.startswith(os.path.dirname(os.path.expanduser(BLOCK_LOG.DEFAULT_LOG))))
        before = Path(TEST_LOG).read_text(encoding="utf-8") if Path(TEST_LOG).exists() else ""
        with tempfile.TemporaryDirectory() as cwd:
            payload = {"tool_input": {"command": "scp a host:b"}, "cwd": cwd, "session_id": "fixture"}
            done = start(HOOKS / "subagent_guard.py", payload, CLAUDE_PROJECT_DIR=cwd)
        self.assertEqual(done.returncode, 2)
        added = Path(TEST_LOG).read_text(encoding="utf-8")[len(before) :]
        self.assertEqual([json.loads(line)["session"] for line in added.splitlines()], ["fixture"])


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
