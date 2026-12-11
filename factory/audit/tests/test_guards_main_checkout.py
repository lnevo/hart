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

HOOK = ROOT / ".claude/hooks/main_guard.py"


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class MainCheckoutHead(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = os.path.realpath(tmp.name)
        self.main = base + "/repo"
        os.makedirs(self.main + "/factory/agent")
        sh("git", "init", "-q", "-b", "main", self.main, cwd=base)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, "factory/agent/worktrees.py").write_text("# marker\n")
        Path(self.main, "f.txt").write_text("one\n")
        sh("git", "add", "factory", "f.txt", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        sh("git", "branch", "other", cwd=self.main)
        sh("git", "branch", "f.txt", cwd=self.main)  # why: a branch named like a path is a switch, not a restore
        self.wt = base + "/wt"
        sh("git", "worktree", "add", "-q", "-b", "agent/claude/x", self.wt, cwd=self.main)
        self.enterContext(
            mock.patch.dict(os.environ, {"HART_BLOCK_LOG": base + "/blocks.jsonl", "HART_EVENTS_DIR": "off"})
        )

    def code(self, command: str, cwd: str) -> int:
        return run(HOOK, command, cwd).returncode

    def test_moves_off_main_are_refused_in_every_form(self) -> None:
        for cmd in (
            "git checkout FETCH_HEAD",
            "git fetch -q origin pull/1780/head && git checkout FETCH_HEAD",
            "git fetch -q origin; git checkout -q FETCH_HEAD 2>&1 | tail -1",
            "git checkout FETCH_HEAD --",
            "git checkout other",
            "git checkout f.txt",
            "git checkout --detach",
            "git checkout -q --detach origin/main",
            "git checkout -qb new",
            "git switch other",
            "git switch --detach other",
            "git switch -d other",
            "git switch -",
            "gh pr checkout 1780",
            "gh pr checkout 1780 --detach",
            "(git checkout other)",
            "bash -c 'git checkout other'",
            "echo $(git checkout other)",
            "true && git checkout other || true",
        ):
            self.assertEqual(self.code(cmd, self.main), 2, cmd)

    def test_a_cd_or_git_c_into_the_main_checkout_is_judged_there(self) -> None:
        for cmd in (
            f"cd {self.main} && git checkout other",
            f"cd {self.main}; gh pr checkout 5",
            f"(cd {self.main} && git switch other)",
            f"git -C {self.main} checkout --detach",
        ):
            self.assertEqual(self.code(cmd, self.wt), 2, cmd)

    def test_staying_on_main_and_restoring_files_pass(self) -> None:
        for cmd in (
            "git checkout main",
            "git switch main",
            "git checkout main 2>&1 | tail -1",
            "git checkout -q main >/dev/null",
            "git checkout -- f.txt",
            "git checkout HEAD -- f.txt",
            "git checkout other -- f.txt",
            "git checkout HEAD f.txt",
            "git checkout factory",
            "git restore f.txt",
            "git restore --source=other f.txt",
            "gh pr diff 1780",
            "gh pr view 1780",
        ):
            self.assertEqual(self.code(cmd, self.main), 0, cmd)

    def test_a_worktree_may_check_out_anything(self) -> None:
        for cmd in (
            "git checkout other",
            "git switch --detach other",
            "gh pr checkout 5",
            f"cd {self.wt} && git checkout other",
        ):
            self.assertEqual(self.code(cmd, self.wt), 0, cmd)
        self.assertEqual(self.code(f"cd {self.wt} && git checkout other", self.main), 0)

    def test_switch_takes_the_name_after_its_double_dash(self) -> None:
        for cmd in ("git switch -- other", "git switch -q -- other", "git switch --detach -- other"):
            self.assertEqual(self.code(cmd, self.main), 2, cmd)
        self.assertEqual(self.code("git switch -- main", self.main), 0)

    def test_a_trailing_comment_is_no_path(self) -> None:
        for cmd in (
            "git checkout FETCH_HEAD  # review PR",
            "git checkout other # back to f.txt later",
            "git switch other #note",
            "git checkout '#x'",
        ):
            self.assertEqual(self.code(cmd, self.main), 2, cmd)
        for cmd in ("git checkout main # back", "git checkout factory # restore it", "git checkout HEAD f.txt # undo"):
            self.assertEqual(self.code(cmd, self.main), 0, cmd)

    def test_a_cd_that_cannot_be_followed_counts_as_the_main_checkout(self) -> None:
        home = os.path.dirname(self.main)
        for cmd in (
            f"(cd {self.wt} && true); git checkout other",
            f"echo $(cd {self.wt}); git checkout other",
            f"bash -c 'cd {self.wt}'; git checkout other",
            f"cd -P {self.wt} {self.main}; git checkout other",
            f"cd {self.wt} && cd - && git checkout other",
            'cd "$WT" && git checkout other',
            f"cd {self.wt} && pushd {self.main} && git checkout other",
            f"cd {self.wt} && popd && git checkout other",
            "git -C $HOME checkout other",
        ):
            self.assertEqual(self.code(cmd, self.main), 2, cmd)
        for cmd in (
            f"cd -P {self.main} && git checkout other",
            f"cd -- {self.main} && git switch other",
            f"pushd {self.main} && git checkout other",
            f"cd {self.main} # go\ngit checkout other",
        ):
            self.assertEqual(self.code(cmd, self.wt), 2, cmd)
        with mock.patch.dict(os.environ, {"HOME": home}):
            self.assertEqual(self.code("git -C ~/repo checkout other", self.wt), 2)
            self.assertEqual(self.code("cd ~/repo && git checkout other", self.wt), 2)
            self.assertEqual(self.code("git -C ~/wt checkout other", self.main), 0)

    def test_a_cd_inside_its_own_group_still_counts_there(self) -> None:
        for cmd in (
            f"(cd {self.wt} && git checkout other)",
            f"cd {self.main}; (cd {self.wt} && git switch other)",
            f"echo $(cd {self.wt} && git checkout other)",
            f"bash -c 'cd {self.wt} && git checkout other'",
            f"cd -P {self.wt} && git checkout other",
            f"pushd {self.wt} && git checkout other",
            f"cd {self.wt} && echo $(git checkout other)",
        ):
            self.assertEqual(self.code(cmd, self.main), 0, cmd)

    def test_the_message_says_how_to_review_a_pr(self) -> None:
        done = run(HOOK, "git fetch origin pull/7/head && git checkout FETCH_HEAD", self.main)
        self.assertEqual(done.returncode, 2)
        self.assertIn("A checkout to FETCH_HEAD in the main checkout", done.stderr)
        self.assertIn("gh pr diff N", done.stderr)
        self.assertIn("make wt TOPIC=review-N", done.stderr)


class WorktreeToolPlace(unittest.TestCase):
    # why: W5 of ADR-044 moves worktrees.py; a guard that cannot find it must refuse, not leave the main checkout open
    def repo(self, *files: str) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        top = os.path.realpath(tmp.name) + "/repo"
        os.makedirs(top)
        sh("git", "init", "-q", "-b", "main", top, cwd=tmp.name)
        sh("git", "config", "user.email", "t@example.invalid", cwd=top)
        sh("git", "config", "user.name", "t", cwd=top)
        for rel in (*files, "f.txt"):
            Path(top, rel).parent.mkdir(parents=True, exist_ok=True)
            Path(top, rel).write_text("# marker\n")
        sh("git", "add", ".", cwd=top)
        sh("git", "commit", "-q", "-m", "init", cwd=top)
        sh("git", "branch", "other", cwd=top)
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}))
        return top

    def edit(self, top: str) -> subprocess.CompletedProcess[str]:
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": f"{top}/f.txt"}, "cwd": top})
        env = dict(os.environ, CLAUDE_PROJECT_DIR=top)
        hook = ROOT / ".claude/hooks/edit_guard.py"
        return subprocess.run([sys.executable, str(hook)], input=payload, capture_output=True, text=True, env=env)

    def test_the_tool_at_factory_agent_marks_the_main_checkout(self) -> None:
        top = self.repo("factory/agent/worktrees.py", ".claude/hooks/main_guard.py")
        self.assertEqual(run(HOOK, "git checkout other", top).returncode, 2)
        self.assertEqual(self.edit(top).returncode, 2)

    def test_a_repo_with_this_guard_and_no_worktrees_tool_is_refused_with_the_reason(self) -> None:
        top = self.repo(".claude/hooks/main_guard.py")
        for done in (run(HOOK, "git commit -qm x", top), run(HOOK, "git checkout other", top), self.edit(top)):
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertIn("none of factory/agent/worktrees.py, tools/agent/worktrees.py", done.stderr)
            self.assertIn("commits, checkouts and edits there are refused", done.stderr)
        self.assertEqual(run(HOOK, "git status", top).returncode, 0)

    def test_a_repo_with_neither_is_no_agent_repo(self) -> None:
        top = self.repo()
        self.assertEqual(run(HOOK, "git checkout other", top).returncode, 0)
        self.assertEqual(self.edit(top).returncode, 0)


if __name__ == "__main__":
    unittest.main()
