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


class SecretFiles(unittest.TestCase):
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

    def test_a_command_naming_a_secret_is_refused(self) -> None:
        for command in (
            "cat private/web-server/login.txt",
            "ls private/web-server",
            f"cat {self.main}/private/web-server/a",
            "cat private/Web-Server/login.txt",
            "cat .secrets",
            "cat private/site/config.php",
            "cat private/foo/CONFIG.PHP",
            "cat secrets-prod.txt",
            "cat ~/.ssh/id_rsa",
            "cat ~/.ssh/id_dsa.pub",
            "cat ~/.ssh/id_ecdsa",
            "cat ~/.ssh/id_ed25519",
            "cat ~/.ssh/id_ed25519_sk",
            "cat ~/.ssh/id_ecdsa_sk",
            "cat ~/.ssh/id_rsa_pi",
            "cat keys/pi_id_ed25519",
            "cat keys/deploy.pem",
            "cat keys/a.p12",
            "cat keys/a.pfx",
            "cat keys/a.ppk",
            "cat keys/a.jks",
            "cat keys/a.keystore",
            "cat private/web-server/a | grep host",
            "python3 -c \"print(open('private/web-server/a').read())\"",
            'bash -c "cat private/web-server/a"',
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("ask the owner", done.stdout + done.stderr)

    def test_ordinary_commands_and_the_word_private_pass(self) -> None:
        for command in (
            f"{self.main}/private/api-jobs/claude-api-job --brief b.md",
            "private/api-jobs/claude-api-job run",
            "cat private/api-jobs/README.md",
            "echo x > private/api-jobs/notes.md",
            "ls private",
            'grep -rn "private/" .claude/hooks/',
            "ls private/api-jobs",
            'grep -rn "private guard" .claude/hooks/',
            "git log -- private",
            "rg -t py private src/",
            "grep -rn -A 3 private docs/",
            "sed 's/foo/private/' f",
            "git commit -F - <<'EOF'\nguards: keep this private\nEOF",
            "cat keys/valid_rsa.txt",
            'make ready TITLE="private guard" BODY_FILE=x',
            'git commit -m "guards: keep agents out of private/"',
            "python3 tools/x.py --scope=private",
            "ls /private/tmp /private/var/folders",
            "bash tools/deploy/deploy_hartrailroad.sh",
            "git status",
            "grep -rn secrets docs/",
            "python3 -c 'print(d.pem_path)'",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_git_and_gh_message_text_naming_a_secret_passes(self) -> None:
        for command in (
            'git commit -m "guards: config.php and .secrets stay out"',
            "git commit -m'private/web-server is refused'",
            'git commit --message="keys like id_rsa and a.pem"',
            "git commit -F - <<'EOF'\nprivate_paths: config.php names in commit text\nEOF",
            'git tag -a v1 -m "secrets-prod"',
            'gh pr create --title "config.php rule" --body "Brief: private/web-server and .secrets"',
            "gh pr create -t x -b 'secrets-x'",
            "gh pr create --title t --body-file - <<'EOF'\nBrief: config.php in a body\nEOF",
            'gh pr comment 5 --body="mentions .secrets"',
            'git add a.py && git commit -m "config.php" && git push',
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_secret_beside_a_message_or_outside_git_is_still_refused(self) -> None:
        for command in (
            "cat private/site/config.php",
            'cat config.php; git commit -m "config.php"',
            'git commit -m "config.php" && cat config.php',
            "git commit -F private/web-server/msg",
            "git diff --no-index -b /dev/null private/web-server/a",
            "git diff --no-index -m /dev/null private/web-server/a",
            'echo "config.php"',
            "cat <<'EOF'\nconfig.php\nEOF",
            "git add -f --pathspec-from-file=- <<'EOF'\nprivate/web-server/a\nEOF",
            'gh api -F "body=@private/web-server/a" repos/o/r/issues',
            "gh pr create --title t --body-file private/web-server/a",
            'git commit -m "$(cat private/web-server/a)"',
            "for f in private/web-server/*; do echo $f; done",
            "< private/web-server/f cat; git commit -m e",
            "< .secrets cat; git commit -m s",
            'git commit -m "$(<private/web-server/x)"',
            'git commit -m "$(< private/web-server/x)"',
            'gh pr create --title t --body "$(<private/web-server/x)"',
            'gh pr create --title t --body "$(< private/web-server/x)"',
            'gh issue comment 5 --body "$(<private/web-server/x)"',
            'gh issue comment 5 --body "$(< .secrets)"',
            'git commit -m "`cat private/web-server/x`"',
            'git commit -m "`<private/web-server/x`"',
            'git commit -m "x $(cat config.php)"',
            'git commit -m "$(cat <(cat .secrets))"',
            "git commit -F - <<EOF\n$(<private/web-server/x)\nEOF",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("[private-folder]", done.stdout + done.stderr)

    def test_worktree_folders_and_agent_branches_named_like_a_secret_pass(self) -> None:
        for command in (
            "make wt TOPIC=secrets-audit",
            f"cd {self.main}/.claude/worktrees/secrets-audit && git status",
            f"ls {self.main}/.claude/worktrees/secrets-audit/factory",
            f"python3 {self.main}/.claude/worktrees/id_rsa-audit/factory/x.py",
            "git push -u origin agent/claude/secrets-audit",
            "git log origin/agent/claude/secrets-audit",
            "gh pr create --head agent/claude/secrets-audit --title t --body b",
            "git diff main...refs/heads/agent/claude/secrets-audit",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for command in (
            f"cat {self.main}/.claude/worktrees/secrets-audit/private/web-server/a",
            f"cat {self.main}/.claude/worktrees/secrets-audit/config.php",
            f"cat {self.main}/.claude/worktrees/config.php",
            f"cat {self.main}/.claude/worktrees/x/secrets-prod.txt",
            "cat private/agent/claude/secrets-x",
            "git show agent/claude/x:secrets-prod.txt",
            "make wt TOPIC=secrets-a.pem",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("[private-folder]", done.stdout + done.stderr)
        self.assertEqual(
            self.tool("Read", {"file_path": f"{self.main}/.claude/worktrees/secrets-audit/a.py"}).returncode, 0
        )
        self.assertEqual(
            self.tool("Read", {"file_path": f"{self.main}/.claude/worktrees/secrets-a/.secrets"}).returncode, 2
        )

    def test_file_tools_on_secrets_are_refused_and_api_jobs_pass(self) -> None:
        for name, tool_input in (
            ("Write", {"file_path": f"{self.wt}/private/web-server/a"}),
            ("Edit", {"file_path": "private/web-server/notes.md"}),
            ("Read", {"file_path": f"{self.main}/private/site/config.php"}),
            ("Read", {"file_path": f"{self.wt}/.secrets"}),
            ("Read", {"file_path": "~/.ssh/id_ed25519"}),
            ("Read", {"file_path": f"{self.wt}/secrets-prod.txt"}),
            ("Grep", {"pattern": "key", "path": f"{self.main}/private/web-server"}),
            ("Grep", {"pattern": "key", "glob": "private/web-server/*"}),
            ("Glob", {"pattern": "**/config.php"}),
            ("Read", {"file_path": "~/.ssh/id_ed25519_sk"}),
        ):
            with self.subTest(name=name, tool_input=tool_input):
                done = self.tool(name, tool_input)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        for name, tool_input in (
            ("Write", {"file_path": f"{self.wt}/notes/a.md"}),
            ("Read", {"file_path": f"{self.main}/factory/agent/worktrees.py"}),
            ("Read", {"file_path": f"{self.main}/private/api-jobs/run.py"}),
            ("Edit", {"file_path": f"{self.main}/private/api-jobs/run.py"}),
            ("Grep", {"pattern": "def ", "path": f"{self.main}/private/api-jobs"}),
            ("Glob", {"pattern": "private/api-jobs/**"}),
            ("Grep", {"pattern": "private/web-server"}),
        ):
            with self.subTest(name=name, tool_input=tool_input):
                done = self.tool(name, tool_input)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
