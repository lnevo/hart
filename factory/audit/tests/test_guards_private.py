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

    def test_reading_or_writing_a_secret_file_is_refused(self) -> None:
        m = self.main
        for command in (
            "cat private/web-server/login.txt",
            "ls private/web-server",
            "cat ./private/web-server/a",
            f"cat {m}/private/web-server/a",
            "cat ~/hart/private/web-server/a",
            "cat private/site/config.php",
            "cat private/*/a",
            "cat private/api-jobs/../web-server/a",
            f"less {self.wt}/.secrets",
            "cat .secrets",
            "cat .env",
            "cat tools/x/.env.local",
            "cat ~/.ssh/id_ed25519",
            "cat keys/deploy.pem",
            "cat keys/site.key",
            "cat secrets-prod.txt",
            "cat credentials.json",
            "cat tools/google-credentials-x.json",
            "cat private/web-server/a | grep host",
            "echo x > private/web-server/a",
            "echo x | tee private/web-server/a",
            "cat < private/web-server/a",
            "python3 -c \"print(open('private/web-server/a').read())\"",
            'bash -c "cat private/web-server/a"',
            "f=private/web-server/a; cat $f",
            f"cat {m}/.claude/worktrees/t/private/web-server/a",
            "cat private/api-jobs/.env",
            "ln -s ../web-server private/api-jobs/w",
            "cat private/api-jobs/w/config.php",
            "cat private/api-jobs/web-server/a",
            'cat "private/api-jobs/a b/../../web-server/a"',
            'cat "private/a b/../web-server/a"',
            "cat --file=.env",
            "cat .env*",
            "head -n3 .env*",
            "cat .ENV",
            "cat id_*",
            "cat private/api-jobs/{..,x}/web-server/a",
            "X=../web-server/a; cat private/api-jobs/$X",
            "cat private/api-jobs/$(echo ../web-server)/a",
            "cat private/api-jobs/*/a",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("ask the owner", done.stdout + done.stderr)

    def test_reading_the_whole_private_folder_or_hiding_a_path_is_refused(self) -> None:
        for command in (
            "grep -r key private/",
            "grep -r -e key ./private",
            "rg host private",
            "rg -g '*.php' host private/",
            "cp -r private /tmp/x",
            "tar czf x.tgz private",
            "rsync -a private/ /tmp/x/",
            "find private -exec cat {} +",
            "git add -f private",
            "p=private; cat $p/web-server/a",
            "cd private && cat web-server/a",
            "cd private/api-jobs && cat ../web-server/a",
            "cd private/api-jobs && grep -r key ..",
            "x=web-server; cat private/$x/a",
            "cat private/web-{server,x}/a",
            "cat private/web-$(echo server)/a",
            "rm -rf private",
            "diff -r private /tmp/x",
            "gzip -r private",
            "php -S localhost:8000 -t private",
            "python3 tools/x.py --scope private",
            "find private -delete",
            "chmod -R 000 private/",
            "find private -type f | xargs cat",
            "cat $(find private -type f)",
            "grep --color foo private/web-server/x",
            "grep -T foo private/web-server/x",
            "grep -rn --color foo private",
            "grep --color=auto foo private/web-server/x",
            "grep -rnf private/web-server/x pat",
            "grep -rnfprivate/web-server/x pat",
            "grep -rne foo private",
            "grep -- foo private/web-server/x",
            "rg -T py foo private/web-server/x",
            "cat private/Web-Server/login.txt",
            "cat Private/web-server/login.txt",
            "cat private/foo/CONFIG.PHP",
            "make -C private run",
            "env -C private cat web-server/x",
            "python3 -c \"import os;os.chdir('private');print(open('web-server/x').read())\"",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)

    def test_api_jobs_code_and_a_mention_of_the_word_pass(self) -> None:
        for command in (
            f"{self.main}/private/api-jobs/claude-api-job --brief b.md",
            "private/api-jobs/claude-api-job run",
            "cat private/api-jobs/README.md",
            "sed -n 1p private/api-jobs/job.py",
            "echo x > private/api-jobs/notes.md",
            "cat private/notes/plan.md",
            "ls private",
            "ls private/",
            'grep -rn "private/" .claude/hooks/',
            "grep -rn private .claude/hooks/ --include=*.py",
            "grep -e private/ -r tools/",
            "rg 'private/' docs",
            "echo private/",
            "bash tools/deploy/deploy_hartrailroad.sh",
            "ls /private/tmp /private/var/folders",
            'git commit -m "guards: keep agents out of private/ and .secrets"',
            "grep -r privately docs/",
            "grep --color foo docs",
            "grep -T foo docs",
            "grep --color=auto -rn private docs",
            "rg -T py foo docs",
            "grep -rnf pats.txt docs",
            "grep -rne private docs",
            "python3 -c 'print(d.key)'",
            'make ready TITLE="Open private pages to agents" BODY_FILE=x',
            "git log --grep=private",
            "python3 tools/x.py --scope=private",
            'echo "the .env file"',
            "python3 -c \"x = 1; print('.env and private')\"",
        ):
            with self.subTest(command=command):
                done = self.shell(command)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_file_tools_on_secrets_are_refused_and_api_jobs_pass(self) -> None:
        for name, tool_input in (
            ("Write", {"file_path": f"{self.wt}/private/web-server/a"}),
            ("Edit", {"file_path": "private/web-server/notes.md"}),
            ("Read", {"file_path": f"{self.main}/private/site/config.php"}),
            ("Read", {"file_path": f"{self.wt}/.env"}),
            ("Read", {"file_path": "~/.ssh/config"}),
            ("NotebookEdit", {"notebook_path": f"{self.wt}/.secrets/n.ipynb"}),
            ("Grep", {"pattern": "key", "path": "private"}),
            ("Grep", {"pattern": "key", "path": f"{self.main}/private/web-server"}),
            ("Grep", {"pattern": "key", "glob": "private/web-server/*"}),
            ("Glob", {"pattern": "private/**"}),
            ("Glob", {"pattern": "*/a", "path": f"{self.main}/private"}),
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
            ("Grep", {"pattern": "private/"}),
        ):
            with self.subTest(name=name, tool_input=tool_input):
                done = self.tool(name, tool_input)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
