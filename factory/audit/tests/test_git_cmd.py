from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent")
import git_cmd  # noqa: E402


class Boom(Exception):
    pass


class GitRaisesTheCallersErrorNamingCommandAndFolder(unittest.TestCase):
    def test_output_is_stripped_unless_asked_and_bytes_when_binary(self) -> None:
        top = str(ROOT.resolve())
        self.assertEqual(git_cmd.git("rev-parse", "--show-toplevel", cwd=ROOT), top)
        self.assertEqual(git_cmd.git("rev-parse", "--show-toplevel", cwd=ROOT, strip=False), top + "\n")
        self.assertEqual(git_cmd.git("rev-parse", "--show-toplevel", cwd=ROOT, binary=True), (top + "\n").encode())

    def test_data_goes_to_stdin(self) -> None:
        out = git_cmd.git("hash-object", "--stdin", cwd=ROOT, data=b"x\n", binary=True)
        self.assertEqual(out.strip(), b"587be6b4c3f93f93c489c0111bba5596147a26cb")

    def test_a_failure_names_command_folder_and_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(Boom, r"git status --porcelain failed in .*not a git repository"):
                git_cmd.git("status", "--porcelain", cwd=tmp, error=Boom)
            with self.assertRaisesRegex(git_cmd.GitCommandError, "failed in"):
                git_cmd.git("status", cwd=tmp, binary=True)

    def test_a_hang_or_missing_git_keeps_its_cause(self) -> None:
        for err, said in (
            (subprocess.TimeoutExpired("git", 7), "took over 7 s"),
            (FileNotFoundError("git"), "could not run"),
        ):
            with mock.patch.object(git_cmd.subprocess, "run", side_effect=err):
                with self.assertRaisesRegex(Boom, said) as caught:
                    git_cmd.git("status", cwd="/r", error=Boom)
            self.assertIs(caught.exception.__cause__, err)


class GitProcAndGitTry(unittest.TestCase):
    def test_the_exit_code_is_the_callers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotEqual(git_cmd.git_proc("status", cwd=tmp).returncode, 0)
            self.assertNotEqual(git_cmd.git_try("status", cwd=tmp).returncode, 0)

    def test_git_try_reads_a_hang_or_missing_git_as_no_answer(self) -> None:
        for err in (subprocess.TimeoutExpired("git", 1), FileNotFoundError("git")):
            with mock.patch.object(git_cmd.subprocess, "run", side_effect=err):
                self.assertIsNone(git_cmd.git_try("status", cwd="/r"))
                with self.assertRaises(type(err)):
                    git_cmd.git_proc("status", cwd="/r")


class MainCheckoutFromThePath(unittest.TestCase):
    def test_a_worktree_folder_names_its_main_checkout(self) -> None:
        self.assertEqual(git_cmd.main_checkout(Path("/r/.claude/worktrees/w")), Path("/r"))
        self.assertEqual(git_cmd.main_checkout(Path("/r")), Path("/r"))


if __name__ == "__main__":
    unittest.main()
