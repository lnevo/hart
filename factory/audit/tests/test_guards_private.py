from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from guards_case import ROOT, run

SHELL = ROOT / ".claude/hooks/main_guard.py"
EDIT = ROOT / ".claude/hooks/edit_guard.py"
HELPER = ROOT / ".claude/hooks/private_paths.py"  # why: private_paths is run through both guards


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class PrivateFolders(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = os.path.realpath(tmp.name)
        self.main = base + "/repo"
        os.makedirs(self.main + "/factory/agent")
        os.makedirs(self.main + "/private/api-jobs")
        sh("git", "init", "-q", "-b", "main", self.main, cwd=base)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, "factory/agent/worktrees.py").write_text("# marker\n")
        Path(self.main, ".gitignore").write_text("/private/\n/.secrets\n")
        sh("git", "add", "factory", ".gitignore", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        self.wt = base + "/wt"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/x", self.wt, cwd=self.main)
        self.enterContext(
            mock.patch.dict(os.environ, {"HART_BLOCK_LOG": base + "/blocks.jsonl", "HART_EVENTS_DIR": "off"})
        )

    def shell(self, command: str, cwd: str = "") -> subprocess.CompletedProcess[str]:
        return run(SHELL, command, cwd or self.wt)

    def tool(self, name: str, tool_input: dict, cwd: str = "") -> subprocess.CompletedProcess[str]:
        cwd = cwd or self.wt
        payload = json.dumps({"tool_name": name, "tool_input": tool_input, "cwd": cwd})
        env = dict(os.environ, CLAUDE_PROJECT_DIR=cwd)
        return subprocess.run([sys.executable, str(EDIT)], input=payload, capture_output=True, text=True, env=env)

    def test_reads_and_writes_inside_the_private_folders_are_refused(self) -> None:
        m = self.main
        for command in (
            "cat private/web-server/login.txt",
            "cat ./private/a",
            "ls private",
            f"cat {m}/private/a",
            f"less {self.wt}/.secrets",
            "cat .secrets",
            "cat private/a | grep host",
            "grep -r key private/",
            "rg host private/",
            "head -5 private/a",
            "sed -n 1p private/a",
            "awk 1 private/a",
            "cp private/a /tmp/a",
            "mv /tmp/a private/a",
            "echo x > private/a",
            "echo x | tee private/a",
            "cat < private/a",
            "python3 -c \"print(open('private/a').read())\"",
            'bash -c "cat private/a"',
            "f=private/a; cat $f",
            "cd private && ls",
            f"cat {m}/.claude/worktrees/t/private/a",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("ask the owner", done.stdout + done.stderr)

    def test_running_a_program_kept_there_and_deploy_scripts_pass(self) -> None:
        for command in (
            f"{self.main}/private/api-jobs/claude-api-job --brief b.md",
            "private/api-jobs/claude-api-job run",
            "bash tools/deploy/deploy_hartrailroad.sh",
            "ls /private/tmp /private/var/folders",
            'git commit -m "guards: keep agents out of private/ and .secrets"',
            "grep -r privately docs/",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_edits_and_reads_inside_are_refused_and_elsewhere_pass(self) -> None:
        for name, tool_input in (
            ("Write", {"file_path": f"{self.wt}/private/a"}),
            ("Edit", {"file_path": "private/web-server/notes.md"}),
            ("Write", {"file_path": f"{self.main}/private/a"}),
            ("NotebookEdit", {"notebook_path": f"{self.wt}/.secrets/n.ipynb"}),
            ("Read", {"file_path": f"{self.main}/private/a"}),
            ("Grep", {"pattern": "key", "path": "private"}),
            ("Glob", {"pattern": "private/**"}),
        ):
            with self.subTest(name=name, tool_input=tool_input):
                done = self.tool(name, tool_input)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        for name, tool_input in (
            ("Write", {"file_path": f"{self.wt}/notes/a.md"}),
            ("Read", {"file_path": f"{self.main}/factory/agent/worktrees.py"}),
            ("Grep", {"pattern": "private/"}),
        ):
            with self.subTest(name=name, tool_input=tool_input):
                done = self.tool(name, tool_input)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
