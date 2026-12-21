from __future__ import annotations

import contextlib
import io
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

hartlib.root.use("factory/audit/tests")

from guards_case import GIT_ONLY_PATH, ROOT, load, mock_env, run  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"


def git_repo(test: unittest.TestCase) -> str:
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    repo = os.path.realpath(tmp.name)
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    return repo


class StagingKillingAndVendorEdits(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def test_killing_by_a_shared_name_is_blocked(self) -> None:
        for command in (
            "pkill -f speedmatch.py",
            "pkill -f check.sh",
            "pkill -9 -f 'python3 tools/x.py'",
            "killall python3",
            "sudo pkill -f serial_to_mqtt",
        ):
            with self.subTest(command=command):
                done = run(MAIN_GUARD, command, self.repo)
                self.assertEqual(done.returncode, 2)
                self.assertIn("BLOCKED [kill-shared-name]", done.stderr)
        for command in (
            "kill 1234",
            "pkill -f /Users/x/hart/.claude/worktrees/t/tools/x.py",
            "pkill -f .claude/worktrees/t/x.py",
            "pgrep -fl speedmatch.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(MAIN_GUARD, command, self.repo).returncode, 0)

    def test_pkill_patterns_must_name_a_worktree_or_this_checkout(self) -> None:
        for command in (
            "pkill -9f speedmatch.py",
            "pkill -f /usr/bin/python3",
            "pkill -f ~/x.py",
            'pkill -f "$HART_SANDBOX/x.conf"',
            "pkill -P 1 -f check.sh",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(MAIN_GUARD, command, self.repo).returncode, 2)
        for command in (
            f"pkill -f {self.repo}/tools/x.py",
            "pkill -9f /w/.claude/worktrees/t/x.py",
            "pkill -P 1234 -f .claude/worktrees/t/x.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(MAIN_GUARD, command, self.repo).returncode, 0)

    def test_edits_to_vendor_source_are_blocked(self) -> None:
        def edit(path: str) -> subprocess.CompletedProcess[str]:
            payload = json.dumps({"tool_input": {"file_path": path}, "cwd": self.repo})
            return subprocess.run(
                [sys.executable, str(ROOT / ".claude/hooks/edit_guard.py")],
                input=payload,
                capture_output=True,
                text=True,
                env=dict(os.environ, PATH=GIT_ONLY_PATH),
            )

        for rel in ("external/lcos-bridge/lcos/x.py", "external/lcos-bridge/reference/a.md"):
            with self.subTest(rel=rel):
                done = edit(os.path.join(self.repo, rel))
                self.assertEqual(done.returncode, 2)
                self.assertIn("BLOCKED [edit-vendor]", done.stderr)
        for rel in ("external/lcos-bridge/README.md", "tools/cats/build.py", "reference.md"):
            with self.subTest(rel=rel):
                self.assertEqual(edit(os.path.join(self.repo, rel)).returncode, 0)


class GuardsFailClosed(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def test_a_line_nested_too_deep_is_blocked_by_main_guard(self) -> None:
        line = "git add -A"
        for _ in range(12):
            line = f"echo $({line})"
        done = run(MAIN_GUARD, line, self.repo)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("BLOCKED [nested-shells]", done.stderr)

    def test_an_error_inside_main_guard_blocks(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_fail_closed")
        guard.repo_problem = lambda *_args: 1 / 0
        saved = sys.stdin
        sys.stdin = io.StringIO(json.dumps({"tool_input": {"command": "ls"}, "cwd": self.repo}))
        err = io.StringIO()
        try:
            with mock_env(CLAUDE_PROJECT_DIR=self.repo), contextlib.redirect_stderr(err):
                code = guard.main()
        finally:
            sys.stdin = saved
        self.assertEqual(code, 2)
        self.assertIn("BLOCKED [guard-error]", err.getvalue())


class PrivateTextStaysOut(unittest.TestCase):
    MARK = "zz-private-marker"

    def test_the_private_name_refusal_and_log_do_not_echo_the_command(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_private_echo")
        guard.contains_private_name = lambda text: self.MARK in text
        guard.main_checkout = lambda target: False
        guard.on_main = lambda target, branched: False
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "blocks.jsonl")
            saved = sys.stdin
            sys.stdin = io.StringIO(
                json.dumps({"tool_input": {"command": f"git commit -m 'a {self.MARK}'"}, "cwd": tmp, "session_id": "s"})
            )
            err = io.StringIO()
            try:
                with mock_env(CLAUDE_PROJECT_DIR=tmp, HART_BLOCK_LOG=log), contextlib.redirect_stderr(err):
                    code = guard.main()
            finally:
                sys.stdin = saved
            self.assertEqual(code, 2)
            self.assertIn("BLOCKED [private-name]", err.getvalue())
            self.assertNotIn(self.MARK, err.getvalue())
            self.assertNotIn(self.MARK, Path(log).read_text(encoding="utf-8"))

    def test_secrets_are_redacted_in_the_message_and_before_the_log_cut(self) -> None:
        block_log = load(ROOT / ".claude/hooks/block_log.py", "hart_block_log_redact_order")
        token = "ghp_" + "b" * 36
        self.assertNotIn(token, block_log.message("r", f"GH_TOKEN={token} scp a b", "why", "do"))
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "blocks.jsonl")
            with mock_env(HART_BLOCK_LOG=log):
                block_log.log_block({"session_id": "s"}, "h", lambda: "r", "x" * 290 + token)
            self.assertNotIn("ghp_", Path(log).read_text(encoding="utf-8"))


class SubagentReviewForms(unittest.TestCase):
    def setUp(self) -> None:
        self.guard = load(SUBAGENT_GUARD, "hart_subagent_guard_review_forms")

    def test_gh_repo_option_values_do_not_hide_a_write(self) -> None:
        for command in ("gh -R o/r pr merge 5", "gh --repo o/r pr close 5", "gh -R o/r run rerun 5"):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[gh-write]"))
        self.assertEqual(self.guard.problem("gh -R o/r pr view 5"), "")


class KillCommitAndVendorForms(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def code(self, command: str) -> int:
        return run(MAIN_GUARD, command, self.repo).returncode

    def test_vendor_edits_pass_with_the_owner_flag_and_src_repo_is_not_vendor(self) -> None:
        def edit(path: str) -> int:
            payload = json.dumps({"tool_input": {"file_path": path}, "cwd": self.repo})
            return subprocess.run(
                [sys.executable, str(ROOT / ".claude/hooks/edit_guard.py")],
                input=payload,
                capture_output=True,
                text=True,
                env=dict(os.environ, PATH=GIT_ONLY_PATH),
            ).returncode

        vendor = os.path.join(self.repo, "external/lcos-bridge/lcos/x.py")
        self.assertEqual(edit(os.path.join(self.repo, "tools/cats/src-repo/A.java")), 0)
        self.assertEqual(edit(vendor), 2)
        os.makedirs(os.path.join(self.repo, ".claude"))
        Path(self.repo, ".claude", "allow-vendor-edit").write_text("", encoding="utf-8")
        self.assertEqual(edit(vendor), 0)


if __name__ == "__main__":
    unittest.main()
